//! A fila fica disponível enquanto se observam as árvores. Conferir a mesma
//! abertura e a fotografia inteira quando chegar a última observação.

use super::{
    assessment::index, AttemptId, CustodiedAttempt, CustodyRecovery, PendingFinish,
    ReconcileAction, ReleaseError,
};
use crate::queue::{
    history::{HistoryError, HistoryPlan, ReviewedQueue},
    ProcessCleanup, Queue, QueueError, MAX_JOBS,
};
use crate::workspace::RemovalProgress;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::{self, Write as _};
use std::path::{Path, PathBuf};
use std::sync::Arc;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ReconcileRequest {
    pub id: AttemptId,
    pub action: ReconcileAction,
}

/// Correlação local com uma seleção específica, mesmo se outra fila tiver
/// os mesmos pares de ID e tentativa. Não é uma credencial de execução.
#[must_use = "observar a árvore desta tentativa ou abandonar a observação"]
pub struct PendingObservation {
    batch: Arc<()>,
    id: AttemptId,
}

#[must_use = "entregar a observação ao lote que lhe deu origem"]
pub struct TreeObservation {
    pending: PendingObservation,
    tree: ProcessCleanup,
}

impl PendingObservation {
    pub fn attempt_id(&self) -> AttemptId {
        self.id
    }

    /// O supervisor de confiança continua responsável pela identidade
    /// dos processos e pelo resultado efetivo da observação.
    pub fn complete(self, tree: ProcessCleanup) -> TreeObservation {
        TreeObservation {
            pending: self,
            tree,
        }
    }
}

#[derive(Debug)]
pub enum BatchError {
    Empty,
    NoRefusal,
    MissingGuard(AttemptId),
    ObservationsMismatch,
    Release(ReleaseError),
    History(HistoryError),
    /// A fila já mudou. Inspecionar os documentos antes de outra operação.
    PublishedWithoutHistory(HistoryError),
}

impl From<ReleaseError> for BatchError {
    fn from(error: ReleaseError) -> Self {
        Self::Release(error)
    }
}

impl From<QueueError> for BatchError {
    fn from(error: QueueError) -> Self {
        Self::Release(error.into())
    }
}

impl fmt::Display for BatchError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Empty => out.write_str("nenhuma tentativa selecionada"),
            Self::NoRefusal => out.write_str("nenhuma remoção retida após recusa do sistema"),
            Self::MissingGuard(id) => write!(
                out,
                "falta a guarda da tentativa {}/{}",
                id.job_id, id.attempt
            ),
            Self::ObservationsMismatch => {
                out.write_str("as observações não cobrem exatamente as tentativas selecionadas")
            }
            Self::Release(error) => error.fmt(out),
            Self::History(error) => error.fmt(out),
            Self::PublishedWithoutHistory(_) => {
                out.write_str("fila já gravada. Conferir o histórico sem repetir a reconciliação")
            }
        }
    }
}

impl std::error::Error for BatchError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Release(error) => Some(error),
            Self::History(error) | Self::PublishedWithoutHistory(error) => Some(error),
            Self::Empty | Self::NoRefusal | Self::MissingGuard(_) | Self::ObservationsMismatch => {
                None
            }
        }
    }
}

enum Pending<'a> {
    Retry(CustodyRecovery<'a>),
    Finish(PendingFinish<'a>),
}

impl<'a> Pending<'a> {
    fn continuation(&self) -> Option<RemovalProgress> {
        match self {
            Self::Retry(item) => item.continuation,
            Self::Finish(item) => item.continuation,
        }
    }

    fn select(
        queue: &Queue,
        owner: &'a mut CustodiedAttempt,
        action: ReconcileAction,
        after_refusal: bool,
    ) -> Result<Self, ReleaseError> {
        let guard = &owner.guard;
        if after_refusal && guard.custody.removal_blocked() {
            let continuation = Some(guard.custody.remaining(
                &guard.workspace,
                &guard.plan,
                action,
            )?);
            return match action {
                ReconcileAction::Retry => {
                    let attempt = guard.bind(queue)?;
                    Ok(Self::Retry(CustodyRecovery {
                        owner,
                        attempt,
                        continuation,
                    }))
                }
                ReconcileAction::Finish => {
                    let mut pending = owner.terminal(queue)?;
                    pending.continuation = continuation;
                    Ok(Self::Finish(pending))
                }
            };
        }
        let pending = match action {
            ReconcileAction::Retry => Self::Retry(owner.recovery(queue)?),
            ReconcileAction::Finish => Self::Finish(owner.terminal(queue)?),
        };
        let guard = match &pending {
            Self::Retry(item) => &item.owner.guard,
            Self::Finish(item) => &item.owner.guard,
        };
        guard.check_inventory(action)?;
        Ok(pending)
    }
}

#[must_use = "obter observações novas para este lote ou abandonar a seleção"]
pub struct Reconciliation<'a> {
    batch: Arc<()>,
    reviewed: ReviewedQueue,
    root: PathBuf,
    operations: BTreeMap<AttemptId, Pending<'a>>,
    history: Option<HistoryPlan>,
}

impl Queue {
    /// Preparar sem alterar estados, remover ficheiros ou observar processos.
    /// O pedido seleciona guardas originais e nunca substitui uma guarda ausente.
    pub fn prepare_reconciliation<'a>(
        &self,
        root: &Path,
        owners: &'a mut [CustodiedAttempt],
        requests: &[ReconcileRequest],
    ) -> Result<Reconciliation<'a>, BatchError> {
        self.prepare_custody_batch(root, owners.iter_mut(), requests, false)
    }

    /// Continuar explicitamente uma remoção recusada pelo SO. Exige pelo
    /// menos uma guarda com o resto exato do inventário inicial. As demais
    /// tentativas selecionadas seguem as verificações habituais do lote.
    pub fn prepare_after_refusal<'a>(
        &self,
        root: &Path,
        owners: &'a mut [CustodiedAttempt],
        requests: &[ReconcileRequest],
    ) -> Result<Reconciliation<'a>, BatchError> {
        self.prepare_custody_batch(root, owners.iter_mut(), requests, true)
    }

    pub(crate) fn prepare_custody_batch<'a>(
        &self,
        root: &Path,
        owners: impl ExactSizeIterator<Item = &'a mut CustodiedAttempt>,
        requests: &[ReconcileRequest],
        after_refusal: bool,
    ) -> Result<Reconciliation<'a>, BatchError> {
        if requests.is_empty() {
            return Err(BatchError::Empty);
        }
        if requests.len() > MAX_JOBS {
            return Err(QueueError::Full.into());
        }
        let root = std::path::absolute(root).map_err(QueueError::Io)?;
        self.check_root(&root)?;
        self.check_document()?;
        let mut available = index(self, owners)?;
        let mut jobs = BTreeSet::new();
        let mut operations = BTreeMap::new();
        for &ReconcileRequest { id, action } in requests {
            if !jobs.insert(id.job_id) {
                return Err(QueueError::DuplicateOutcome.into());
            }
            let owner = available.remove(&id).ok_or(BatchError::MissingGuard(id))?;
            let pending = Pending::select(self, owner, action, after_refusal)?;
            operations.insert(id, pending);
        }
        if after_refusal && operations.values().all(|op| op.continuation().is_none()) {
            return Err(BatchError::NoRefusal);
        }
        self.check_root(&root)?;
        Ok(Reconciliation {
            batch: Arc::new(()),
            reviewed: ReviewedQueue::capture(self)?,
            root,
            operations,
            history: None,
        })
    }
}

impl Reconciliation<'_> {
    /// Obter antes de observar. A resposta pode regressar noutra ordem
    /// ou thread, mas só é aceite na seleção que a solicitou.
    pub fn begin_observation(&self, id: AttemptId) -> Result<PendingObservation, BatchError> {
        if !self.operations.contains_key(&id) {
            return Err(BatchError::ObservationsMismatch);
        }
        Ok(PendingObservation {
            batch: Arc::clone(&self.batch),
            id,
        })
    }

    /// Ordem estável para apresentar o lote. As observações podem chegar noutra ordem.
    pub fn requests(&self) -> impl ExactSizeIterator<Item = ReconcileRequest> + '_ {
        self.operations
            .iter()
            .map(|(&id, operation)| ReconcileRequest {
                id,
                action: match operation {
                    Pending::Retry(_) => ReconcileAction::Retry,
                    Pending::Finish(_) => ReconcileAction::Finish,
                },
            })
    }

    /// Entradas conhecidas que ainda falta remover em cada área retida.
    /// Sem caminhos, identidade de ficheiros ou autorização de retoma.
    pub fn continuations(&self) -> impl Iterator<Item = (AttemptId, RemovalProgress)> + '_ {
        self.operations
            .iter()
            .filter_map(|(&id, op)| op.continuation().map(|progress| (id, progress)))
    }

    /// A decisão gravada deriva das guardas já selecionadas. O histórico
    /// de entrada só serve para conferir o percurso e a fotografia inicial.
    pub fn with_history(
        mut self,
        previous: Option<&Path>,
        destination: &Path,
    ) -> Result<Self, BatchError> {
        if self.history.is_some() {
            return Err(BatchError::History(HistoryError::DestinationChanged));
        }
        let mut line = "reconcile".to_owned();
        for ReconcileRequest { id, action } in self.requests() {
            let verb = match action {
                ReconcileAction::Retry => "retry",
                ReconcileAction::Finish => "finish",
            };
            write!(line, "\t{verb}/{}/{}", id.job_id, id.attempt).expect("texto em memória");
        }
        self.history = Some(
            self.reviewed
                .history(line, previous, destination)
                .map_err(BatchError::History)?,
        );
        Ok(self)
    }

    /// O chamador de confiança tem de observar cada árvore depois de preparar
    /// o lote. O tipo da observação não comprova a sua origem ou atualidade.
    /// Uma falha consome o plano, preservando as guardas no chamador.
    pub fn record(
        self,
        queue: &mut Queue,
        observations: Vec<TreeObservation>,
    ) -> Result<(), BatchError> {
        if observations.len() != self.operations.len() {
            return Err(BatchError::ObservationsMismatch);
        }
        let mut trees = BTreeMap::new();
        for TreeObservation { pending, tree } in observations {
            if !Arc::ptr_eq(&self.batch, &pending.batch)
                || !self.operations.contains_key(&pending.id)
                || trees.insert(pending.id, tree).is_some()
            {
                return Err(BatchError::ObservationsMismatch);
            }
            tree.require_empty().map_err(ReleaseError::Observation)?;
        }
        let mut retries = Vec::new();
        let mut finishes = Vec::new();
        for (id, operation) in self.operations {
            let tree = trees.remove(&id).ok_or(BatchError::ObservationsMismatch)?;
            match operation {
                Pending::Retry(pending) => retries.push((pending, tree)),
                Pending::Finish(pending) => finishes.push((pending, tree)),
            }
        }
        self.reviewed
            .verify(queue)
            .map_err(ReleaseError::Observation)?;
        let history = self
            .history
            .as_ref()
            .map(HistoryPlan::stage)
            .transpose()
            .map_err(BatchError::History)?;
        queue.check_root(&self.root)?;
        queue.reconcile_custodied(retries, finishes)?;
        if let Some(history) = history {
            history
                .publish(queue, &self.root)
                .map_err(BatchError::PublishedWithoutHistory)?;
        }
        Ok(())
    }
}
