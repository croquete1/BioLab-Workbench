//! Verificação local de escritas curtas, sem executor nem saída permanente.
//!
//! A fila, o bloqueio, o registo de publicação e a pasta privada têm de estar protegidos
//! de escritores concorrentes. A capacidade cobre apenas os objetos desta
//! fila. Nenhuma operação adota ficheiros preexistentes ou apaga por nome.
pub use super::storage::snapshot::{
    check_local_reopening, check_publication, describe_document, inspect_local, inspect_waiting,
    review_local_publication, review_publication, review_reopening, AttemptChange,
    LocalObservation, Publication, PublicationChange, PublicationReview, ScratchInspection,
    ScratchReopeningReview, ScratchSummary, WaitingInspection, MAX_DOCUMENT_BYTES,
    MAX_PUBLICATION_BYTES,
};
pub use super::PendingAttempt;

pub mod allocation;
pub mod echo;
mod lease;
mod recovery;
pub use recovery::{
    check_recovery_decision, check_recovery_decision_from_file, DecisionCounts, DecisionStep,
    RecoveryAction, RecoveryCapture, RecoveryChange, RecoveryComparison, RecoveryFailure,
    RecoveryItem, RecoveryMatch, RecoveryPlan, RecoveryReceipt, RecoveryStage, WatchedCapture,
};
mod budget;
mod slot;
#[cfg(test)]
mod tests;
pub(super) use self::lease::Lease;
use self::slot::Slot;
use super::{
    sync_parent, InterruptedAttempt, Job, OpenMode, ProcessCleanup, Queue, QueueError,
    RecoveryError, State, MAX_JOBS,
};
use crate::recovery::AttemptId;
use crate::workspace::{directory_id, inventory::FileId, WorkspaceError};
use std::collections::{BTreeMap, HashSet};
use std::fmt;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Arc;

/// O mesmo orçamento dos pares de mensagens e do eco sintético.
pub const SLOT_BYTES: usize = crate::exchange::MAX_PAYLOAD_BYTES;
pub const MAX_SLOTS: usize = crate::exchange_log::MAX_PAIRS;
pub const MAX_RESERVED_BYTES: usize = SLOT_BYTES * MAX_SLOTS;
pub(super) const ADAPTER: &str = "scratch-roundtrip";
pub(super) const ECHO_ADAPTER: &str = "fixture-adapter";

#[derive(PartialEq, Eq)]
pub(super) enum Kind {
    RoundTrip,
    Echo(String),
    SharedEcho(String, Arc<echo::SharedDirectories>),
}

impl Kind {
    // Impedir a reutilização dos identificadores entre a observação e a
    // recuperação. As referências a atributos não ocupam reservas nem locks.
    pub(super) fn retain_directories(
        &self,
        root: &Path,
        slots: FileId,
    ) -> Result<Vec<crate::workspace::ObjectReference>, WorkspaceError> {
        match self {
            Self::SharedEcho(_, directories) => Ok(Vec::from(directories.retain()?)),
            _ => Ok(vec![crate::workspace::ObjectReference::directory(
                root, slots,
            )?]),
        }
    }

    pub(super) fn verify_layout(&self, root: FileId) -> Result<(), ScratchError> {
        if let Self::SharedEcho(_, directories) = self {
            if directories.slots != root {
                return Err(WorkspaceError::IdentityChanged.into());
            }
            directories.verify()?;
        }
        Ok(())
    }

    pub(super) fn adapter(&self) -> &'static str {
        match self {
            Self::RoundTrip => ADAPTER,
            Self::Echo(_) | Self::SharedEcho(_, _) => ECHO_ADAPTER,
        }
    }
}

#[derive(Debug)]
pub enum ScratchError {
    Queue(QueueError),
    Storage(WorkspaceError),
    Observation(RecoveryError),
    Selection,
    UnexpectedEntry,
    AllocationUnconfirmed,
}

impl fmt::Display for ScratchError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(match self {
            Self::Queue(_) => "não foi possível confirmar a fila",
            Self::Storage(_) => "a reserva ou a escrita não foi confirmada",
            Self::Observation(_) => "a observação não confirma a libertação",
            Self::AllocationUnconfirmed => "atribuição física por confirmar",
            Self::Selection => "seleção de tentativas inválida",
            Self::UnexpectedEntry => "o conteúdo da pasta privada divergiu",
        })
    }
}

impl std::error::Error for ScratchError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Queue(error) => Some(error),
            Self::Storage(error) => Some(error),
            Self::Observation(error) => Some(error),
            _ => None,
        }
    }
}

impl From<QueueError> for ScratchError {
    fn from(error: QueueError) -> Self {
        Self::Queue(error)
    }
}
impl From<WorkspaceError> for ScratchError {
    fn from(error: WorkspaceError) -> Self {
        Self::Storage(error)
    }
}
impl From<RecoveryError> for ScratchError {
    fn from(error: RecoveryError) -> Self {
        Self::Observation(error)
    }
}

/// Um ID não constitui uma autorização de entrega. Conservar também a abertura.
#[must_use]
pub struct ScratchAttempt {
    opening: Arc<()>,
    id: AttemptId,
}

impl ScratchAttempt {
    pub fn id(&self) -> AttemptId {
        self.id
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Finish {
    /// Só assinala a comparação com os bytes fornecidos nesta tentativa.
    Verify,
    Failed,
    Cancelled,
    Interrupted,
}

impl Finish {
    fn state(self) -> State {
        match self {
            Self::Verify => State::Succeeded,
            Self::Failed => State::Failed,
            Self::Cancelled => State::Cancelled,
            Self::Interrupted => State::Interrupted,
        }
    }
}

/// A decisão só vale sobre a versão que foi conferida. A capacidade de
/// cancelar não permite voltar a enfileirar uma tentativa esgotada.
#[must_use]
pub struct LossReview {
    revision: Arc<()>,
    item: InterruptedAttempt,
}

impl LossReview {
    pub fn id(&self) -> AttemptId {
        AttemptId {
            job_id: self.item.id,
            attempt: self.item.attempt,
        }
    }
}

/// A libertação de todos os objetos precede o desbloqueio da fila, inclusive
/// no retorno por erro. A saída forçada não depende da execução de Drop.
pub struct ScratchQueue {
    slots: BTreeMap<u64, Slot>,
    _delivery: Option<budget::Charge>,
    #[cfg(windows)]
    meter: Option<allocation::WindowsMeter>,
    root_id: FileId,
    _lease: Lease,
    revision: Arc<()>,
    root: PathBuf,
    adapter: &'static str,
    queue: Queue,
}

fn check_directory<'a>(
    root: &Path,
    leased: bool,
    slots: impl Iterator<Item = &'a Slot>,
) -> Result<(), ScratchError> {
    let mut names = HashSet::new();
    let mut objects = HashSet::new();
    for (index, slot) in slots.enumerate() {
        if index >= MAX_SLOTS {
            return Err(WorkspaceError::QuotaExceeded.into());
        }
        // Uma reserva perdida compromete a capacidade comum, mesmo se
        // a próxima entrega pertence a outra tentativa.
        if !objects.insert(slot.identity()?) {
            return Err(ScratchError::AllocationUnconfirmed);
        }
        if let Some(name) = slot.visible_name() {
            if !names.insert(name) {
                return Err(ScratchError::UnexpectedEntry);
            }
        }
    }
    #[cfg(windows)]
    if leased {
        names.insert(Lease::NAME);
    }
    #[cfg(not(windows))]
    let _ = leased;
    for entry in fs::read_dir(root).map_err(WorkspaceError::Io)? {
        let name = entry.map_err(WorkspaceError::Io)?.file_name();
        if !name.to_str().is_some_and(|s| names.remove(s)) {
            return Err(ScratchError::UnexpectedEntry);
        }
    }
    if !names.is_empty() {
        return Err(ScratchError::UnexpectedEntry);
    }
    Ok(())
}

#[derive(Clone, Copy)]
enum Opening<'a> {
    Create,
    Existing,
    Reviewed(&'a ScratchReopeningReview),
}

pub(super) struct ScratchDirectory<'a> {
    path: &'a Path,
    pub(super) id: FileId,
    shared: Option<&'a echo::Shared>,
    pub(super) review: Option<&'a ScratchReopeningReview>,
}

impl<'a> ScratchDirectory<'a> {
    pub(super) fn new(path: &'a Path) -> Result<Self, ScratchError> {
        if !crate::queue::publication_budget::root::directory(path) {
            return Err(WorkspaceError::InvalidRoot.into());
        }
        Ok(Self {
            path,
            id: directory_id(path)?,
            shared: None,
            review: None,
        })
    }

    fn verify(&self, leased: bool) -> Result<(), ScratchError> {
        if !crate::queue::publication_budget::root::directory(self.path) {
            return Err(WorkspaceError::InvalidRoot.into());
        }
        if directory_id(self.path)? != self.id {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        if let Some(shared) = self.shared {
            shared.verify()?;
        }
        if let Some(review) = self.review {
            review.check_layout()?;
        }
        check_directory(self.path, leased, std::iter::empty())
    }

    pub(super) fn claim(&self) -> Result<Lease, ScratchError> {
        self.verify(false)?;
        let lease = Lease::acquire(self.path)?;
        self.verify(true)?;
        Ok(lease)
    }

    pub(super) fn verify_leased_directory(&self) -> Result<(), ScratchError> {
        self.verify(true)
    }
}

impl ScratchQueue {
    /// A raiz já tem de existir, ser privada, estável e estar vazia. A fila
    /// e o seu bloqueio são novos e ficam fora da raiz.
    pub fn create(path: &Path, root: &Path) -> Result<Self, ScratchError> {
        Self::acquire(path, root, Opening::Create, Kind::RoundTrip, None)
    }

    /// Interrompe uma escrita que ficou em curso. Nunca tenta reconstruir
    /// uma referência, retomar um prefixo ou eliminar entradas encontradas.
    pub fn open(path: &Path, root: &Path) -> Result<Self, ScratchError> {
        Self::acquire(path, root, Opening::Existing, Kind::RoundTrip, None)
    }

    /// Consome a revisão local. Uma alteração da publicação, incluindo do
    /// registo isolado, exige nova observação antes de gravar interrupções.
    pub fn open_reviewed(review: ScratchReopeningReview) -> Result<Self, ScratchError> {
        Self::open_plan(&review)
    }

    fn open_plan(review: &ScratchReopeningReview) -> Result<Self, ScratchError> {
        let (path, root) = review.paths();
        Self::acquire(path, root, Opening::Reviewed(review), Kind::RoundTrip, None)
    }

    fn acquire(
        path: &Path,
        root: &Path,
        opening: Opening<'_>,
        kind: Kind,
        shared: Option<&echo::Shared>,
    ) -> Result<Self, ScratchError> {
        let root = std::path::absolute(root).map_err(WorkspaceError::Io)?;
        let mut directory = ScratchDirectory::new(&root)?;
        directory.shared = shared;
        let delivery = shared.map(|_| budget::Charge::acquire(1)).transpose()?;
        let adapter = kind.adapter();
        let (queue, lease) = if matches!(opening, Opening::Create) {
            let lease = directory.claim()?;
            let mode = OpenMode::CreateScratch(directory.id, kind);
            (Queue::open_storage(path, sync_parent, mode)?, lease)
        } else {
            if let Opening::Reviewed(review) = opening {
                directory.review = Some(review);
            }
            Queue::reopen_scratch(path, &directory, kind, || directory.claim())?
        };
        let mut store = Self {
            #[cfg(windows)]
            meter: None,
            root_id: directory.id,
            _lease: lease,
            adapter,
            revision: Arc::new(()),
            slots: BTreeMap::new(),
            _delivery: delivery,
            root,
            queue,
        };
        store.check()?;
        Ok(store)
    }

    fn check(&mut self) -> Result<(), ScratchError> {
        self.check_with(&BTreeMap::new())
    }

    // Uma entrada extra na raiz exterior trava a operação. Só pode
    // voltar a ser tentada se as três pastas continuarem intactas.
    fn note_layout_error(&mut self, error: &ScratchError) {
        self.queue.reopen_required |= !matches!(error, ScratchError::UnexpectedEntry);
    }

    fn check_with(&mut self, pending: &BTreeMap<u64, Slot>) -> Result<(), ScratchError> {
        self.queue
            .check_scratch_document()
            .inspect_err(|error| self.note_layout_error(error))?;
        let outcome = self
            .queue
            .check_root(&self.root)
            .map_err(ScratchError::from)
            .and_then(|()| {
                check_directory(
                    &self.root,
                    true,
                    self.slots.values().chain(pending.values()),
                )
            });
        if outcome.is_err() {
            self.queue.reopen_required = true;
        }
        outcome
    }

    fn check_capacity(&mut self, pending: &BTreeMap<u64, Slot>) -> Result<(), ScratchError> {
        self.check_with(pending)?;
        // Em Linux check_with mede os blocos diretamente em cada descritor.
        #[cfg(windows)]
        if self.adapter == ECHO_ADAPTER {
            // Um pânico no medidor também invalida a abertura.
            self.queue.reopen_required = true;
            self.measure_windows(pending)?;
            self.queue.reopen_required = false;
            self.check_with(pending)?;
        }
        Ok(())
    }

    #[cfg(windows)]
    fn measure_windows(&self, pending: &BTreeMap<u64, Slot>) -> Result<(), ScratchError> {
        let observe = self.meter.ok_or(ScratchError::AllocationUnconfirmed)?;
        let expected = self
            .slots
            .values()
            .chain(pending.values())
            .map(Slot::identity)
            .collect::<Result<Vec<_>, _>>()?;
        let report = observe(&self.root).map_err(|_| ScratchError::AllocationUnconfirmed)?;
        allocation::compare(&report, expected.into_iter())
    }

    pub fn jobs(&self) -> &[Job] {
        self.queue.jobs()
    }

    pub fn reserved_bytes(&self) -> usize {
        self.slots.len() * SLOT_BYTES
    }

    /// A chave identifica o ensaio de armazenamento. O documento não armazena
    /// o conteúdo, nomes de temporários ou instruções de execução.
    pub fn submit(&mut self, keys: &[&str]) -> Result<Vec<u64>, ScratchError> {
        if keys.len() > MAX_JOBS {
            return Err(QueueError::Full.into());
        }
        self.check()?;
        let entries = keys
            .iter()
            .map(|&key| (key, self.adapter))
            .collect::<Vec<_>>();
        let before = self.jobs().len();
        let ids = self.queue.submit_batch(&entries)?;
        if self.jobs().len() != before {
            self.revision = Arc::new(());
        }
        Ok(ids)
    }

    /// Reservar o prefixo FIFO inteiro antes de alterar a fila. A referência
    /// é privada desta tentativa e nunca vem de uma leitura posterior.
    pub fn start(&mut self, entries: &[(u64, &[u8])]) -> Result<Vec<ScratchAttempt>, ScratchError> {
        if entries.is_empty()
            || entries.len() > MAX_SLOTS - self.slots.len()
            || entries.iter().any(|(_, data)| data.len() > SLOT_BYTES)
        {
            return Err(WorkspaceError::QuotaExceeded.into());
        }
        self.check()?;
        #[cfg(windows)]
        if self.adapter == ECHO_ADAPTER && self.meter.is_none() {
            return Err(ScratchError::AllocationUnconfirmed);
        }
        let mut queued = self.queue.queued.iter();
        let mut attempts = Vec::with_capacity(entries.len());
        for &(id, _) in entries {
            if queued.next() != Some(&id) {
                return Err(ScratchError::Selection);
            }
            let job = self.queue.get(id).ok_or(QueueError::UnknownJob)?;
            job.validate_transition(State::Running)?;
            attempts.push(ScratchAttempt {
                opening: Arc::clone(self.queue.opening()),
                id: AttemptId {
                    job_id: id,
                    attempt: job.attempts + 1,
                },
            });
        }
        let mut batch = budget::Charge::acquire(entries.len())?;
        let mut reserved = BTreeMap::new();
        for &(id, data) in entries {
            if let Err(error) = self.queue.check_root(&self.root) {
                self.queue.reopen_required = true;
                return Err(error.into());
            }
            // Uma divergência durante a criação não pode desaparecer com
            // o descarte do lote nem com a reposição da pasta original.
            let slot = Slot::reserve(&self.root, self.root_id, data, batch.take_one()?)
                .inspect_err(|error| {
                    if matches!(
                        error,
                        WorkspaceError::IdentityChanged | WorkspaceError::ForbiddenEntry
                    ) {
                        self.queue.reopen_required = true;
                    }
                })?;
            reserved.insert(id, slot);
        }
        self.check_capacity(&reserved)?;
        let last = entries.last().ok_or(ScratchError::Selection)?.0;
        self.queue.commit_prefix(last, None)?;
        self.revision = Arc::new(());
        self.slots.append(&mut reserved);
        Ok(attempts)
    }

    fn current(&mut self, attempt: &ScratchAttempt) -> Result<&mut Slot, ScratchError> {
        self.check()?;
        if !Arc::ptr_eq(&attempt.opening, self.queue.opening()) {
            return Err(RecoveryError::DifferentOpening.into());
        }
        let id = attempt.id;
        self.queue.check_report(
            id.job_id,
            id.attempt,
            Some(self.adapter),
            State::Interrupted,
        )?;
        self.slots
            .get_mut(&id.job_id)
            .ok_or(ScratchError::Selection)
    }

    pub fn append(&mut self, attempt: &ScratchAttempt, block: &[u8]) -> Result<(), ScratchError> {
        self.current(attempt)?.append(block)?;
        Ok(())
    }

    /// A observação cabe ao supervisor de confiança. Uma falha de confirmação
    /// posterior ao fecho do objeto exige nova abertura, nunca segunda entrega.
    pub fn finish(
        &mut self,
        attempt: &ScratchAttempt,
        end: Finish,
        tree: ProcessCleanup,
    ) -> Result<Option<usize>, ScratchError> {
        tree.require_empty()?;
        let slot = self.current(attempt)?;
        let count = if end == Finish::Verify {
            Some(slot.verify()?)
        } else {
            None
        };
        let id = attempt.id.job_id;
        // Uma saída sem bytes também liberta uma reserva e pode dar
        // lugar à entrega seguinte. Exigir a mesma prova física no eco.
        if end == Finish::Verify || self.adapter == ECHO_ADAPTER {
            self.check_capacity(&BTreeMap::new())?;
        }
        self.slots.remove(&id);
        self.revision = Arc::new(());
        let result = self.check().and_then(|()| {
            self.queue
                .transition(id, end.state())
                .map_err(ScratchError::from)
        });
        if result.is_err() {
            self.queue.reopen_required = true;
        }
        result.map(|()| count)
    }

    /// Conferir uma interrupção mesmo no limite de tentativas. Uma nova
    /// publicação, inclusive de outra tarefa, invalida a observação.
    pub fn review(&mut self, id: AttemptId) -> Result<LossReview, ScratchError> {
        self.check()?;
        self.review_interrupted(id)
    }

    fn review_interrupted(&self, id: AttemptId) -> Result<LossReview, ScratchError> {
        let job = self
            .queue
            .current_attempt(id.job_id, id.attempt, Some(self.adapter))?;
        if job.state != State::Interrupted {
            return Err(ScratchError::Selection);
        }
        Ok(LossReview {
            revision: Arc::clone(&self.revision),
            item: InterruptedAttempt {
                opening: Arc::clone(self.queue.opening()),
                id: id.job_id,
                attempt: id.attempt,
            },
        })
    }

    fn check_reviews<'a>(
        &mut self,
        reviews: impl ExactSizeIterator<Item = &'a LossReview>,
    ) -> Result<(), ScratchError> {
        self.check()?;
        if reviews.len() == 0 || reviews.len() > MAX_SLOTS {
            return Err(ScratchError::Selection);
        }
        for review in reviews {
            if !Arc::ptr_eq(&review.revision, &self.revision)
                || !Arc::ptr_eq(&review.item.opening, self.queue.opening())
            {
                return Err(ScratchError::Selection);
            }
        }
        Ok(())
    }

    /// Sem testemunha só é admissível desistir. Não se certifica a saída
    /// de processos, nem se remove uma área ou se concede nova tentativa.
    pub fn abandon(&mut self, reviews: &[&LossReview]) -> Result<(), ScratchError> {
        self.check_reviews(reviews.iter().copied())?;
        self.cancel_selected(reviews.iter().map(|r| r.id()), State::Interrupted)
    }

    /// Desistência síncrona por versão. Aceita a espera inicial ou a retoma
    /// pendente sem aceitar uma entrega relativa à tentativa anterior.
    pub fn cancel_waiting(&mut self, selection: &[AttemptId]) -> Result<(), ScratchError> {
        self.check()?;
        self.cancel_selected(selection.iter().copied(), State::Queued)
    }

    fn cancel_selected(
        &mut self,
        items: impl ExactSizeIterator<Item = AttemptId>,
        from: State,
    ) -> Result<(), ScratchError> {
        if items.len() == 0 || items.len() > MAX_SLOTS {
            return Err(ScratchError::Selection);
        }
        let mut ids = HashSet::with_capacity(items.len());
        for item in items {
            let job = self
                .queue
                .current_attempt(item.job_id, item.attempt, Some(self.adapter))?;
            if job.state != from || !ids.insert(job.id) {
                return Err(ScratchError::Selection);
            }
            job.validate_transition(State::Cancelled)?;
        }
        self.queue.commit_projection(&ids, State::Cancelled, None)?;
        self.revision = Arc::new(());
        Ok(())
    }

    /// Repor em espera exige uma observação exterior para cada tentativa.
    /// A pasta tem de continuar íntegra, mesmo depois de uma falha parcial.
    pub fn retry(
        &mut self,
        observations: &[(&LossReview, ProcessCleanup)],
    ) -> Result<(), ScratchError> {
        self.check_reviews(observations.iter().map(|(r, _)| *r))?;
        let ids = self.queue.validate_requeue(
            observations
                .iter()
                .map(|(review, tree)| (&review.item, *tree)),
        )?;
        self.queue.commit_projection(&ids, State::Queued, None)?;
        self.revision = Arc::new(());
        Ok(())
    }
}
