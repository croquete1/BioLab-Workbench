//! O plano é local e descartável. Se a abertura interromper trabalho e a
//! decisão seguinte falhar, a recuperação nunca tenta desfazer a primeira escrita.
mod capture;
mod comparison;
mod continuation;
mod projection;
use self::projection::Projection;
pub use self::projection::{
    DecisionCounts, DecisionStep, RecoveryAction, RecoveryChange, RecoveryItem,
};
use super::{
    echo::{DeliveryChoice, EchoContract, EchoQueue, EchoWatch},
    review_reopening, AttemptId, Job, LossReview, ProcessCleanup, Publication, QueueError,
    ScratchError, ScratchQueue, ScratchReopeningReview, ScratchSummary, State, MAX_SLOTS,
};
pub use capture::{check_recovery_decision_from_file, RecoveryCapture, WatchedCapture};
pub use comparison::{check_recovery_decision, RecoveryComparison, RecoveryMatch};
use std::fmt;
use std::path::Path;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecoveryStage {
    Preparation,
    Reopening,
    Decision,
    Verification,
}

#[derive(Debug)]
pub struct RecoveryFailure {
    pub stage: RecoveryStage,
    pub cause: ScratchError,
    /// Interrupções cuja publicação já foi confirmada nesta chamada.
    pub newly_interrupted: usize,
    /// Último passo pedido. A ausência de confirmação não prova ausência de efeitos.
    pub writing: Option<DecisionStep>,
    pub confirmed: DecisionCounts,
}

impl RecoveryFailure {
    fn new(stage: RecoveryStage, cause: ScratchError, newly_interrupted: usize) -> Self {
        Self {
            stage,
            cause,
            newly_interrupted,
            writing: None,
            confirmed: DecisionCounts::default(),
        }
    }

    fn decision(
        cause: ScratchError,
        before: ScratchSummary,
        step: DecisionStep,
        confirmed: DecisionCounts,
    ) -> Self {
        Self {
            stage: RecoveryStage::Decision,
            cause,
            newly_interrupted: before.running,
            writing: Some(step),
            confirmed,
        }
    }

    pub(super) fn rejected(cause: ScratchError) -> Self {
        Self::new(RecoveryStage::Preparation, cause, 0)
    }

    fn opening(cause: ScratchError) -> Self {
        Self::new(RecoveryStage::Reopening, cause, 0)
    }
}

impl fmt::Display for RecoveryFailure {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(match self.stage {
            RecoveryStage::Preparation => "decisão recusada antes da abertura",
            RecoveryStage::Reopening => "reabertura por confirmar. Reveja a fila e o registo",
            RecoveryStage::Decision => "fila reaberta. Confira a decisão antes de repetir",
            RecoveryStage::Verification => "decisão gravada. Falta conferir o estado final",
        })
    }
}

impl std::error::Error for RecoveryFailure {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        Some(&self.cause)
    }
}

/// O número de tarefas alteradas conta uma só vez cada passagem por Interrupted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RecoveryReceipt {
    pub newly_interrupted: usize,
    pub changed: usize,
    pub confirmed: DecisionCounts,
    pub after: ScratchSummary,
}

#[must_use = "confira a seleção e os efeitos antes de decidir"]
pub struct RecoveryPlan {
    review: ScratchReopeningReview,
    projection: Projection,
    batch: bool,
    saved: Option<crate::queue::history::Input>,
}

impl RecoveryPlan {
    /// Lê os originais, sem tomar posse da área nem gravar a interrupção.
    /// Nunca interrompe tarefas fora da seleção. Para um subconjunto de um
    /// lote em curso, decidir primeiro a interrupção integral em separado.
    pub fn prepare(
        path: &Path,
        root: &Path,
        action: RecoveryAction<'_>,
    ) -> Result<Self, ScratchError> {
        let review = review_reopening(path, root)?;
        Self::from_review(review, action)
    }

    fn from_review(
        review: ScratchReopeningReview,
        action: RecoveryAction<'_>,
    ) -> Result<Self, ScratchError> {
        review.check_layout()?;
        let projection = Projection::new(
            review.original_jobs()?,
            action,
            review.publication().summary,
        )?;
        Ok(Self {
            review,
            projection,
            batch: matches!(action, RecoveryAction::Resolve(_)),
            saved: None,
        })
    }

    pub fn before(&self) -> ScratchSummary {
        self.review.publication().summary
    }

    pub fn publication(&self) -> &super::PublicationReview {
        self.review.publication()
    }

    /// Ordem da fila, mesmo quando os identificadores chegam por outra ordem.
    pub fn changes(&self) -> &[RecoveryChange] {
        &self.projection.changes
    }

    pub fn is_batch(&self) -> bool {
        self.batch
    }

    // O chamador conserva a guarda da entrega. A lista apresentada e a
    // projeção usam a mesma publicação, sem montar uma seleção por páginas.
    pub(super) fn for_stop(
        path: &Path,
        root: &Path,
        target: AttemptId,
    ) -> Result<Self, ScratchError> {
        let review = review_reopening(path, root)?;
        let items: Vec<_> = review
            .pending()
            .iter()
            .filter(|item| item.state == State::Running)
            .map(|job| {
                let id = AttemptId {
                    job_id: job.job_id,
                    attempt: job.attempt,
                };
                if id == target {
                    RecoveryItem::Abandon(id)
                } else {
                    RecoveryItem::Hold(id)
                }
            })
            .collect();
        Self::from_review(review, RecoveryAction::Resolve(&items))
    }

    // Uma paragem só pode cancelar a sua própria tentativa. Uma continuação
    // sem dono apenas interrompe. Nunca se autoriza uma retoma.
    pub(super) fn check_delivery(
        &self,
        target: AttemptId,
        choice: DeliveryChoice,
    ) -> Result<&ScratchReopeningReview, ScratchError> {
        let before = self.before();
        if !before.echo
            || !before.shared
            || before.publication != Publication::Settled
            || self.saved.is_some()
            || self.changes().len() != before.running
            || !self.changes().iter().any(|change| change.id == target)
            || self.changes().iter().any(|change| {
                let expected = if choice == DeliveryChoice::Cancel && change.id == target {
                    State::Cancelled
                } else {
                    State::Interrupted
                };
                change.from != State::Running || change.to != expected
            })
        {
            return Err(ScratchError::Selection);
        }
        self.review.recheck()?;
        Ok(&self.review)
    }

    /// Alterações planeadas após a interrupção. Ainda sem escrita.
    pub fn planned(&self) -> DecisionCounts {
        DecisionCounts {
            abandoned: self.projection.selection(DecisionStep::Abandon).count(),
            cancelled_waiting: self
                .projection
                .selection(DecisionStep::CancelWaiting)
                .count(),
            requeued: self.retries().count(),
        }
    }

    /// A ordem é também a das testemunhas exigidas por resume.
    pub fn retries(&self) -> impl Iterator<Item = AttemptId> + '_ {
        self.projection.selection(DecisionStep::RetryWatched)
    }

    /// Os comandos administrativos não aceitam provas textuais de limpeza.
    pub fn record(self) -> Result<RecoveryReceipt, RecoveryFailure> {
        if self.projection.retries() {
            return Err(RecoveryFailure::rejected(ScratchError::Selection));
        }
        self.check_evidence().map_err(RecoveryFailure::rejected)?;
        let before = self.before();
        let mut echo;
        let mut direct;
        let store = if before.echo {
            let contract =
                EchoContract::pinned().map_err(|error| RecoveryFailure::rejected(error.into()))?;
            echo =
                EchoQueue::open_plan(&self.review, &contract).map_err(RecoveryFailure::opening)?;
            &mut echo.store
        } else {
            direct = ScratchQueue::open_plan(&self.review).map_err(RecoveryFailure::opening)?;
            &mut direct
        };
        let confirmed = self.cancellations(store, before)?;
        self.verify(store, before, confirmed)
    }

    /// Repor em espera conserva a tentativa e não emite um novo pedido.
    /// Os pares seguem a ordem de retries() e cada testemunha é verificada
    /// antes da abertura e novamente sob o bloqueio da própria fila.
    pub fn resume(
        mut self,
        contract: &EchoContract,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(EchoQueue, RecoveryReceipt), RecoveryFailure> {
        let before = self.before();
        self.check_witnesses(witnesses)
            .map_err(RecoveryFailure::rejected)?;
        self.check_evidence().map_err(RecoveryFailure::rejected)?;
        self.review
            .claim_delivery()
            .map_err(RecoveryFailure::rejected)?;
        self.check_evidence().map_err(RecoveryFailure::rejected)?;
        let mut queue =
            EchoQueue::open_plan(&self.review, contract).map_err(RecoveryFailure::opening)?;
        let receipt = self.retry_opened(&mut queue, before, witnesses)?;
        Ok((queue, receipt))
    }

    fn check_witnesses(
        &self,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(), ScratchError> {
        if witnesses.is_empty() || witnesses.len() != self.retries().count() {
            return Err(ScratchError::Selection);
        }
        let original = self.review.original_jobs()?;
        for (id, (watch, cleanup)) in self.retries().zip(witnesses) {
            cleanup.require_empty()?;
            let mut job = self.projection.job(id)?.clone();
            job.state = State::Interrupted;
            watch.check_recovery(&self.review, &job, &original)?;
        }
        Ok(())
    }
}

impl Projection {
    fn job(&self, id: AttemptId) -> Result<&Job, ScratchError> {
        self.jobs
            .binary_search_by_key(&id.job_id, |j| j.id)
            .map(|index| &self.jobs[index])
            .map_err(|_| ScratchError::Selection)
    }

    fn reviews(
        &self,
        store: &mut ScratchQueue,
        step: DecisionStep,
    ) -> Result<Vec<LossReview>, ScratchError> {
        store.check()?;
        self.selection(step)
            .map(|id| store.review_interrupted(id))
            .collect()
    }
}

impl RecoveryPlan {
    // Cada publicação invalida as revisões anteriores. Preparar a revisão
    // de cada grupo na fila já atualizada, mantendo o mesmo bloqueio.
    fn cancellations(
        &self,
        store: &mut ScratchQueue,
        before: ScratchSummary,
    ) -> Result<DecisionCounts, RecoveryFailure> {
        let mut confirmed = DecisionCounts::default();
        for step in [DecisionStep::Abandon, DecisionStep::CancelWaiting] {
            let count = self.projection.selection(step).count();
            if count == 0 {
                continue;
            }
            let failed = |error| RecoveryFailure::decision(error, before, step, confirmed);
            self.check_evidence().map_err(failed)?;
            if step == DecisionStep::Abandon {
                let reviews = self.projection.reviews(store, step).map_err(failed)?;
                store
                    .abandon(&reviews.iter().collect::<Vec<_>>())
                    .map_err(failed)?;
            } else {
                let ids = self.projection.selection(step).collect::<Vec<_>>();
                store.cancel_waiting(&ids).map_err(failed)?;
            }
            confirmed.include(step, count);
        }
        Ok(confirmed)
    }

    fn retry_opened(
        self,
        queue: &mut EchoQueue,
        before: ScratchSummary,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<RecoveryReceipt, RecoveryFailure> {
        let step = DecisionStep::RetryWatched;
        // Reconfirmar o conjunto sob o bloqueio antes de qualquer desistência.
        // Só publicar a retoma no fim, depois de conferir as revisões novas.
        let preflight =
            |error| RecoveryFailure::decision(error, before, step, DecisionCounts::default());
        let reviews = self
            .projection
            .reviews(&mut queue.store, step)
            .map_err(preflight)?;
        let mut items = watched(&reviews, witnesses);
        let mut recovery = queue
            .prepare_watched(&mut items, self.review.delivery())
            .map_err(preflight)?;
        let mut confirmed = self.cancellations(recovery.store(), before)?;
        let failed = |error| RecoveryFailure::decision(error, before, step, confirmed);
        self.check_evidence().map_err(failed)?;
        let reviews = self
            .projection
            .reviews(recovery.store(), step)
            .map_err(failed)?;
        let mut items = watched(&reviews, witnesses);
        recovery.publish(&mut items).map_err(failed)?;
        confirmed.include(step, reviews.len());
        self.verify(&mut queue.store, before, confirmed)
    }

    fn verify(
        self,
        store: &mut ScratchQueue,
        before: ScratchSummary,
        confirmed: DecisionCounts,
    ) -> Result<RecoveryReceipt, RecoveryFailure> {
        let failed = |error| RecoveryFailure {
            confirmed,
            ..RecoveryFailure::new(RecoveryStage::Verification, error, before.running)
        };
        store.check().map_err(failed)?;
        self.check_evidence().map_err(failed)?;
        if self.projection.jobs != store.jobs() {
            return Err(failed(QueueError::DocumentChanged.into()));
        }
        Ok(RecoveryReceipt {
            newly_interrupted: before.running,
            changed: self.projection.changes.len(),
            confirmed,
            after: ScratchSummary::from_jobs(
                before.version,
                before.echo,
                before.shared,
                Publication::Settled,
                store.jobs(),
            ),
        })
    }
}

fn watched<'a, 'child>(
    reviews: &'a [LossReview],
    witnesses: &'a mut [(&mut EchoWatch<'child>, ProcessCleanup)],
) -> Vec<(&'a LossReview, &'a mut EchoWatch<'child>, ProcessCleanup)> {
    reviews
        .iter()
        .zip(witnesses)
        .map(|(review, (watch, cleanup))| (review, &mut **watch, *cleanup))
        .collect()
}
