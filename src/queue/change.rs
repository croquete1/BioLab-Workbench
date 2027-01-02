//! Decisão administrativa local sobre uma fila existente. Nenhum descritor
//! da fila fica bloqueado enquanto o operador revê as alterações.
#[cfg(test)]
mod tests;

use super::history::{HistoryError, HistoryPlan};
use super::review::describe_scan;
use super::storage::{Origin, ReviewStorage};
use super::{
    sync_parent, AreaReview, OpenMode, Queue, QueueError, RecoveryReport, State, TrackedSnapshot,
    MAX_JOBS,
};
use crate::workspace::inventory::{review_root, ReviewScan};
use crate::workspace::{ObjectReference, WorkspaceError};
use std::collections::BTreeSet;
use std::fmt;
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug)]
pub enum QueueChange<'a> {
    /// Mesmas transições de uma reabertura, mas só após a decisão explícita.
    InterruptRunning,
    /// Pares de ID e tentativa. Nunca seleciona pelo nome da pasta.
    CancelInterrupted(&'a [(u64, u32)]),
}

#[derive(Debug)]
pub enum ChangeError {
    Queue(QueueError),
    Inspection(WorkspaceError),
    Empty,
    RunningJobs,
    Changed,
    History(HistoryError),
    PublishedWithoutHistory(HistoryError),
    /// A substituição já ocorreu. Reinspecionar, sem repetir o pedido.
    PublishedUnconfirmed(QueueError),
}

impl From<QueueError> for ChangeError {
    fn from(error: QueueError) -> Self {
        match error {
            QueueError::DurabilityUncertain(_) => Self::PublishedUnconfirmed(error),
            _ => Self::Queue(error),
        }
    }
}

impl From<WorkspaceError> for ChangeError {
    fn from(error: WorkspaceError) -> Self {
        Self::Inspection(error)
    }
}

impl fmt::Display for ChangeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Queue(error) => error.fmt(f),
            Self::Inspection(_) => f.write_str("não foi possível conferir a raiz das áreas"),
            Self::Empty => f.write_str("nenhuma tarefa selecionada para esta alteração"),
            Self::RunningJobs => f.write_str("reveja primeiro as interrupções das tarefas em curso"),
            Self::Changed => f.write_str("a fila, o bloqueio ou as áreas mudaram durante a revisão"),
            Self::History(error) => error.fmt(f),
            Self::PublishedWithoutHistory(_) => f.write_str(
                "fila já gravada. Confirmação do histórico em falta. Confira os ficheiros sem repetir a decisão",
            ),
            Self::PublishedUnconfirmed(_) => f.write_str(
                "fila substituída sem confirmação final. Confira a fila antes de qualquer nova decisão",
            ),
        }
    }
}

impl std::error::Error for ChangeError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Queue(error) | Self::PublishedUnconfirmed(error) => Some(error),
            Self::Inspection(error) => Some(error),
            Self::History(error) | Self::PublishedWithoutHistory(error) => Some(error),
            _ => None,
        }
    }
}

/// A decisão só pode incidir sobre o lote mostrado. Conservar em memória
/// também a fila completa e os metadados observados dos outros candidatos.
#[must_use = "revise a seleção antes de a registar ou abandone a revisão"]
pub struct ChangeReview {
    path: PathBuf,
    root: PathBuf,
    origin: Origin,
    _storage: ReviewStorage,
    _areas: Vec<ObjectReference>,
    snapshot: TrackedSnapshot,
    scan: ReviewScan,
    report: RecoveryReport,
    ids: BTreeSet<u64>,
    destination: State,
    history: Option<HistoryPlan>,
}

impl ChangeReview {
    pub fn prepare(path: &Path, root: &Path, change: QueueChange<'_>) -> Result<Self, ChangeError> {
        let queue = Queue::open_storage(path, sync_parent, OpenMode::Preview)?;
        let origin = queue.storage_origin()?;
        let (ids, destination) = select(queue.jobs(), change)?;
        let snapshot = TrackedSnapshot::from_open_queue(&queue)?;
        let root = std::path::absolute(root).map_err(QueueError::Io)?;
        let scan = review_root(&root, snapshot.tracking.root)?;
        let areas = scan.retain(&root, snapshot.tracking.root)?;
        let report = describe_scan(snapshot.jobs(), &snapshot.tracking, scan.inventory.clone());
        queue.check_document()?;
        Ok(Self {
            path: queue.path.clone(),
            _storage: queue.into_review_storage()?,
            _areas: areas,
            root,
            origin,
            snapshot,
            scan,
            report,
            ids,
            destination,
            history: None,
        })
    }

    /// O histórico acompanha a decisão já preparada. Não escolhe as tarefas
    /// nem substitui a revisão. A desistência não cria qualquer ficheiro.
    pub fn with_history(
        mut self,
        previous: Option<&Path>,
        destination: &Path,
    ) -> Result<Self, ChangeError> {
        if self.history.is_some() {
            return Err(ChangeError::Changed);
        }
        let decision = match self.destination {
            State::Interrupted => "interrupt".to_owned(),
            State::Cancelled => {
                let mut line = "cancel".to_owned();
                for (job, _) in self.selected() {
                    write!(line, "\t{}/{}", job.job_id, job.attempt).expect("texto em memória");
                }
                line
            }
            _ => return Err(ChangeError::Changed),
        };
        self.history = Some(
            HistoryPlan::new(
                &self.snapshot,
                &self.path,
                self.origin.observed_ids(),
                decision,
                previous,
                destination,
            )
            .map_err(ChangeError::History)?,
        );
        Ok(self)
    }

    pub fn report(&self) -> &RecoveryReport {
        &self.report
    }

    pub fn destination(&self) -> State {
        self.destination
    }

    pub fn count(&self) -> usize {
        self.ids.len()
    }

    /// As tentativas em curso e interrompidas têm sempre associação no formato validado.
    pub fn selected(&self) -> impl Iterator<Item = (&super::AttemptInfo, &AreaReview)> {
        self.report.areas.iter().filter_map(|area| {
            let job = area.attempt.as_ref()?;
            self.includes(job.job_id).then_some((job, area))
        })
    }

    pub fn includes(&self, job_id: u64) -> bool {
        self.ids.contains(&job_id)
    }

    /// Reabrir sem efeitos implícitos. Se falhar uma observação ou divergir
    /// qualquer entrada, descartar a decisão, mesmo que os totais coincidam.
    pub fn record(self) -> Result<(), ChangeError> {
        self.record_with_sync(sync_parent)
    }

    fn record_with_sync(self, sync: fn(&Path) -> std::io::Result<()>) -> Result<(), ChangeError> {
        let mut queue = Queue::open_storage(&self.path, sync, OpenMode::Record)?;
        if queue.storage_origin()? != self.origin
            || queue.jobs != self.snapshot.jobs
            || queue.tracking() != Some(&self.snapshot.tracking)
        {
            return Err(ChangeError::Changed);
        }
        // Mesmas garantias do sidecar da abertura normal, sem inicialização.
        queue._lock.sync_existing(&self.path)?;
        let history = self
            .history
            .as_ref()
            .map(HistoryPlan::stage)
            .transpose()
            .map_err(ChangeError::History)?;
        // A preparação de um histórico longo pode demorar. Conferir as áreas
        // depois dessa leitura e imediatamente antes da decisão.
        if review_root(&self.root, self.snapshot.tracking.root)? != self.scan {
            return Err(ChangeError::Changed);
        }
        queue.check_document()?;
        let ids: Vec<_> = self.ids.iter().copied().collect();
        match self.destination {
            State::Interrupted => queue.interrupt_batch(&ids)?,
            State::Cancelled => queue.cancel_reviewed(&self.snapshot, &ids)?,
            _ => return Err(ChangeError::Changed),
        }
        queue
            .check_document()
            .map_err(ChangeError::PublishedUnconfirmed)?;
        let current = queue
            .storage_origin()
            .map_err(ChangeError::PublishedUnconfirmed)?;
        if current.site != self.origin.site
            || queue.tracking() != Some(&self.snapshot.tracking)
            || !matches_projection(
                self.snapshot.jobs(),
                queue.jobs(),
                &self.ids,
                self.destination,
            )
        {
            return Err(ChangeError::PublishedUnconfirmed(
                QueueError::DocumentChanged,
            ));
        }
        if let Some(history) = history {
            history
                .publish(&queue, &self.root)
                .map_err(ChangeError::PublishedWithoutHistory)?;
        }
        Ok(())
    }
}

pub(super) fn select(
    jobs: &[super::Job],
    change: QueueChange<'_>,
) -> Result<(BTreeSet<u64>, State), ChangeError> {
    let running = jobs.iter().filter(|job| job.state == State::Running);
    let mut ids = BTreeSet::new();
    let destination = match change {
        QueueChange::InterruptRunning => {
            ids.extend(running.map(|job| job.id));
            State::Interrupted
        }
        QueueChange::CancelInterrupted(selection) => {
            if selection.len() > MAX_JOBS {
                return Err(QueueError::Full.into());
            }
            if running.count() != 0 {
                return Err(ChangeError::RunningJobs);
            }
            for &(id, attempt) in selection {
                let index = jobs
                    .binary_search_by_key(&id, |job| job.id)
                    .map_err(|_| QueueError::UnknownJob)?;
                let job = &jobs[index];
                job.check_attempt(attempt)?;
                if job.state != State::Interrupted {
                    return Err(QueueError::InvalidTransition {
                        from: job.state,
                        to: State::Cancelled,
                    }
                    .into());
                }
                if !ids.insert(id) {
                    return Err(QueueError::DuplicateOutcome.into());
                }
            }
            State::Cancelled
        }
    };
    if ids.is_empty() {
        return Err(ChangeError::Empty);
    }
    Ok((ids, destination))
}

// Confrontar todos os campos, inclusive em tarefas não escolhidas. A projeção
// é independente da gravação dos estados e não depende de totais coincidentes.
fn matches_projection(
    before: &[super::Job],
    after: &[super::Job],
    selected: &BTreeSet<u64>,
    destination: State,
) -> bool {
    before.len() == after.len()
        && before.iter().zip(after).all(|(old, current)| {
            let expected = if selected.contains(&old.id) {
                destination
            } else {
                old.state
            };
            old.id == current.id
                && old.attempts == current.attempts
                && old.key == current.key
                && old.adapter_id == current.adapter_id
                && current.state == expected
        })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CancellationSummary {
    pub job_count: usize,
    pub interrupted_to_cancelled: usize,
    pub remaining_interrupted: usize,
    pub registered_areas: usize,
}

/// Recalcular a decisão a partir de duas fotografias sem abrir a fila.
/// Não autentica a captura nem atesta a presença de ficheiros no disco.
pub fn check_tracked_cancellation(
    bytes: &[u8],
    attempts: &[(u64, u32)],
) -> Result<Option<CancellationSummary>, ChangeError> {
    let (before, after) = TrackedSnapshot::parse_pair(bytes)?;
    let (ids, destination) = select(before.jobs(), QueueChange::CancelInterrupted(attempts))?;
    if before.tracking != after.tracking
        || !matches_projection(before.jobs(), after.jobs(), &ids, destination)
    {
        return Ok(None);
    }
    Ok(Some(CancellationSummary {
        job_count: after.jobs().len(),
        interrupted_to_cancelled: ids.len(),
        remaining_interrupted: after
            .jobs()
            .iter()
            .filter(|job| job.state == State::Interrupted)
            .count(),
        registered_areas: after.binding_count(),
    }))
}
