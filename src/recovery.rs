//! Coordenação explícita de metadados e temporários próprios, sem executor.
//! A associação aos processos e a observação da árvore cabem ao supervisor de confiança.

mod output;

pub use output::{OutputStream, MAX_OUTPUT_CHUNK_BYTES};

use crate::queue::{InterruptedAttempt, Job, ProcessCleanup, Queue, QueueError, RecoveryError};
use crate::workspace::{Custody, OutputPlan, RemovalSite, TaskWorkspace, WorkspaceError};
use std::fmt;
use std::path::{Path, PathBuf};
use std::sync::Arc;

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
    custody: Custody,
}

/// Só a guarda original pode passar a uma observação pendente. Não se pode
/// substituir o plano, trocar a pasta ou adotar uma pasta por caminho.
#[must_use = "observar a árvore antes de libertar os temporários"]
pub struct PendingRecovery<'a> {
    attempt: Option<InterruptedAttempt>,
    guard: &'a mut GuardedAttempt,
}

/// Confirmação local, não serializável. Não confere autorização de execução.
pub struct ReleasedAttempt {
    attempt: InterruptedAttempt,
    site: Arc<RemovalSite>,
}

impl fmt::Debug for ReleasedAttempt {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ReleasedAttempt").finish_non_exhaustive()
    }
}

/// O observador conserva esta guarda fora do produtor. Este percurso aceita
/// apenas bytes e um nome declarado. Não entrega o caminho da área.
#[must_use = "reter no observador até à libertação dos temporários"]
pub struct CustodiedAttempt {
    guard: GuardedAttempt,
    opening: Arc<()>,
}

#[must_use = "confirmar novamente a árvore nesta abertura da fila"]
pub struct CustodyRecovery<'a> {
    owner: &'a mut CustodiedAttempt,
    attempt: InterruptedAttempt,
}

impl CustodiedAttempt {
    /// Antes de observar a árvore, inclusive após perder a abertura original.
    /// Nunca recria uma guarda a partir de dados gravados no disco.
    pub fn recovery(&mut self, queue: &Queue) -> Result<CustodyRecovery<'_>, ReleaseError> {
        self.guard.custody.can_recover()?;
        let attempt = self.guard.bind(queue)?;
        Ok(CustodyRecovery {
            owner: self,
            attempt,
        })
    }

    /// Descartar sem emitir prova para retoma, inclusive após escrita parcial
    /// quando a identidade e o tamanho efetivo ainda puderam ser registados.
    pub fn finish(&mut self, tree: ProcessCleanup) -> Result<(), ReleaseError> {
        self.guard.ensure_pending()?;
        tree.require_empty().map_err(ReleaseError::Observation)?;
        let guard = &mut self.guard;
        guard.custody.finish(&mut guard.workspace, &guard.plan)?;
        Ok(())
    }
}

impl CustodyRecovery<'_> {
    /// A observação é consumida. A renovação exige outra captura e nova
    /// confirmação da árvore. Nunca apaga um nome que tenha reaparecido.
    pub fn release(self, tree: ProcessCleanup) -> Result<ReleasedAttempt, ReleaseError> {
        tree.require_empty().map_err(ReleaseError::Observation)?;
        let guard = &mut self.owner.guard;
        let site = guard.custody.release(&mut guard.workspace, &guard.plan)?;
        Ok(ReleasedAttempt {
            attempt: self.attempt,
            site,
        })
    }
}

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
        let attempt = self.bind(queue)?;
        Ok(PendingRecovery {
            attempt: Some(attempt),
            guard: self,
        })
    }

    fn bind(&self, queue: &Queue) -> Result<InterruptedAttempt, ReleaseError> {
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
        Ok(attempt)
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
        self.remove_observed(tree).map(drop)
    }

    fn remove_observed(&mut self, tree: ProcessCleanup) -> Result<Arc<RemovalSite>, ReleaseError> {
        self.ensure_pending()?;
        tree.require_empty().map_err(ReleaseError::Observation)?;
        Ok(self
            .custody
            .release_external(&mut self.workspace, &self.plan)?)
    }
}

impl PendingRecovery<'_> {
    pub fn path(&self) -> &Path {
        self.guard.path()
    }

    /// Remover apenas a área vinculada, mesmo que a fila já tenha recebido
    /// um cancelamento. Esta operação nunca altera a fila ou inicia uma tarefa.
    pub fn release(&mut self, tree: ProcessCleanup) -> Result<ReleasedAttempt, ReleaseError> {
        let site = self.guard.remove_observed(tree)?;
        self.attempt
            .take()
            .map(|attempt| ReleasedAttempt { attempt, site })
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
        let mut workspace = TaskWorkspace::unpublished(root)?;
        // Mesmo uma tentativa sem saídas precisa de admitir o marcador.
        let custody = Custody::new(&workspace, &plan)?;
        workspace.check_unpublished()?;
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
            custody,
        })
    }

    /// O observador conserva a área e o inventário. Só este percurso
    /// admite escrita por bytes e reconfirmação depois de outra abertura.
    pub fn start_custodied(
        &mut self,
        expected: &Job,
        root: &Path,
        plan: OutputPlan,
    ) -> Result<CustodiedAttempt, ReleaseError> {
        Ok(CustodiedAttempt {
            guard: self.start_guarded(expected, root, plan)?,
            opening: Arc::clone(self.opening()),
        })
    }

    /// Validar todas as observações e áreas antes da primeira remoção.
    /// A fila é publicada numa só gravação. Não há transação no sistema de
    /// ficheiros. Se uma remoção falhar, conservar as guardas para reconciliação.
    pub fn recover_custodied(
        &mut self,
        observations: Vec<(CustodyRecovery<'_>, ProcessCleanup)>,
    ) -> Result<(), ReleaseError> {
        self.validate_requeue(
            observations
                .iter()
                .map(|(pending, tree)| (&pending.attempt, *tree)),
        )
        .map_err(ReleaseError::Observation)?;
        for (pending, _) in &observations {
            let guard = &pending.owner.guard;
            guard.custody.check_release(&guard.workspace, &guard.plan)?;
        }
        // Cada remoção volta a conferir o inventário e a identidade. A
        // publicação exige ainda a ausência de todos os destinos no fim.
        let mut receipts = Vec::with_capacity(observations.len());
        for (pending, tree) in observations {
            receipts.push(pending.release(tree)?);
        }
        self.requeue_receipts(receipts.iter())
            .map_err(ReleaseError::Observation)
    }

    /// Uma confirmação não é uma reserva. Revalidar o lote inteiro antes de
    /// gravar, incluindo cancelamentos e mudanças de tentativa ou de abertura.
    pub fn requeue_released(&mut self, released: &[&ReleasedAttempt]) -> Result<(), RecoveryError> {
        self.requeue_receipts(released.iter().copied())
    }

    fn requeue_receipts<'a>(
        &mut self,
        released: impl ExactSizeIterator<Item = &'a ReleasedAttempt>,
    ) -> Result<(), RecoveryError> {
        self.requeue_checked(released.map(|release| {
            let cleanup = if release.site.still_absent() {
                ProcessCleanup::ConfirmedEmpty
            } else {
                ProcessCleanup::Unconfirmed
            };
            (&release.attempt, cleanup)
        }))
    }
}
