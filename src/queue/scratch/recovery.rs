//! O plano é local e descartável. Se a abertura interromper trabalho e a
//! decisão seguinte falhar, a recuperação nunca tenta desfazer a primeira escrita.
mod comparison;
mod projection;
use self::projection::Projection;
pub use self::projection::{RecoveryAction, RecoveryChange};
use super::{
    echo::{EchoContract, EchoQueue, EchoWatch},
    review_reopening, AttemptId, Job, LossReview, ProcessCleanup, Publication, QueueError,
    ScratchError, ScratchQueue, ScratchReopeningReview, ScratchSummary, State, MAX_SLOTS,
};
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
}

impl RecoveryFailure {
    fn new(stage: RecoveryStage, cause: ScratchError, newly_interrupted: usize) -> Self {
        Self {
            stage,
            cause,
            newly_interrupted,
        }
    }

    fn rejected(cause: ScratchError) -> Self {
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
    pub after: ScratchSummary,
}

#[must_use = "confira a seleção e os efeitos antes de decidir"]
pub struct RecoveryPlan {
    review: ScratchReopeningReview,
    projection: Projection,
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
        review.check_layout()?;
        let projection = Projection::new(
            review.original_jobs()?,
            action,
            review.publication().summary,
        )?;
        Ok(Self { review, projection })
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

    /// Os comandos administrativos não aceitam provas textuais de limpeza.
    pub fn record(self) -> Result<RecoveryReceipt, RecoveryFailure> {
        if self.projection.retries() {
            return Err(RecoveryFailure::rejected(ScratchError::Selection));
        }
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
        self.projection.record_opened(store, before)
    }

    /// Repor em espera conserva a tentativa e não emite um novo pedido.
    /// Os pares seguem a ordem das alterações e cada testemunha é verificada
    /// antes da abertura e novamente sob o bloqueio da própria fila.
    pub fn resume(
        self,
        contract: &EchoContract,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(EchoQueue, RecoveryReceipt), RecoveryFailure> {
        let before = self.before();
        self.check_witnesses(witnesses)
            .map_err(RecoveryFailure::rejected)?;
        let mut queue =
            EchoQueue::open_plan(&self.review, contract).map_err(RecoveryFailure::opening)?;
        let receipt = self
            .projection
            .retry_opened(&mut queue, before, witnesses)?;
        Ok((queue, receipt))
    }

    fn check_witnesses(
        &self,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(), ScratchError> {
        if !self.projection.retries() || witnesses.len() != self.changes().len() {
            return Err(ScratchError::Selection);
        }
        for (change, (watch, cleanup)) in self.changes().iter().zip(witnesses) {
            cleanup.require_empty()?;
            let mut job = self.projection.job(change.id)?.clone();
            job.state = State::Interrupted;
            watch.check_recovery(&self.review, &job)?;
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

    fn reviews(&self, store: &mut ScratchQueue) -> Result<Vec<LossReview>, ScratchError> {
        store.check()?;
        self.changes
            .iter()
            .map(|change| store.review_interrupted(change.id))
            .collect()
    }

    fn record_opened(
        self,
        store: &mut ScratchQueue,
        before: ScratchSummary,
    ) -> Result<RecoveryReceipt, RecoveryFailure> {
        let decision = |error| RecoveryFailure::new(RecoveryStage::Decision, error, before.running);
        if let Some(first) = self
            .changes
            .first()
            .filter(|change| change.to == State::Cancelled)
        {
            if first.from == State::Queued {
                let ids = self
                    .changes
                    .iter()
                    .map(|change| change.id)
                    .collect::<Vec<_>>();
                store.cancel_waiting(&ids).map_err(decision)?;
            } else {
                let reviews = self.reviews(store).map_err(decision)?;
                store
                    .abandon(&reviews.iter().collect::<Vec<_>>())
                    .map_err(decision)?;
            }
        }
        self.verify(store, before)
    }

    fn retry_opened(
        self,
        queue: &mut EchoQueue,
        before: ScratchSummary,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<RecoveryReceipt, RecoveryFailure> {
        let decision = |error| RecoveryFailure::new(RecoveryStage::Decision, error, before.running);
        let reviews = self.reviews(&mut queue.store).map_err(decision)?;
        let mut items = reviews
            .iter()
            .zip(witnesses)
            .map(|(review, (watch, cleanup))| (review, &mut **watch, *cleanup))
            .collect::<Vec<_>>();
        queue.retry_watched(&mut items).map_err(decision)?;
        self.verify(&mut queue.store, before)
    }

    fn verify(
        self,
        store: &mut ScratchQueue,
        before: ScratchSummary,
    ) -> Result<RecoveryReceipt, RecoveryFailure> {
        let failed =
            |error| RecoveryFailure::new(RecoveryStage::Verification, error, before.running);
        store.check().map_err(failed)?;
        if self.jobs != store.jobs() {
            return Err(failed(QueueError::DocumentChanged.into()));
        }
        Ok(RecoveryReceipt {
            newly_interrupted: before.running,
            changed: self.changes.len(),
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
