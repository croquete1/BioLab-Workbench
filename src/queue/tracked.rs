//! Fila com registo persistente por tentativa. Um só rename abrange tarefas e áreas.
//! Nenhum campo lido do disco é uma guarda, uma observação de processo ou um caminho.
mod identities;
pub(super) use identities::binding_review;
pub use identities::{review_tracked_bindings, BindingConflict, BindingReview, StorageGroups};

use super::{
    compare_reopening, parse_document, parse_number, sync_parent, Job, OpenMode, Queue, QueueError,
    ReopeningSummary, State, MAX_ATTEMPTS, MAX_JOBS, MAX_JOB_ID,
};
use crate::workspace::directory_id;
use crate::workspace::inventory::{valid_attempt_name, AreaStamp, FileId};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fmt::Write as _;
use std::path::Path;
use std::sync::{Arc, Mutex, Weak};

/// A guarda retira a sua tentativa antes de libertar o inventário físico.
/// Uma guarda antiga pode sobreviver à retoma ou à própria abertura.
pub(crate) struct AreaRegistration {
    registry: Weak<Mutex<HashMap<u64, u32>>>,
    id: u64,
    attempt: u32,
}

impl Drop for AreaRegistration {
    fn drop(&mut self) {
        if let Some(registry) = self.registry.upgrade() {
            let mut active = registry.lock().unwrap_or_else(|e| e.into_inner());
            if active.get(&self.id) == Some(&self.attempt) {
                active.remove(&self.id);
            }
        }
    }
}

const PREFIX: &str = "biolab-tracked-queue\t1\t";
const SEPARATOR: &str = "\n---\n";
const PAIR_SEPARATOR: &[u8] = b"\n===\n";
// O token de unique_suffix tem três inteiros hexadecimais e dois separadores.
const MAX_TOKEN_BYTES: u64 = 8 + 32 + 16 + 2;
const PLATFORM: &str = if cfg!(windows) { "windows" } else { "unix" };
/// TSV v1 (2 MiB), cabeçalho e até 10 000 registos de menos de 200 bytes cada.
pub const MAX_TRACKED_BYTES: usize = 4 * 1024 * 1024;
pub const MAX_TRACKED_PAIR_BYTES: usize = 2 * MAX_TRACKED_BYTES + PAIR_SEPARATOR.len() - 1;

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Binding {
    pub(crate) attempt: u32,
    pub(crate) name: String,
    pub(crate) stamp: AreaStamp,
}

impl Binding {
    fn valid_for(&self, root: FileId) -> bool {
        let AreaStamp {
            directory,
            marker,
            marker_bytes,
        } = self.stamp;
        directory.0 == root.0
            && marker.0 == root.0
            && directory != root
            && marker != root
            && directory != marker
            && (5..=MAX_TOKEN_BYTES).contains(&marker_bytes)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(super) struct Tracking {
    pub(super) root: FileId,
    pub(super) areas: BTreeMap<u64, Binding>,
}

impl Tracking {
    pub(super) fn encode(&self, jobs: &str) -> Result<String, QueueError> {
        let mut text = format!(
            "{PREFIX}{PLATFORM}\t{}\t{}\t{}\n",
            self.root.0,
            self.root.1,
            self.areas.len()
        );
        text.push_str(jobs);
        text.push_str("---\n");
        for (id, binding) in &self.areas {
            let AreaStamp {
                directory,
                marker,
                marker_bytes,
            } = binding.stamp;
            writeln!(
                text,
                "{id}\t{}\t{}\t{}\t{}\t{}\t{}\t{marker_bytes}",
                binding.attempt, binding.name, directory.0, directory.1, marker.0, marker.1
            )
            .expect("formatar numa String não falha");
        }
        if text.len() > MAX_TRACKED_BYTES {
            return Err(QueueError::FileTooLarge);
        }
        Ok(text)
    }
}

/// Descrição passiva. Não tem métodos para abrir ou alterar uma fila.
#[derive(Debug, Clone)]
pub struct TrackedSnapshot {
    pub(super) jobs: Vec<Job>,
    pub(super) tracking: Tracking,
    reopening: Option<ReopeningSummary>,
}

impl TrackedSnapshot {
    pub(super) fn from_open_queue(queue: &Queue) -> Result<Self, QueueError> {
        Ok(Self {
            jobs: queue.jobs.clone(),
            tracking: queue.tracking().ok_or(QueueError::BindingMismatch)?.clone(),
            reopening: None,
        })
    }

    pub fn jobs(&self) -> &[Job] {
        &self.jobs
    }

    pub fn binding_count(&self) -> usize {
        self.tracking.areas.len()
    }

    /// Existe apenas quando esta fotografia é a segunda de um par coerente.
    pub fn reopening(&self) -> Option<ReopeningSummary> {
        self.reopening
    }

    pub fn parse(bytes: &[u8]) -> Result<Self, QueueError> {
        let snapshot = Self::read_claims(bytes)?;
        snapshot.tracking.require_distinct()?;
        Ok(snapshot)
    }

    fn read_claims(bytes: &[u8]) -> Result<Self, QueueError> {
        if bytes.len() > MAX_TRACKED_BYTES {
            return Err(QueueError::FileTooLarge);
        }
        let bad = || QueueError::Corrupt { line: 1 };
        let text = std::str::from_utf8(bytes).map_err(|_| bad())?;
        let (header, body) = text
            .strip_prefix(PREFIX)
            .and_then(|s| s.split_once('\n'))
            .ok_or_else(bad)?;
        let mut fields = header.split('\t');
        if fields.next() != Some(PLATFORM) {
            return Err(bad());
        }
        let mut number = |max| {
            fields
                .next()
                .and_then(|s| parse_number(s, max))
                .ok_or_else(bad)
        };
        let root = (number(u64::MAX)?, number(u64::MAX)?);
        let count = number(MAX_JOBS as u64)? as usize;
        if fields.next().is_some() || !body.ends_with('\n') {
            return Err(bad());
        }
        let split = body.find(SEPARATOR).ok_or_else(bad)?;
        let jobs = parse_document(&body.as_bytes()[..=split])?;
        let records = &body[split + SEPARATOR.len()..];
        let mut areas = BTreeMap::new();
        let mut names = HashSet::new();
        for (index, row) in records.split_terminator('\n').enumerate() {
            let corrupt = || QueueError::Corrupt {
                line: jobs.len() + 4 + index,
            };
            if index >= count {
                return Err(corrupt());
            }
            let (id, binding) = parse_binding(row).ok_or_else(corrupt)?;
            if areas.last_key_value().is_some_and(|(&last, _)| id <= last)
                || !names.insert(binding.name.clone())
                || !binding.valid_for(root)
            {
                return Err(corrupt());
            }
            areas.insert(id, binding);
        }
        if areas.len() != count {
            return Err(bad());
        }
        let mut matched = 0;
        for (index, job) in jobs.iter().enumerate() {
            match areas.get(&job.id) {
                Some(binding) if job.state != State::Queued && job.attempts == binding.attempt => {
                    matched += 1
                }
                None if !matches!(job.state, State::Running | State::Interrupted) => {}
                _ => return Err(QueueError::Corrupt { line: index + 3 }),
            }
        }
        if matched != count {
            return Err(bad());
        }
        Ok(Self {
            jobs,
            tracking: Tracking { root, areas },
            reopening: None,
        })
    }
}

fn parse_binding(row: &str) -> Option<(u64, Binding)> {
    let mut fields = row.split('\t');
    let id = parse_number(fields.next()?, MAX_JOB_ID)?;
    let attempt = parse_number(fields.next()?, u64::from(MAX_ATTEMPTS))? as u32;
    let name = fields.next()?;
    if id == 0 || attempt == 0 || !valid_attempt_name(name) {
        return None;
    }
    let mut identity = || {
        Some((
            parse_number(fields.next()?, u64::MAX)?,
            parse_number(fields.next()?, u64::MAX)?,
        ))
    };
    let directory = identity()?;
    let marker = identity()?;
    let marker_bytes = parse_number(fields.next()?, MAX_TOKEN_BYTES)?;
    if fields.next().is_some() {
        return None;
    }
    Some((
        id,
        Binding {
            attempt,
            name: name.to_owned(),
            stamp: AreaStamp {
                directory,
                marker,
                marker_bytes,
            },
        },
    ))
}

/// A reabertura só pode transformar running em interrupted. A raiz e cada
/// associação têm de permanecer idênticas, mesmo que os totais coincidam.
pub fn check_tracked_reopening(bytes: &[u8]) -> Result<Option<ReopeningSummary>, QueueError> {
    Ok(TrackedSnapshot::parse_reopening(bytes)?.and_then(|after| after.reopening))
}

impl TrackedSnapshot {
    pub(super) fn parse_pair(bytes: &[u8]) -> Result<(Self, Self), QueueError> {
        if bytes.len() > MAX_TRACKED_PAIR_BYTES {
            return Err(QueueError::FileTooLarge);
        }
        let boundary = bytes
            .windows(PAIR_SEPARATOR.len())
            .position(|w| w == PAIR_SEPARATOR)
            .ok_or(QueueError::Corrupt { line: 0 })?;
        let before = Self::parse(&bytes[..=boundary])?;
        let after = Self::parse(&bytes[boundary + PAIR_SEPARATOR.len()..])?;
        Ok((before, after))
    }

    /// Valida o par completo e conserva a segunda fotografia para a inspeção.
    /// Uma divergência entre dois documentos válidos devolve None.
    pub fn parse_reopening(bytes: &[u8]) -> Result<Option<Self>, QueueError> {
        let (before, mut after) = Self::parse_pair(bytes)?;
        if before.tracking != after.tracking {
            return Ok(None);
        }
        let Some(summary) = compare_reopening(before.jobs, &after.jobs) else {
            return Ok(None);
        };
        after.reopening = Some(summary);
        Ok(Some(after))
    }
}

impl Queue {
    /// Cancelamento administrativo seletivo após a perda das guardas. Requer
    /// a fotografia revista da fila já reaberta. Nunca solta áreas ou processos.
    pub fn cancel_reviewed(
        &mut self,
        snapshot: &TrackedSnapshot,
        ids: &[u64],
    ) -> Result<(), QueueError> {
        self.ensure_writable()?;
        if ids.len() > MAX_JOBS {
            return Err(QueueError::Full);
        }
        if self.jobs != snapshot.jobs || self.tracking() != Some(&snapshot.tracking) {
            return Err(QueueError::BindingMismatch);
        }
        let mut selected = HashSet::with_capacity(ids.len());
        for &id in ids {
            let job = self.get(id).ok_or(QueueError::UnknownJob)?;
            if job.state != State::Interrupted {
                return Err(QueueError::InvalidTransition {
                    from: job.state,
                    to: State::Cancelled,
                });
            }
            if !selected.insert(id) {
                return Err(QueueError::DuplicateOutcome);
            }
        }
        self.commit_marks(&selected, State::Cancelled)
    }

    /// Cria uma fila distinta, ligada a uma raiz local já existente e estável.
    /// O destino e o respetivo bloqueio têm de ser novos e exteriores à raiz.
    pub fn create_tracked(path: &Path, root: &Path) -> Result<Self, QueueError> {
        let id = directory_id(root).map_err(|_| QueueError::BindingMismatch)?;
        Self::open_storage(path, sync_parent, OpenMode::Create(id))
    }

    /// Requer a fila e o bloqueio existentes. Não precisa de acesso à área para registar
    /// a interrupção e não interpreta a ausência da área como libertação.
    pub fn open_tracked(path: &Path) -> Result<Self, QueueError> {
        Self::open_storage(path, sync_parent, OpenMode::Existing)
    }

    pub fn is_tracked(&self) -> bool {
        self.storage.tracked().is_some()
    }

    pub(crate) fn require_legacy(&self) -> Result<(), QueueError> {
        self.ensure_writable()?;
        if self.is_tracked() {
            return Err(QueueError::CustodyRequired);
        }
        Ok(())
    }

    pub(crate) fn check_root(&self, root: &Path) -> Result<(), QueueError> {
        self.ensure_writable()?;
        if let Some(tracking) = self.tracking() {
            if directory_id(root).ok() != Some(tracking.root) {
                return Err(QueueError::BindingMismatch);
            }
        }
        Ok(())
    }

    pub(crate) fn check_binding(
        &self,
        id: u64,
        root: FileId,
        binding: Option<&Binding>,
    ) -> Result<(), QueueError> {
        self.ensure_writable()?;
        match (self.tracking(), binding) {
            (None, None) => Ok(()),
            (Some(tracking), Some(area))
                if tracking.root == root && tracking.areas.get(&id) == Some(area) =>
            {
                Ok(())
            }
            _ => Err(QueueError::BindingMismatch),
        }
    }

    pub(crate) fn note_live_area(&self, job: &Job) -> AreaRegistration {
        self.live_areas
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .insert(job.id, job.attempts);
        AreaRegistration {
            registry: Arc::downgrade(&self.live_areas),
            id: job.id,
            attempt: job.attempts,
        }
    }

    fn require_live_areas(&self, active: &HashMap<u64, u32>) -> Result<(), QueueError> {
        if self.tracking().is_some_and(|tracking| {
            tracking
                .areas
                .iter()
                .any(|(id, binding)| active.get(id) != Some(&binding.attempt))
        }) {
            return Err(QueueError::CustodyRequired);
        }
        Ok(())
    }

    pub(crate) fn check_prefix<'a>(
        &self,
        expected: impl ExactSizeIterator<Item = &'a Job>,
    ) -> Result<bool, QueueError> {
        self.ensure_writable()?;
        if expected.len() > MAX_JOBS {
            return Err(QueueError::Full);
        }
        // Uma associação herdada ou sem guarda suspende novos arranques
        // nesta raiz. Um cancelamento não é uma libertação. A presença do
        // sinal também não dá permissão para limpar nem prova a saída.
        if expected.len() != 0 && self.is_tracked() {
            let active = self
                .live_areas
                .lock()
                .map_err(|_| QueueError::CustodyRequired)?;
            self.require_live_areas(&active)?;
        }
        let mut queued = self.queued.iter();
        for job in expected {
            if queued.next().and_then(|&id| self.get(id)) != Some(job) {
                return Ok(false);
            }
            job.validate_transition(State::Running)?;
        }
        Ok(true)
    }

    pub(crate) fn start_bound<'a>(
        &mut self,
        prepared: impl Iterator<Item = (u64, FileId, Option<&'a Binding>)>,
    ) -> Result<(), QueueError> {
        let mut tracking = self.tracking().cloned();
        let mut last_id = None;
        for (id, root, binding) in prepared {
            match (&mut tracking, binding) {
                (Some(data), Some(binding)) if data.root == root && binding.valid_for(root) => {
                    if data.areas.insert(id, binding.clone()).is_some() {
                        return Err(QueueError::BindingMismatch);
                    }
                }
                (None, None) => {}
                _ => return Err(QueueError::BindingMismatch),
            }
            last_id = Some(id);
        }
        if let Some(tracking) = &tracking {
            tracking.require_distinct()?;
            // Os novos objetos existem antes da substituição da fila. Têm
            // de ser distintos também do documento que ainda está aberto.
            tracking.require_separate_storage(&self.storage_origin()?.observed_ids())?;
            let mut names = HashSet::new();
            if tracking
                .areas
                .values()
                .any(|area| !names.insert(&area.name))
            {
                return Err(QueueError::BindingMismatch);
            }
        }
        if let Some(id) = last_id {
            // A preparação pode demorar. Serializar a conferência final e
            // a publicação com a perda de qualquer guarda anterior.
            if tracking.is_some() {
                let registry = Arc::clone(&self.live_areas);
                let active = registry.lock().map_err(|_| QueueError::CustodyRequired)?;
                self.require_live_areas(&active)?;
                return self.commit_prefix(id, tracking);
            }
            self.commit_prefix(id, tracking)?;
        }
        Ok(())
    }

    pub(super) fn without_bindings<'a>(
        &self,
        ids: impl IntoIterator<Item = &'a u64>,
    ) -> Result<Option<Tracking>, QueueError> {
        let mut tracking = self.tracking().cloned();
        if let Some(tracking) = &mut tracking {
            for id in ids {
                tracking
                    .areas
                    .remove(id)
                    .ok_or(QueueError::BindingMismatch)?;
            }
        }
        Ok(tracking)
    }

    /// O estado das tarefas terminais é imutável. A mesma substituição retira
    /// as duas classes de associação e só recoloca as tarefas interrompidas.
    pub(crate) fn commit_reconciliation(
        &mut self,
        retries: &HashSet<u64>,
        terminal: &HashSet<u64>,
    ) -> Result<(), QueueError> {
        if terminal.is_empty() {
            return self.commit_marks(retries, State::Queued);
        }
        if !self.is_tracked()
            || !retries.is_disjoint(terminal)
            || !terminal
                .iter()
                .all(|&id| self.get(id).is_some_and(|job| job.state.is_terminal()))
        {
            return Err(QueueError::BindingMismatch);
        }
        let tracking = self.without_bindings(retries.iter().chain(terminal))?;
        self.commit_projection(retries, State::Queued, tracking)
    }
}
