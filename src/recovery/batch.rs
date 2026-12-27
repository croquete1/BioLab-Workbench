//! Seleção tipada para o detentor das guardas. Emprestar a fila e os
//! detentores impede trocar a abertura ou as tentativas entre as duas fases.

use super::{
    assessment::index, AttemptId, CustodiedAttempt, CustodyRecovery, PendingFinish,
    ReconcileAction, ReleaseError,
};
use crate::queue::{
    history::{HistoryError, HistoryPlan},
    ProcessCleanup, Queue, QueueError, MAX_JOBS,
};
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::{self, Write as _};
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ReconcileRequest {
    pub id: AttemptId,
    pub action: ReconcileAction,
}

#[derive(Debug)]
pub enum BatchError {
    Empty,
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
            Self::Empty | Self::MissingGuard(_) | Self::ObservationsMismatch => None,
        }
    }
}

enum Pending<'a> {
    Retry(CustodyRecovery<'a>),
    Finish(PendingFinish<'a>),
}

#[must_use = "obter observações novas para este lote ou abandonar a seleção"]
pub struct Reconciliation<'a> {
    queue: &'a mut Queue,
    root: &'a Path,
    operations: BTreeMap<AttemptId, Pending<'a>>,
    history: Option<HistoryPlan>,
}

impl Queue {
    /// Preparar sem alterar estados, remover ficheiros ou observar processos.
    /// O pedido seleciona guardas originais e nunca substitui uma guarda ausente.
    pub fn prepare_reconciliation<'a>(
        &'a mut self,
        root: &'a Path,
        owners: &'a mut [CustodiedAttempt],
        requests: &[ReconcileRequest],
    ) -> Result<Reconciliation<'a>, BatchError> {
        if requests.is_empty() {
            return Err(BatchError::Empty);
        }
        if requests.len() > MAX_JOBS {
            return Err(QueueError::Full.into());
        }
        self.check_root(root)?;
        self.check_document()?;
        let mut available = index(self, owners.iter_mut())?;
        let mut jobs = BTreeSet::new();
        let mut operations = BTreeMap::new();
        for &ReconcileRequest { id, action } in requests {
            if !jobs.insert(id.job_id) {
                return Err(QueueError::DuplicateOutcome.into());
            }
            let owner = available.remove(&id).ok_or(BatchError::MissingGuard(id))?;
            let pending = match action {
                ReconcileAction::Retry => Pending::Retry(owner.recovery(self)?),
                ReconcileAction::Finish => Pending::Finish(owner.terminal(self)?),
            };
            let guard = match &pending {
                Pending::Retry(item) => &item.owner.guard,
                Pending::Finish(item) => &item.owner.guard,
            };
            guard
                .check_inventory(action)
                .map_err(ReleaseError::Workspace)?;
            operations.insert(id, pending);
        }
        self.check_root(root)?;
        self.check_document()?;
        Ok(Reconciliation {
            queue: self,
            root,
            operations,
            history: None,
        })
    }
}

impl Reconciliation<'_> {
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
            HistoryPlan::for_open_queue(self.queue, line, previous, destination)
                .map_err(BatchError::History)?,
        );
        Ok(self)
    }

    /// O chamador de confiança tem de observar cada árvore depois de preparar
    /// o lote. O tipo da observação não comprova a sua origem ou atualidade.
    /// Uma falha consome o plano, preservando as guardas no chamador.
    pub fn record(self, observations: &[(AttemptId, ProcessCleanup)]) -> Result<(), BatchError> {
        if observations.len() != self.operations.len() {
            return Err(BatchError::ObservationsMismatch);
        }
        let mut trees = BTreeMap::new();
        for &(id, tree) in observations {
            if !self.operations.contains_key(&id) || trees.insert(id, tree).is_some() {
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
        let history = self
            .history
            .as_ref()
            .map(HistoryPlan::stage)
            .transpose()
            .map_err(BatchError::History)?;
        self.queue.check_root(self.root)?;
        self.queue.reconcile_custodied(retries, finishes)?;
        if let Some(history) = history {
            history
                .publish(self.queue, self.root)
                .map_err(BatchError::PublishedWithoutHistory)?;
        }
        Ok(())
    }
}
