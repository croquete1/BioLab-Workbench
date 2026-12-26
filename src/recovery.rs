//! Coordenação explícita de metadados e temporários próprios, sem executor.
//! A associação aos processos e a observação da árvore cabem ao supervisor de confiança.

use crate::queue::{InterruptedAttempt, Job, ProcessCleanup, Queue, QueueError, RecoveryError};
use crate::workspace::{OutputPlan, TaskWorkspace, WorkspaceError};
use std::fmt;
use std::path::{Path, PathBuf};

#[derive(Debug)]
pub enum ReleaseError {
    Queue(QueueError),
    Observation(RecoveryError),
    Workspace(WorkspaceError),
    NotCurrentHead,
    DifferentJob,
    AlreadyReleased,
}

impl From<QueueError> for ReleaseError {
    fn from(error: QueueError) -> Self {
        Self::Queue(error)
    }
}

impl From<WorkspaceError> for ReleaseError {
    fn from(error: WorkspaceError) -> Self {
        Self::Workspace(error)
    }
}

impl fmt::Display for ReleaseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Queue(error) => error.fmt(f),
            Self::Observation(error) => error.fmt(f),
            Self::Workspace(error) => error.fmt(f),
            Self::NotCurrentHead => f.write_str("primeira tarefa diferente da prevista"),
            Self::DifferentJob => f.write_str("fila ou chave diferente da prevista"),
            Self::AlreadyReleased => f.write_str("temporários já libertados"),
        }
    }
}

impl std::error::Error for ReleaseError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Queue(error) => Some(error),
            Self::Observation(error) => Some(error),
            Self::Workspace(error) => Some(error),
            Self::NotCurrentHead | Self::DifferentJob | Self::AlreadyReleased => None,
        }
    }
}

/// A guarda existe antes de entregar a pasta a qualquer produtor. Abandoná-la
/// preserva os temporários para reconciliação, mesmo em pânico ou sem fila.
#[must_use = "a área sob guarda exige libertação ou reconciliação explícita"]
pub struct GuardedAttempt {
    source: PathBuf,
    running: Job,
    workspace: TaskWorkspace,
    plan: OutputPlan,
}

/// Só a guarda original pode passar a uma observação pendente. Não se pode
/// substituir o plano, trocar a pasta ou adotar uma pasta por caminho.
#[must_use = "observar a árvore antes de libertar os temporários"]
pub struct PendingRecovery<'a> {
    attempt: Option<InterruptedAttempt>,
    guard: &'a mut GuardedAttempt,
}

/// Confirmação local, não serializável. Não confere autorização de execução.
#[derive(Debug)]
pub struct ReleasedAttempt(InterruptedAttempt);

impl GuardedAttempt {
    pub fn path(&self) -> &Path {
        self.workspace.path()
    }

    /// O plano é imutável. Recusar antes de criar qualquer diretório.
    pub fn output_path(&self, relative: &str) -> Result<PathBuf, WorkspaceError> {
        if !self.plan.allows(relative) {
            return Err(WorkspaceError::InvalidOutputPath);
        }
        self.workspace.output_path(relative)
    }

    /// Chamar antes da observação de saída, inclusive após reabrir a fila.
    /// O diretório da fila tem de continuar estável e de confiança.
    pub fn recovery(&mut self, queue: &Queue) -> Result<PendingRecovery<'_>, ReleaseError> {
        self.ensure_pending()?;
        if queue.storage_path() != self.source {
            return Err(ReleaseError::DifferentJob);
        }
        let job = &self.running;
        let attempt = queue.interrupted_attempt(job.id, job.attempts, &job.adapter_id)?;
        if !queue
            .get(job.id)
            .is_some_and(|current| current.key == job.key)
        {
            return Err(ReleaseError::DifferentJob);
        }
        Ok(PendingRecovery {
            attempt: Some(attempt),
            guard: self,
        })
    }

    fn ensure_pending(&self) -> Result<(), ReleaseError> {
        if self.workspace.removed()? {
            return Err(ReleaseError::AlreadyReleased);
        }
        Ok(())
    }

    /// Limpeza sem retoma (por exemplo em cancelamento ou esgotamento).
    /// Não altera metadados e nunca produz uma confirmação para recolocar.
    pub fn finish(&mut self, tree: ProcessCleanup) -> Result<(), ReleaseError> {
        self.ensure_pending()?;
        tree.require_empty().map_err(ReleaseError::Observation)?;
        self.workspace.finish_observed(&self.plan)?;
        Ok(())
    }
}

impl PendingRecovery<'_> {
    pub fn path(&self) -> &Path {
        self.guard.path()
    }

    /// Remover apenas a área vinculada, mesmo que a fila já tenha recebido
    /// um cancelamento. Esta operação nunca altera a fila ou inicia uma tarefa.
    pub fn release(&mut self, tree: ProcessCleanup) -> Result<ReleasedAttempt, ReleaseError> {
        self.guard.finish(tree)?;
        self.attempt
            .take()
            .map(ReleasedAttempt)
            .ok_or(ReleaseError::AlreadyReleased)
    }
}

impl Queue {
    /// Regista apenas metadados. O plano corresponde à cópia integral da
    /// primeira tarefa. A criação falhada não consome uma tentativa e uma
    /// gravação falhada não entrega a pasta a um produtor.
    pub fn start_guarded(
        &mut self,
        expected: &Job,
        root: &Path,
        plan: OutputPlan,
    ) -> Result<GuardedAttempt, ReleaseError> {
        if self.next_for_start()? != Some(expected) {
            return Err(ReleaseError::NotCurrentHead);
        }
        let source = self.storage_path().to_owned();
        let mut workspace = TaskWorkspace::create(root, "attempt")?;
        // Mesmo uma tentativa sem saídas precisa de admitir o marcador.
        workspace.collect_allowed(&plan)?;
        if self.start_next()? != Some(expected.id) {
            return Err(ReleaseError::NotCurrentHead);
        }
        let running = self.get(expected.id).ok_or(QueueError::UnknownJob)?.clone();
        workspace.defer_cleanup();
        Ok(GuardedAttempt {
            source,
            running,
            workspace,
            plan,
        })
    }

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
