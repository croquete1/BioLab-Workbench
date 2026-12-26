//! Coordenação explícita de metadados e temporários próprios, sem executor.
//! A associação inicial e a observação da árvore cabem ao supervisor de confiança.

use crate::queue::{InterruptedAttempt, ProcessCleanup, Queue, RecoveryError};
use crate::workspace::{OutputPlan, TaskWorkspace, WorkspaceError};
use std::fmt;
use std::path::Path;

#[derive(Debug)]
pub enum ReleaseError {
    Observation(RecoveryError),
    Workspace(WorkspaceError),
    AlreadyReleased,
}

impl fmt::Display for ReleaseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Observation(error) => error.fmt(f),
            Self::Workspace(error) => error.fmt(f),
            Self::AlreadyReleased => f.write_str("temporários já libertados"),
        }
    }
}

impl std::error::Error for ReleaseError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Observation(error) => Some(error),
            Self::Workspace(error) => Some(error),
            Self::AlreadyReleased => None,
        }
    }
}

/// Posse exclusiva até à libertação. Abandonar uma observação pendente preserva
/// a pasta para reconciliação, mesmo em pânico. Não existe adoção por caminho.
#[must_use = "a observação pendente exige libertação ou reconciliação explícita"]
pub struct PendingRecovery {
    attempt: Option<InterruptedAttempt>,
    workspace: TaskWorkspace,
    plan: OutputPlan,
}

/// Confirmação local, não serializável. Não confere autorização de execução.
#[derive(Debug)]
pub struct ReleasedAttempt(InterruptedAttempt);

impl PendingRecovery {
    pub fn new(
        attempt: InterruptedAttempt,
        mut workspace: TaskWorkspace,
        plan: OutputPlan,
    ) -> Self {
        workspace.defer_cleanup();
        Self {
            attempt: Some(attempt),
            workspace,
            plan,
        }
    }

    pub fn path(&self) -> &Path {
        self.workspace.path()
    }

    /// Remover apenas a área vinculada, mesmo que a fila já tenha recebido
    /// um cancelamento. Esta operação nunca altera a fila ou inicia uma tarefa.
    pub fn release(&mut self, tree: ProcessCleanup) -> Result<ReleasedAttempt, ReleaseError> {
        if self.attempt.is_none() {
            return Err(ReleaseError::AlreadyReleased);
        }
        tree.require_empty().map_err(ReleaseError::Observation)?;
        self.workspace
            .finish_observed(&self.plan)
            .map_err(ReleaseError::Workspace)?;
        self.attempt
            .take()
            .map(ReleasedAttempt)
            .ok_or(ReleaseError::AlreadyReleased)
    }
}

impl Queue {
    /// Uma confirmação não é uma reserva. Revalidar o lote inteiro antes de
    /// gravar, incluindo cancelamentos e mudanças de tentativa ou de abertura.
    pub fn requeue_released(&mut self, released: &[&ReleasedAttempt]) -> Result<(), RecoveryError> {
        self.requeue_checked(
            released
                .iter()
                .map(|release| (&release.0, ProcessCleanup::ConfirmedEmpty)),
        )
    }
}
