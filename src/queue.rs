//! Fila persistente de tarefas (F02.2).
//!
//! Estados explícitos, transições fechadas, submissão idempotente por chave e gravação
//! atómica (ficheiro temporário + `rename`). Ao reabrir, tarefas que estavam `running`
//! passam a `interrupted`; nunca são retomadas nem dadas como concluídas sem decisão
//! explícita. Não executa nada: não há executor, processos nem adaptadores aqui.

mod change;
mod diff;
pub mod fixture;
pub mod history;
pub(crate) mod publication_budget;
pub use publication_budget::ledger::{init_quota_ledger, use_quota_ledger};
mod review;
pub mod scratch;
mod storage;
mod tracked;
pub use change::{
    check_tracked_cancellation, CancellationSummary, ChangeError, ChangeReview, QueueChange,
};
pub use diff::{describe_tracked_reopening, ChangedField, JobDifference, ReopeningDifferences};
pub use review::{AreaReview, AreaStatus, AttemptInfo, RecoveryReport};
pub(crate) use storage::StorageSite;
pub use storage::{inspect_tracked_bindings, ReopeningReview};
use storage::{OpenMode, Storage};
use tracked::Tracking;
pub use tracked::{
    check_tracked_reopening, review_tracked_bindings, BindingConflict, BindingReview,
    StorageGroups, TrackedSnapshot, MAX_TRACKED_BYTES, MAX_TRACKED_PAIR_BYTES,
};
pub(crate) use tracked::{AreaRegistration, Binding};

use crate::{exchange::Status, valid_identifier};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::fmt::{self, Write as _};
use std::fs::{self, TryLockError};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::ExitStatus;
use std::sync::Arc;

pub const HEADER: &str = "biolab-queue\t1";
pub const MAX_JOBS: usize = 10_000;
pub const MAX_FILE_BYTES: u64 = 2 * 1024 * 1024;
const MAX_ATTEMPTS: u32 = 1_000;
const MAX_SAVE_CANDIDATES: u32 = 128;
/// Maior id aceite: 2^53 − 1, representável sem perda como número JSON (painel em JavaScript).
pub const MAX_JOB_ID: u64 = 9_007_199_254_740_991;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum State {
    Queued,
    Running,
    Succeeded,
    Failed,
    Cancelled,
    Interrupted,
}

impl State {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Queued => "queued",
            Self::Running => "running",
            Self::Succeeded => "succeeded",
            Self::Failed => "failed",
            Self::Cancelled => "cancelled",
            Self::Interrupted => "interrupted",
        }
    }

    fn parse(value: &str) -> Option<Self> {
        Some(match value {
            "queued" => Self::Queued,
            "running" => Self::Running,
            "succeeded" => Self::Succeeded,
            "failed" => Self::Failed,
            "cancelled" => Self::Cancelled,
            "interrupted" => Self::Interrupted,
            _ => return None,
        })
    }

    pub fn is_terminal(self) -> bool {
        matches!(self, Self::Succeeded | Self::Failed | Self::Cancelled)
    }

    /// Tabela fechada de transições; tudo o resto é rejeitado.
    fn can_become(self, next: Self) -> bool {
        use State::*;
        matches!(
            (self, next),
            (Queued, Running)
                | (Queued, Cancelled)
                | (Running, Succeeded)
                | (Running, Failed)
                | (Running, Cancelled)
                | (Running, Interrupted)
                | (Interrupted, Queued)
                | (Interrupted, Cancelled)
        )
    }
}

/// Resultado declarado de uma tentativa, não uma prova de execução.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AttemptOutcome {
    Succeeded,
    Failed,
    Interrupted,
}

impl AttemptOutcome {
    fn state(self) -> State {
        match self {
            Self::Succeeded => State::Succeeded,
            Self::Failed => State::Failed,
            Self::Interrupted => State::Interrupted,
        }
    }
}

/// Observação do supervisor, sem criar processos nem conceder autorização.
/// Só comunicar paragens confirmadas após recolher o estado de saída.
#[derive(Debug, Clone, Copy)]
pub enum ProcessEnd {
    LaunchFailed,
    /// O estado da resposta vem do leitor do contrato. Ausência ou erro dão None.
    Exited {
        exit: ExitStatus,
        response: Option<Status>,
    },
    Cancelled(ExitStatus),
    Interrupted(ExitStatus),
}

impl ProcessEnd {
    fn state(self) -> State {
        match self {
            Self::Exited {
                exit,
                response: Some(Status::Ok),
            } if exit.success() => State::Succeeded,
            Self::Exited { .. } | Self::LaunchFailed => State::Failed,
            Self::Cancelled(_) => State::Cancelled,
            Self::Interrupted(_) => State::Interrupted,
        }
    }
}

/// O chamador conserva a associação entre a tentativa e o processo observado.
#[derive(Debug, Clone, Copy)]
pub struct ProcessReport<'a> {
    pub id: u64,
    pub attempt: u32,
    pub adapter_id: &'a str,
    pub end: ProcessEnd,
}

/// Correlação em memória para uma observação assíncrona de limpeza.
/// Não conserva o bloqueio da fila, um PID ou direitos sobre um processo.
#[derive(Debug)]
pub struct InterruptedAttempt {
    opening: Arc<()>,
    id: u64,
    attempt: u32,
}

/// Observação do supervisor sobre toda a árvore, nunca inferida do estado da fila.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProcessCleanup {
    Unconfirmed,
    ProcessesRemaining,
    ConfirmedEmpty,
}

impl ProcessCleanup {
    pub(crate) fn require_empty(self) -> Result<(), RecoveryError> {
        match self {
            Self::ConfirmedEmpty => Ok(()),
            Self::Unconfirmed => Err(RecoveryError::CleanupUnconfirmed),
            Self::ProcessesRemaining => Err(RecoveryError::ProcessesRemaining),
        }
    }
}

#[derive(Debug)]
pub enum RecoveryError {
    DifferentOpening,
    ProcessesRemaining,
    CleanupUnconfirmed,
    Queue(QueueError),
}

impl fmt::Display for RecoveryError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::DifferentOpening => f.write_str("observação de outra abertura da fila"),
            Self::ProcessesRemaining => f.write_str("processos ainda ativos"),
            Self::CleanupUnconfirmed => f.write_str("limpeza de processos por confirmar"),
            Self::Queue(error) => error.fmt(f),
        }
    }
}

impl std::error::Error for RecoveryError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Queue(error) => Some(error),
            _ => None,
        }
    }
}

impl From<QueueError> for RecoveryError {
    fn from(error: QueueError) -> Self {
        Self::Queue(error)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Job {
    pub id: u64,
    /// Chave de idempotência fornecida por quem submete (identificador canónico v1).
    pub key: String,
    pub adapter_id: String,
    pub state: State,
    pub attempts: u32,
}

impl Job {
    /// O limite impede iniciar ou repetir uma tentativa, nunca a desistência.
    pub fn attempt_limit_reached(&self) -> bool {
        self.attempts >= MAX_ATTEMPTS
    }

    fn check_attempt(&self, reported: u32) -> Result<(), QueueError> {
        if self.attempts != reported {
            return Err(QueueError::StaleAttempt {
                reported,
                current: self.attempts,
            });
        }
        Ok(())
    }

    fn validate_transition(&self, to: State) -> Result<(), QueueError> {
        if !self.state.can_become(to) {
            return Err(QueueError::InvalidTransition {
                from: self.state,
                to,
            });
        }
        // Registos legados esgotados continuam legíveis e canceláveis.
        if matches!(to, State::Queued | State::Running) && self.attempt_limit_reached() {
            return Err(QueueError::TooManyAttempts);
        }
        Ok(())
    }
}

#[derive(Debug)]
pub enum QueueError {
    InvalidKey,
    InvalidAdapter,
    /// A mesma chave já existe com outro adaptador.
    KeyConflict,
    UnknownJob,
    /// O mesmo ID ocorre mais de uma vez num lote de resultados.
    DuplicateOutcome,
    /// O resultado não pertence à tentativa atual da tarefa.
    StaleAttempt {
        reported: u32,
        current: u32,
    },
    InvalidTransition {
        from: State,
        to: State,
    },
    Full,
    TooManyAttempts,
    Corrupt {
        line: usize,
    },
    /// Outro handle detém o bloqueio exclusivo da fila.
    Locked,
    /// Sidecar legado, incompleto ou não reconhecido: não o modificar automaticamente.
    LockNeedsReview,
    FileTooLarge,
    PublicationCapacity,
    /// A substituição ocorreu, mas a sincronização posterior falhou.
    DurabilityUncertain(io::Error),
    /// A instância sofreu uma falha pós-substituição e tem de ser reaberta.
    ReopenRequired,
    /// Para esta fila, o arranque e a retoma exigem a guarda da área.
    CustodyRequired,
    /// O registo da área não corresponde à guarda ou à raiz indicadas.
    BindingMismatch,
    /// O ficheiro da fila mudou fora desta abertura.
    DocumentChanged,
    /// O percurso administrativo só opera fora da raiz que preserva.
    StorageInsideAreas,
    /// Para cancelar uma interrupção com área é necessária a fotografia revista.
    SnapshotRequired,
    Io(io::Error),
}

impl fmt::Display for QueueError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidKey => f.write_str("chave de idempotência inválida"),
            Self::InvalidAdapter => f.write_str("identificador de adaptador inválido"),
            Self::KeyConflict => f.write_str("chave já usada com outro adaptador"),
            Self::UnknownJob => f.write_str("tarefa desconhecida"),
            Self::DuplicateOutcome => f.write_str("resultado repetido para a mesma tarefa"),
            Self::StaleAttempt { reported, current } => {
                write!(f, "tentativa divergente: recebida {reported}, atual {current}")
            }
            Self::InvalidTransition { from, to } => {
                write!(f, "transição inválida: {} → {}", from.as_str(), to.as_str())
            }
            Self::Full => f.write_str("fila cheia"),
            Self::TooManyAttempts => f.write_str("número de tentativas acima do limite"),
            Self::Corrupt { line } => write!(f, "ficheiro da fila inválido na linha {line}"),
            Self::Locked => f.write_str("fila bloqueada por outro processo"),
            Self::LockNeedsReview => f.write_str(
                "ficheiro .lock legado, em inicialização ou não reconhecido; confirmar o estado antes de qualquer migração",
            ),
            Self::PublicationCapacity => f.write_str("capacidade de publicação indisponível"),
            Self::FileTooLarge => f.write_str("ficheiro da fila acima do limite"),
            Self::DurabilityUncertain(error) => write!(
                f,
                "fila substituída, durabilidade incerta: {}; reabrir antes de alterar",
                error.kind()
            ),
            Self::ReopenRequired => f.write_str("reabrir a fila antes de alterar"),
            Self::CustodyRequired => f.write_str("operação exige custódia da área"),
            Self::BindingMismatch => f.write_str("registo da área incompatível com a tentativa"),
            Self::DocumentChanged => f.write_str("ficheiro da fila alterado fora desta abertura"),
            Self::StorageInsideAreas => f.write_str("a fila e o bloqueio têm de ficar fora da raiz das áreas"),
            Self::SnapshotRequired => f.write_str("cancelamento exige fotografia da fila interrompida"),
            Self::Io(error) => write!(f, "erro de E/S: {}", error.kind()),
        }
    }
}

impl std::error::Error for QueueError {}

impl From<io::Error> for QueueError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

/// Fila ligada a um ficheiro. O estado em memória acompanha a substituição do ficheiro.
/// Se a sincronização posterior falhar, a instância fica bloqueada para novas mutações.
#[derive(Debug)]
pub struct Queue {
    path: PathBuf,
    storage: Storage,
    // O registo pertence a uma só abertura. Nunca o serializar.
    live_areas: Arc<std::sync::Mutex<HashMap<u64, u32>>>,
    // A alocação sobrevive só enquanto houver observações desta abertura.
    // Nem reabrir o mesmo TSV permite reaproveitar uma confirmação anterior.
    opening: Arc<()>,
    jobs: Vec<Job>,
    keys: HashMap<String, usize>,
    queued: BTreeSet<u64>,
    next_id: u64,
    reopen_required: bool,
    sync_directory: fn(&Path) -> io::Result<()>,
    _lock: LockGuard,
}

/// Protocolo do ficheiro lateral, independente da versão TSV das tarefas.
/// Nunca remover o sidecar v2: escritores antigos usam create_new e têm de falhar.
const LOCK_MARKER: &[u8] = b"biolab-queue-lock\t2\n";
// Mesmo comprimento, mas rejeitado por qualquer leitor v2. Só o criador
// ainda sob exclusão pode confirmar a fila depois de sincronizar os nomes.
const INITIAL_MARKER: &[u8; LOCK_MARKER.len()] = b"biolab-queue-lock\t?\n";

enum MarkerMode {
    Existing,
    New {
        strict: bool,
        charge: publication_budget::Reservation<'static>,
    },
}

/// O SO liberta o lock ao fechar o último handle, inclusive após morte abrupta.
/// O ficheiro permanece. Pressupõe diretório local estável e de confiança.
#[derive(Debug)]
struct LockGuard {
    file: Arc<fs::File>,
    initializing: bool,
}

impl Drop for LockGuard {
    fn drop(&mut self) {
        // Em Unix, flock pertence à descrição aberta: um fork concorrente
        // pode manter uma referência até exec, mesmo após close no pai.
        // Libertar explicitamente antes de fechar; em falha, close continua
        // a ser a salvaguarda do SO. Nunca remover ou recriar o sidecar.
        let _ = self.file.unlock();
    }
}

impl LockGuard {
    fn path(queue: &Path) -> PathBuf {
        let mut path = queue.as_os_str().to_owned();
        path.push(".lock");
        PathBuf::from(path)
    }

    fn try_exclusive(file: &fs::File) -> Result<(), QueueError> {
        match file.try_lock() {
            Ok(()) => Ok(()),
            Err(TryLockError::WouldBlock) => Err(QueueError::Locked),
            Err(TryLockError::Error(error)) => Err(error.into()),
        }
    }

    fn acquire(queue: &Path) -> Result<Self, QueueError> {
        Self::acquire_with_sync(queue, |file, path| {
            file.sync_all()?;
            sync_parent(path)
        })
    }

    fn marker_options() -> fs::OpenOptions {
        let mut options = fs::OpenOptions::new();
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        options.read(true).write(true).create_new(true);
        options
    }

    fn create_marker(path: &Path, strict: bool) -> Result<Option<Self>, QueueError> {
        if !crate::queue::publication_budget::root::file(path) {
            return Err(QueueError::PublicationCapacity);
        }
        let mut charge = publication_budget::reserve(LOCK_MARKER.len())
            .ok_or(QueueError::PublicationCapacity)?;
        let file = match Self::marker_options().open(path) {
            Ok(file) => file,
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => return Ok(None),
            Err(error) => return Err(error.into()),
        };
        // O marcador sobrevive ao guard, mesmo em inicialização parcial.
        charge.track_private();
        Self::validate(file, MarkerMode::New { strict, charge }).map(Some)
    }

    fn acquire_with_sync(
        queue: &Path,
        sync: fn(&fs::File, &Path) -> io::Result<()>,
    ) -> Result<Self, QueueError> {
        let path = Self::path(queue);
        let guard = match fs::symlink_metadata(&path) {
            Ok(_) => Self::existing(queue, true)?,
            Err(error) if error.kind() == io::ErrorKind::NotFound => {
                match Self::create_marker(&path, false)? {
                    Some(guard) => guard,
                    None => Self::existing(queue, true)?,
                }
            }
            Err(error) => return Err(error.into()),
        };
        guard.checked_id(queue)?;
        // Confirmar o marcador antes de permitir mutações na fila, também
        // quando uma inicialização anterior terminou antes do sync.
        sync(&guard.file, &path)?;
        guard.checked_id(queue)?;
        Ok(guard)
    }

    fn marker(&self) -> &'static [u8] {
        if self.initializing {
            INITIAL_MARKER
        } else {
            LOCK_MARKER
        }
    }

    fn validate(file: fs::File, mode: MarkerMode) -> Result<Self, QueueError> {
        let created = !matches!(mode, MarkerMode::Existing);
        let metadata = file.metadata()?;
        if !metadata.is_file() || (!created && metadata.len() != LOCK_MARKER.len() as u64) {
            return Err(QueueError::LockNeedsReview);
        }
        Self::try_exclusive(&file)?;
        // A partir da aquisição, todos os retornos (também erros) libertam
        // explicitamente o lock, antes de fechar o handle.
        let guard = Self {
            file: Arc::new(file),
            initializing: matches!(mode, MarkerMode::New { strict: true, .. }),
        };
        if let MarkerMode::New { charge, .. } = mode {
            if !charge.prepare(&guard.file)? {
                return Err(QueueError::PublicationCapacity);
            }
            // Se falhar, preservar o marcador parcial para diagnóstico. Não
            // apagar, pois a existência do sidecar bloqueia escritores antigos.
            guard.file.as_ref().write_all(guard.marker())?;
            if !charge.permits(&guard.file, LOCK_MARKER.len())? {
                return Err(QueueError::PublicationCapacity);
            }
        } else {
            // Ler sob lock e limitar o tamanho mesmo se a observação anterior
            // estiver desatualizada; um marcador desconhecido nunca é convertido.
            let mut marker = Vec::new();
            guard
                .file
                .as_ref()
                .take(LOCK_MARKER.len() as u64 + 1)
                .read_to_end(&mut marker)?;
            if marker != LOCK_MARKER {
                return Err(QueueError::LockNeedsReview);
            }
        }
        Ok(guard)
    }
}

impl Queue {
    // O objeto continua vivo mesmo depois do desbloqueio. Assim o SO não
    // recicla o seu identificador enquanto houver tentativas sob guarda.
    pub(crate) fn retain_marker(&self) -> Arc<fs::File> {
        Arc::clone(&self._lock.file)
    }

    /// Abre com bloqueio exclusivo (ou começa vazia se o ficheiro não existir) e marca
    /// `running` como `interrupted`. Em erro, o bloqueio é libertado.
    /// Para exigir uma fila preexistente, usar [`Queue::review_reopening`].
    pub fn open(path: &Path) -> Result<Self, QueueError> {
        Self::open_with_sync(path, sync_parent)
    }

    fn open_with_sync(
        path: &Path,
        sync_directory: fn(&Path) -> io::Result<()>,
    ) -> Result<Self, QueueError> {
        Self::open_storage(path, sync_directory, OpenMode::Legacy)
    }

    fn resolve_storage_path(path: &Path) -> Result<PathBuf, QueueError> {
        // Fixar a resolução relativa antes de adquirir o bloqueio. Uma mudança
        // posterior de cwd não pode redirecionar a escrita nem a limpeza.
        let path = std::path::absolute(path)?;
        // Um sidecar nunca pode ser simultaneamente destino de outra fila.
        let name = path
            .file_name()
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "caminho sem nome"))?;
        let name = name.to_string_lossy();
        if name
            .trim_end_matches([' ', '.'])
            .to_ascii_lowercase()
            .ends_with(".lock")
            || (cfg!(windows) && (name.ends_with([' ', '.']) || name.contains(':')))
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "nome de fila reservado ou ambíguo",
            )
            .into());
        }
        Ok(path)
    }

    fn open_storage(
        path: &Path,
        sync_directory: fn(&Path) -> io::Result<()>,
        mode: OpenMode,
    ) -> Result<Self, QueueError> {
        let path = Self::resolve_storage_path(path)?;
        let reviewing = matches!(mode, OpenMode::Preview | OpenMode::Record);
        let mut lock = mode.lock(&path)?;
        let (jobs, storage) = mode.load(&path, &mut lock)?;
        Self::from_locked(path, lock, jobs, storage, sync_directory, reviewing)
    }

    fn from_locked(
        path: PathBuf,
        lock: LockGuard,
        jobs: Vec<Job>,
        storage: Storage,
        sync_directory: fn(&Path) -> io::Result<()>,
        reviewing: bool,
    ) -> Result<Self, QueueError> {
        let next_id = jobs.last().map_or(1, |job| job.id + 1);
        let keys = jobs
            .iter()
            .enumerate()
            .map(|(index, job)| (job.key.clone(), index))
            .collect();
        let queued = jobs
            .iter()
            .filter(|job| job.state == State::Queued)
            .map(|job| job.id)
            .collect();
        let mut queue = Self {
            path,
            storage,
            opening: Arc::new(()),
            live_areas: Arc::default(),
            jobs,
            keys,
            queued,
            next_id,
            reopen_required: false,
            sync_directory,
            _lock: lock,
        };
        // Recuperação: o processo anterior terminou sem registar o resultado.
        if !reviewing && queue.jobs.iter().any(|job| job.state == State::Running) {
            let text = serialize_projected(&queue.jobs, |job| {
                (recovered_state(job.state), job.attempts)
            });
            // Running e Interrupted não pertencem ao índice FIFO; as chaves não mudam.
            queue.commit(&text, |queue| {
                for job in &mut queue.jobs {
                    job.state = recovered_state(job.state);
                }
            })?;
        }
        Ok(queue)
    }

    /// Após uma falha pós-rename, descreve os dados visíveis na substituição,
    /// não uma confirmação de durabilidade após perda de energia.
    pub fn jobs(&self) -> &[Job] {
        &self.jobs
    }

    pub fn get(&self, id: u64) -> Option<&Job> {
        self.job_index(id).map(|index| &self.jobs[index])
    }

    pub(crate) fn storage_path(&self) -> &Path {
        &self.path
    }

    pub(crate) fn opening(&self) -> &Arc<()> {
        &self.opening
    }

    pub(crate) fn check_running(&self, running: &Job) -> Result<(), QueueError> {
        self.ensure_writable()?;
        let current =
            self.current_attempt(running.id, running.attempts, Some(&running.adapter_id))?;
        if current != running || current.state != State::Running {
            return Err(QueueError::InvalidTransition {
                from: current.state,
                to: State::Running,
            });
        }
        Ok(())
    }

    fn job_index(&self, id: u64) -> Option<usize> {
        // Filas contíguas admitem acesso direto, inclusive quando começam acima de 1.
        // Confirmar o ID: documentos legados podem ter lacunas.
        let offset = id.checked_sub(self.jobs.first()?.id)?;
        if let Ok(index) = usize::try_from(offset) {
            if self.jobs.get(index).is_some_and(|job| job.id == id) {
                return Some(index);
            }
        }
        self.jobs.binary_search_by_key(&id, |job| job.id).ok()
    }

    fn by_key(&self, key: &str) -> Option<&Job> {
        self.keys.get(key).map(|&index| &self.jobs[index])
    }

    // Só após rename: o índice reflete o mesmo estado visível que jobs.
    fn append_job(&mut self, job: Job) {
        let previous = self.keys.insert(job.key.clone(), self.jobs.len());
        debug_assert!(previous.is_none());
        if job.state == State::Queued {
            self.queued.insert(job.id);
        }
        self.jobs.push(job);
    }

    /// Submete uma tarefa; a mesma chave e adaptador devolvem a tarefa existente.
    pub fn submit(&mut self, key: &str, adapter_id: &str) -> Result<u64, QueueError> {
        self.ensure_writable()?;
        if !valid_identifier(key) {
            return Err(QueueError::InvalidKey);
        }
        if !valid_identifier(adapter_id) {
            return Err(QueueError::InvalidAdapter);
        }
        if let Some(existing) = self.by_key(key) {
            return if existing.adapter_id == adapter_id {
                self.check_document()?;
                Ok(existing.id)
            } else {
                Err(QueueError::KeyConflict)
            };
        }
        if self.jobs.len() >= MAX_JOBS {
            return Err(QueueError::Full);
        }
        // Ids nunca são reutilizados; esgotado o intervalo, a fila recusa novas tarefas.
        if self.next_id > MAX_JOB_ID {
            return Err(QueueError::Full);
        }
        let id = self.next_id;
        let job = Job {
            id,
            key: key.to_owned(),
            adapter_id: adapter_id.to_owned(),
            state: State::Queued,
            attempts: 0,
        };
        let text = serialize(self.jobs.iter().chain(std::iter::once(&job)));
        self.jobs.reserve(1);
        self.keys.reserve(1);
        self.commit(&text, |queue| queue.append_job(job))?;
        Ok(id)
    }

    /// Regista até MAX_JOBS pedidos numa única substituição durável.
    /// Os ids devolvidos seguem a ordem dos pedidos, incluindo repetições.
    /// Uma entrada inválida ou conflito não persiste nenhuma tarefa do lote.
    pub fn submit_batch(&mut self, requests: &[(&str, &str)]) -> Result<Vec<u64>, QueueError> {
        self.ensure_writable()?;
        if requests.len() > MAX_JOBS {
            return Err(QueueError::Full);
        }
        if requests.is_empty() {
            return Ok(Vec::new());
        }

        // O índice residente cobre as tarefas existentes; o transitório só
        // contém chaves novas emprestadas dos pedidos, sem reconstruir a fila.
        let mut staged_keys: HashMap<&str, (u64, &str)> = HashMap::new();
        let mut staged = Vec::new();
        let mut ids = Vec::with_capacity(requests.len());
        let mut next_id = self.next_id;
        for &(key, adapter_id) in requests {
            if !valid_identifier(key) {
                return Err(QueueError::InvalidKey);
            }
            if !valid_identifier(adapter_id) {
                return Err(QueueError::InvalidAdapter);
            }
            let existing = self
                .by_key(key)
                .map(|job| (job.id, job.adapter_id.as_str()))
                .or_else(|| staged_keys.get(key).copied());
            if let Some((id, existing_adapter)) = existing {
                if existing_adapter != adapter_id {
                    return Err(QueueError::KeyConflict);
                }
                ids.push(id);
                continue;
            }
            if self.jobs.len() + staged.len() >= MAX_JOBS || next_id > MAX_JOB_ID {
                return Err(QueueError::Full);
            }
            let id = next_id;
            next_id += 1;
            staged_keys.insert(key, (id, adapter_id));
            staged.push(Job {
                id,
                key: key.to_owned(),
                adapter_id: adapter_id.to_owned(),
                state: State::Queued,
                attempts: 0,
            });
            ids.push(id);
        }
        if !staged.is_empty() {
            let text = serialize(self.jobs.iter().chain(&staged));
            self.jobs.reserve(staged.len());
            self.keys.reserve(staged.len());
            self.commit(&text, |queue| {
                for job in staged {
                    queue.append_job(job);
                }
            })?;
        } else {
            self.check_document()?;
        }
        Ok(ids)
    }

    pub(crate) fn next_for_start(&self) -> Result<Option<&Job>, QueueError> {
        self.ensure_writable()?;
        let Some(&id) = self.queued.first() else {
            return Ok(None);
        };
        let job = self.get(id).ok_or(QueueError::UnknownJob)?;
        job.validate_transition(State::Running)?;
        Ok(Some(job))
    }

    /// Passa a primeira tarefa `queued` (ordem de submissão) a `running`.
    /// Um registo legado com tentativas esgotadas devolve erro até cancelamento explícito;
    /// não ultrapassa silenciosamente a primeira tarefa da fila.
    pub fn start_next(&mut self) -> Result<Option<u64>, QueueError> {
        self.require_legacy()?;
        let Some(id) = self.next_for_start()?.map(|job| job.id) else {
            self.check_document()?;
            return Ok(None);
        };
        self.transition(id, State::Running)?;
        Ok(Some(id))
    }

    /// Regista o início de até limit tarefas por ordem FIFO numa única substituição.
    /// Devolve (id, tentativa) só após commit; não inicia processos nem reserva recursos.
    /// Se uma tarefa selecionada esgotou as tentativas, não grava nenhum prefixo.
    pub fn start_batch(&mut self, limit: usize) -> Result<Vec<(u64, u32)>, QueueError> {
        self.require_legacy()?;
        if limit > MAX_JOBS {
            return Err(QueueError::Full);
        }
        let mut started = Vec::with_capacity(limit.min(self.queued.len()));
        for &id in self.queued.iter().take(limit) {
            let job = self.get(id).ok_or(QueueError::UnknownJob)?;
            job.validate_transition(State::Running)?;
            started.push((id, job.attempts + 1));
        }
        if let Some(&(last_id, _)) = started.last() {
            self.commit_prefix(last_id, None)?;
        } else if limit > 0 {
            self.check_document()?;
        }
        Ok(started)
    }

    fn commit_prefix(
        &mut self,
        last_id: u64,
        tracking: Option<Tracking>,
    ) -> Result<(), QueueError> {
        // O índice FIFO é ordenado por ID e contém exatamente as tarefas queued.
        // O último ID selecionado identifica o prefixo sem um índice temporário.
        let selected = |job: &Job| job.state == State::Queued && job.id <= last_id;
        let text = serialize_projected(&self.jobs, |job| {
            if selected(job) {
                (State::Running, job.attempts + 1)
            } else {
                (job.state, job.attempts)
            }
        });
        self.commit_with_tracking(&text, tracking, |queue| {
            for job in &mut queue.jobs {
                if selected(job) {
                    queue.queued.remove(&job.id);
                    job.state = State::Running;
                    job.attempts += 1;
                }
            }
        })
    }

    /// Regista um resultado apenas se corresponder à tentativa atual em running.
    /// Quem recebe resultados atrasados deve usar este contrato, não só o ID.
    /// O número de tentativa não autentica a origem nem identifica filas distintas.
    pub fn record_attempt_outcome(
        &mut self,
        id: u64,
        attempt: u32,
        outcome: AttemptOutcome,
    ) -> Result<(), QueueError> {
        self.ensure_writable()?;
        self.check_report(id, attempt, None, outcome.state())?;
        self.transition(id, outcome.state())
    }

    /// Regista resultados de tentativas distintas numa única substituição.
    /// Valida todos os pedidos pela ordem recebida antes de alterar a fila.
    /// Um ID repetido é recusado, mesmo com resultado idêntico. Não executa tarefas.
    pub fn record_attempt_outcomes(
        &mut self,
        outcomes: &[(u64, u32, AttemptOutcome)],
    ) -> Result<(), QueueError> {
        if let [(id, attempt, outcome)] = outcomes {
            return self.record_attempt_outcome(*id, *attempt, *outcome);
        }
        self.commit_reports(
            outcomes
                .iter()
                .map(|&(id, attempt, outcome)| (id, attempt, None, outcome.state())),
        )
    }

    /// Confere a tentativa, o documento e o bloqueio de qualquer fila
    /// antes de pedir cancelamento. Não altera a fila, não identifica um
    /// processo por PID e não substitui a conferência na gravação.
    pub fn check_process_cancellation(
        &self,
        id: u64,
        attempt: u32,
        adapter_id: &str,
    ) -> Result<(), QueueError> {
        self.check_document()?;
        self.check_report(id, attempt, Some(adapter_id), State::Cancelled)
    }

    fn current_attempt(
        &self,
        id: u64,
        attempt: u32,
        adapter: Option<&str>,
    ) -> Result<&Job, QueueError> {
        let job = self.get(id).ok_or(QueueError::UnknownJob)?;
        if adapter.is_some_and(|name| name != job.adapter_id) {
            return Err(QueueError::InvalidAdapter);
        }
        job.check_attempt(attempt)?;
        Ok(job)
    }

    fn check_report(
        &self,
        id: u64,
        attempt: u32,
        adapter: Option<&str>,
        to: State,
    ) -> Result<(), QueueError> {
        let job = self.current_attempt(id, attempt, adapter)?;
        // Cancelled também é um destino administrativo sem processo ativo.
        if job.state != State::Running || !job.state.can_become(to) {
            return Err(QueueError::InvalidTransition {
                from: job.state,
                to,
            });
        }
        Ok(())
    }

    /// Confere todas as observações antes de persistir o lote numa única substituição.
    /// Um cancelamento atrasado nunca pode atingir uma tentativa mais recente.
    pub fn record_process_reports(
        &mut self,
        reports: &[ProcessReport<'_>],
    ) -> Result<(), QueueError> {
        self.commit_reports(reports.iter().map(|report| {
            (
                report.id,
                report.attempt,
                Some(report.adapter_id),
                report.end.state(),
            )
        }))
    }

    fn commit_reports<'a>(
        &mut self,
        reports: impl ExactSizeIterator<Item = (u64, u32, Option<&'a str>, State)>,
    ) -> Result<(), QueueError> {
        self.ensure_writable()?;
        if reports.len() > MAX_JOBS {
            return Err(QueueError::Full);
        }
        if reports.len() == 0 {
            return Ok(());
        }
        let mut staged = HashMap::with_capacity(reports.len());
        for (id, attempt, adapter, to) in reports {
            self.check_report(id, attempt, adapter, to)?;
            if staged.insert(id, to).is_some() {
                return Err(QueueError::DuplicateOutcome);
            }
        }
        let text = serialize_projected(&self.jobs, |job| {
            let state = staged.get(&job.id).copied().unwrap_or(job.state);
            (state, job.attempts)
        });
        self.commit(&text, |queue| {
            // Todos os resultados partem de running: o índice FIFO não muda.
            for job in &mut queue.jobs {
                if let Some(&state) = staged.get(&job.id) {
                    job.state = state;
                }
            }
        })
    }

    /// Alteração explícita por ID; para resultados atrasados usar record_attempt_outcome.
    pub fn succeed(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Succeeded)
    }

    /// Alteração explícita por ID; para resultados atrasados usar record_attempt_outcome.
    pub fn fail(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Failed)
    }

    pub fn cancel(&mut self, id: u64) -> Result<(), QueueError> {
        self.cancel_batch(&[id])
    }

    /// Regista uma interrupção conhecida de uma tarefa running.
    /// Só altera metadados; não controla nem confirma a saída de processos.
    /// Para resultados atrasados usar record_attempt_outcome.
    pub fn interrupt(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Interrupted)
    }

    /// Cancela um lote numa única substituição; nenhum prefixo é gravado em erro.
    /// Repetições no mesmo pedido contam uma vez; estados terminais são recusados.
    pub fn cancel_batch(&mut self, ids: &[u64]) -> Result<(), QueueError> {
        self.mark_batch(ids, State::Cancelled)
    }

    /// Regista interrupções de tarefas running numa única substituição.
    /// Não altera outras tarefas nem incrementa tentativas.
    pub fn interrupt_batch(&mut self, ids: &[u64]) -> Result<(), QueueError> {
        self.mark_batch(ids, State::Interrupted)
    }

    /// Recoloca tarefas interrompidas em FIFO por ID numa única substituição.
    /// IDs repetidos contam uma vez. Uma tentativa esgotada invalida o lote inteiro.
    pub fn requeue_batch(&mut self, ids: &[u64]) -> Result<(), QueueError> {
        self.require_legacy()?;
        self.mark_batch(ids, State::Queued)
    }

    /// Capturar antes de observar a limpeza. Não reserva a tarefa, não atesta a
    /// origem da observação e não altera o ficheiro. Repetir após cada abertura.
    pub fn interrupted_attempt(
        &self,
        id: u64,
        attempt: u32,
        adapter_id: &str,
    ) -> Result<InterruptedAttempt, QueueError> {
        self.ensure_writable()?;
        self.current_attempt(id, attempt, Some(adapter_id))?
            .validate_transition(State::Queued)?;
        // A fila com áreas confere o documento uma vez por seleção de guardas.
        // Na simples, a observação pode ser entregue sem seleção intermédia.
        if !self.is_tracked() {
            self.check_document()?;
        }
        Ok(InterruptedAttempt {
            opening: Arc::clone(&self.opening),
            id,
            attempt,
        })
    }

    /// Retoma explícita por observação, sem iniciar processos. O chamador tem
    /// de verificar a árvore real. Uma saída do líder, só por si, é inconclusiva.
    /// Revalidar todo o lote antes de persistir, incluindo a abertura e a tentativa.
    pub fn requeue_observed(
        &mut self,
        observations: &[(&InterruptedAttempt, ProcessCleanup)],
    ) -> Result<(), RecoveryError> {
        self.require_legacy()?;
        self.requeue_checked(observations.iter().copied())
    }

    pub(crate) fn requeue_checked<'a>(
        &mut self,
        observations: impl ExactSizeIterator<Item = (&'a InterruptedAttempt, ProcessCleanup)>,
    ) -> Result<(), RecoveryError> {
        let staged = self.validate_requeue(observations)?;
        self.commit_marks(&staged, State::Queued)?;
        Ok(())
    }

    pub(crate) fn validate_requeue<'a>(
        &self,
        observations: impl ExactSizeIterator<Item = (&'a InterruptedAttempt, ProcessCleanup)>,
    ) -> Result<HashSet<u64>, RecoveryError> {
        self.ensure_writable()?;
        if observations.len() > MAX_JOBS {
            return Err(QueueError::Full.into());
        }
        let mut staged = HashSet::with_capacity(observations.len());
        for (interrupted, cleanup) in observations {
            if !Arc::ptr_eq(&self.opening, &interrupted.opening) {
                return Err(RecoveryError::DifferentOpening);
            }
            // A chave e o adaptador são imutáveis para o ID nesta abertura.
            self.current_attempt(interrupted.id, interrupted.attempt, None)?
                .validate_transition(State::Queued)?;
            if !staged.insert(interrupted.id) {
                return Err(QueueError::DuplicateOutcome.into());
            }
            cleanup.require_empty()?;
        }
        Ok(staged)
    }

    // Apenas destinos que conservam o contador de tentativas.
    fn mark_batch(&mut self, ids: &[u64], to: State) -> Result<(), QueueError> {
        debug_assert!(matches!(
            to,
            State::Cancelled | State::Interrupted | State::Queued
        ));
        self.ensure_writable()?;
        if ids.len() > MAX_JOBS {
            return Err(QueueError::Full);
        }
        if let (false, [id]) = (self.is_tracked(), ids) {
            return self.transition(*id, to);
        }
        let mut staged = HashSet::new();
        for &id in ids {
            let job = self.get(id).ok_or(QueueError::UnknownJob)?;
            if self.is_tracked() && to == State::Cancelled && job.state == State::Interrupted {
                return Err(QueueError::SnapshotRequired);
            }
            job.validate_transition(to)?;
            staged.insert(id);
        }
        self.commit_marks(&staged, to)
    }

    fn commit_marks(&mut self, staged: &HashSet<u64>, to: State) -> Result<(), QueueError> {
        if staged.is_empty() {
            return Ok(());
        }
        let tracking = if to == State::Queued {
            self.without_bindings(staged)?
        } else {
            None
        };
        self.commit_projection(staged, to, tracking)
    }

    fn commit_projection(
        &mut self,
        staged: &HashSet<u64>,
        to: State,
        tracking: Option<Tracking>,
    ) -> Result<(), QueueError> {
        let text = serialize_projected(&self.jobs, |job| {
            let state = if staged.contains(&job.id) {
                to
            } else {
                job.state
            };
            (state, job.attempts)
        });
        self.commit_with_tracking(&text, tracking, |queue| {
            for job in &mut queue.jobs {
                if staged.contains(&job.id) {
                    if to == State::Queued {
                        queue.queued.insert(job.id);
                    } else {
                        queue.queued.remove(&job.id);
                    }
                    job.state = to;
                }
            }
        })
    }

    /// Alteração administrativa por ID. Para respostas assíncronas usar `requeue_observed`.
    pub fn requeue(&mut self, id: u64) -> Result<(), QueueError> {
        self.require_legacy()?;
        self.transition(id, State::Queued)
    }

    fn transition(&mut self, id: u64, to: State) -> Result<(), QueueError> {
        self.ensure_writable()?;
        let index = self.job_index(id).ok_or(QueueError::UnknownJob)?;
        let from = self.jobs[index].state;
        self.jobs[index].validate_transition(to)?;
        let attempts = self.jobs[index].attempts + u32::from(to == State::Running);
        let text = serialize_projected(&self.jobs, |job| {
            if job.id == id {
                (to, attempts)
            } else {
                (job.state, job.attempts)
            }
        });
        self.commit(&text, |queue| {
            if from == State::Queued {
                queue.queued.remove(&id);
            }
            if to == State::Queued {
                queue.queued.insert(id);
            }
            queue.jobs[index].state = to;
            queue.jobs[index].attempts = attempts;
        })
    }

    fn ensure_writable(&self) -> Result<(), QueueError> {
        if self.reopen_required {
            return Err(QueueError::ReopenRequired);
        }
        Ok(())
    }

    /// Uma falha antes do rename preserva o estado anterior. Depois do rename,
    /// os dados novos já são visíveis; uma falha de sync não permite desfazê-los.
    fn commit(&mut self, text: &str, apply: impl FnOnce(&mut Self)) -> Result<(), QueueError> {
        self.commit_with_tracking(text, None, apply)
    }

    fn commit_with_tracking(
        &mut self,
        text: &str,
        replacement: Option<Tracking>,
        apply: impl FnOnce(&mut Self),
    ) -> Result<(), QueueError> {
        self.ensure_writable()?;
        // A alteração preparada só passa para a memória após a substituição.
        // Não clonar as tarefas que não mudam; manter o mesmo protocolo de I/O.
        if let Err(error) = self
            .storage
            .publish(&self.path, &self._lock, text, replacement)
        {
            // Uma intenção pode sobreviver à falha de rename. A perda
            // da associação também invalida a abertura antes da intenção.
            self.reopen_required |= self
                .storage
                .tracked()
                .is_some_and(|file| file.requires_reopening(&error));
            return Err(error);
        }
        apply(self);
        self.next_id = self.jobs.last().map_or(1, |job| job.id + 1);
        if let Err(error) = self.confirm_publication() {
            self.reopen_required = true;
            return Err(error);
        }
        Ok(())
    }
}

fn recovered_state(state: State) -> State {
    if state == State::Running {
        State::Interrupted
    } else {
        state
    }
}

fn serialize<'a>(jobs: impl IntoIterator<Item = &'a Job>) -> String {
    serialize_projected(jobs, |job| (job.state, job.attempts))
}

// A projeção não possui os registos nem altera o estado visível antes de rename.
fn serialize_projected<'a>(
    jobs: impl IntoIterator<Item = &'a Job>,
    mut project: impl FnMut(&Job) -> (State, u32),
) -> String {
    let mut text = String::from(HEADER);
    text.push('\n');
    for job in jobs {
        let (state, attempts) = project(job);
        writeln!(
            text,
            "{}\t{}\t{}\t{}\t{}",
            job.id,
            job.key,
            job.adapter_id,
            state.as_str(),
            attempts
        )
        .expect("escrever numa String não falha");
    }
    text
}

fn parse_number(value: &str, max: u64) -> Option<u64> {
    crate::adapter::parse_canonical_integer(value, max)
}

/// Admite zero apenas como a versão inicial de uma tarefa por arrancar.
pub fn parse_job_version(text: &str) -> Option<crate::recovery::AttemptId> {
    let (id, number) = text.split_once('/')?;
    let job_id = parse_number(id, MAX_JOB_ID)?;
    let attempt = parse_number(number, u64::from(MAX_ATTEMPTS))?;
    (job_id != 0).then_some(crate::recovery::AttemptId {
        job_id,
        attempt: attempt as u32,
    })
}

/// Tentativa a conferir antes da reabertura. Não inclui chaves ou caminhos.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PendingAttempt {
    pub job_id: u64,
    pub attempt: u32,
    pub state: State,
    pub attempt_limit_reached: bool,
}

fn pending_attempts(jobs: &[Job]) -> Vec<PendingAttempt> {
    jobs.iter()
        .filter(|job| matches!(job.state, State::Running | State::Interrupted))
        .map(|job| PendingAttempt {
            job_id: job.id,
            attempt: job.attempts,
            state: job.state,
            attempt_limit_reached: job.attempt_limit_reached(),
        })
        .collect()
}

/// Resumo anónimo da projeção de reabertura imediata.
/// Não atesta a origem, a ordem das capturas nem o estado de processos.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ReopeningSummary {
    pub job_count: usize,
    pub running_to_interrupted: usize,
    pub total_attempts: u64,
    pub cancelled: usize,
    pub failed: usize,
}

// O primeiro LF é o terminador obrigatório da primeira fila.
const REOPENING_BOUNDARY: &[u8] = b"\n---\n";
pub const MAX_REOPENING_BYTES: u64 = 2 * MAX_FILE_BYTES + REOPENING_BOUNDARY.len() as u64 - 1;

/// Valida dois TSV v1 separados pela linha `---`, sem abrir nem bloquear a fila.
/// Devolve `None` apenas se ambos forem válidos e o segundo divergir da projeção.
pub fn check_reopening(input: &[u8]) -> Result<Option<ReopeningSummary>, QueueError> {
    if input.len() as u64 > MAX_REOPENING_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    let boundary = input
        .windows(REOPENING_BOUNDARY.len())
        .position(|window| window == REOPENING_BOUNDARY)
        .ok_or(QueueError::Corrupt { line: 0 })?;
    let expected = parse_document(&input[..=boundary])?;
    // Um segundo separador não é uma linha de tarefa válida.
    let observed = parse_document(&input[boundary + REOPENING_BOUNDARY.len()..])?;
    Ok(compare_reopening(expected, &observed))
}

fn reopening_summary(expected: &[Job]) -> ReopeningSummary {
    let mut summary = ReopeningSummary {
        job_count: expected.len(),
        running_to_interrupted: 0,
        total_attempts: 0,
        cancelled: 0,
        failed: 0,
    };
    for job in expected {
        match job.state {
            State::Running => summary.running_to_interrupted += 1,
            State::Cancelled => summary.cancelled += 1,
            State::Failed => summary.failed += 1,
            State::Queued | State::Interrupted | State::Succeeded => {}
        }
        summary.total_attempts += u64::from(job.attempts);
    }
    summary
}

fn compare_reopening(mut expected: Vec<Job>, observed: &[Job]) -> Option<ReopeningSummary> {
    let summary = reopening_summary(&expected);
    for job in &mut expected {
        job.state = recovered_state(job.state);
    }
    // A igualdade estrutural inclui identificador, chave, adaptador, estado e tentativas.
    (expected == observed).then_some(summary)
}

/// Valida um ficheiro de fila completo, sem o abrir nem bloquear (para descrição só de leitura).
pub fn parse_document(bytes: &[u8]) -> Result<Vec<Job>, QueueError> {
    if bytes.len() as u64 > MAX_FILE_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    parse(bytes)
}

fn parse(bytes: &[u8]) -> Result<Vec<Job>, QueueError> {
    let text = std::str::from_utf8(bytes).map_err(|_| QueueError::Corrupt { line: 0 })?;
    // A gravação termina sempre em `\n`; sem ele, a última linha pode estar truncada
    // e ainda parecer válida (por exemplo, `12` tentativas lidas como `1`).
    if !text.ends_with('\n') {
        return Err(QueueError::Corrupt {
            line: text.split('\n').count(),
        });
    }
    let mut lines = text.split_terminator('\n');
    if lines.next() != Some(HEADER) {
        return Err(QueueError::Corrupt { line: 1 });
    }
    let mut jobs: Vec<Job> = Vec::new();
    let mut keys = HashSet::new();
    for (index, row) in lines.enumerate() {
        let line = index + 2;
        let corrupt = || QueueError::Corrupt { line };
        let mut fields = row.split('\t');
        let (Some(id), Some(key), Some(adapter_id), Some(state), Some(attempts), None) = (
            fields.next(),
            fields.next(),
            fields.next(),
            fields.next(),
            fields.next(),
            fields.next(),
        ) else {
            return Err(corrupt());
        };
        let id = parse_number(id, MAX_JOB_ID)
            .filter(|id| *id >= 1)
            .ok_or_else(corrupt)?;
        let state = State::parse(state).ok_or_else(corrupt)?;
        let attempts = parse_number(attempts, u64::from(MAX_ATTEMPTS)).ok_or_else(corrupt)? as u32;
        // Coerência mínima: ids estritamente crescentes, chaves únicas, tentativas plausíveis.
        if !valid_identifier(key)
            || !valid_identifier(adapter_id)
            || jobs.last().is_some_and(|last| last.id >= id)
            || !keys.insert(key)
            || (matches!(
                state,
                State::Running | State::Succeeded | State::Failed | State::Interrupted
            ) && attempts == 0)
            || jobs.len() >= MAX_JOBS
        {
            return Err(corrupt());
        }
        jobs.push(Job {
            id,
            key: key.to_owned(),
            adapter_id: adapter_id.to_owned(),
            state,
            attempts,
        });
    }
    Ok(jobs)
}

/// Em Unix, tenta sincronizar o diretório para tornar durável a substituição.
/// No Windows a std não abre diretórios para sincronização; o `rename` fica como está.
fn sync_parent(path: &Path) -> io::Result<()> {
    #[cfg(unix)]
    {
        let parent = match path.parent() {
            Some(parent) if !parent.as_os_str().is_empty() => parent,
            _ => Path::new("."),
        };
        fs::File::open(parent)?.sync_all()?;
    }
    #[cfg(not(unix))]
    let _ = path;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::storage::replace_file;
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    struct Fixture(PathBuf);

    impl Fixture {
        fn new() -> Self {
            static N: AtomicU64 = AtomicU64::new(0);
            let path = std::env::temp_dir().join(format!(
                "biolab-queue-sync-{}-{}",
                std::process::id(),
                N.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }

        fn file(&self) -> PathBuf {
            self.0.join("queue.tsv")
        }
    }

    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn assert_indexes(queue: &Queue) {
        let keys: HashMap<_, _> = queue
            .jobs
            .iter()
            .enumerate()
            .map(|(index, job)| (job.key.clone(), index))
            .collect();
        let queued: BTreeSet<_> = queue
            .jobs
            .iter()
            .filter(|job| job.state == State::Queued)
            .map(|job| job.id)
            .collect();
        assert_eq!(queue.keys, keys);
        assert_eq!(queue.queued, queued);
    }

    #[test]
    fn resident_indexes_preserve_sparse_fifo_and_idempotency() {
        let fixture = Fixture::new();
        let path = fixture.file();
        fs::write(
            &path,
            format!("{HEADER}\n2\ta\tx\trunning\t1\n9\tb\ty\tqueued\t0\n21\tc\tx\tqueued\t0\n"),
        )
        .unwrap();
        let mut queue = Queue::open(&path).unwrap();
        assert_indexes(&queue);
        assert_eq!(queue.get(2).unwrap().state, State::Interrupted);
        assert_eq!(queue.start_next().unwrap(), Some(9));
        assert_indexes(&queue);
        queue.requeue(2).unwrap();
        assert_eq!(queue.start_next().unwrap(), Some(2));
        queue.cancel(21).unwrap();
        queue.succeed(2).unwrap();
        queue.fail(9).unwrap();
        assert_indexes(&queue);
        assert_eq!(queue.start_next().unwrap(), None);
        let requests = [("a", "x"), ("new", "y"), ("new", "y"), ("b", "y")];
        assert_eq!(queue.submit_batch(&requests).unwrap(), [2, 22, 22, 9]);
        assert_indexes(&queue);
        assert!(matches!(
            queue.submit_batch(&[("later", "x"), ("new", "x")]),
            Err(QueueError::KeyConflict)
        ));
        assert_indexes(&queue);
        assert_eq!(queue.submit("later", "x").unwrap(), 23);
        assert_indexes(&queue);
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        assert_indexes(&queue);
        assert_eq!(queue.start_next().unwrap(), Some(22));
        assert_eq!(queue.start_next().unwrap(), Some(23));
        assert_eq!(queue.start_next().unwrap(), None);
        assert_indexes(&queue);
    }

    #[test]
    fn transitions_preserve_identifier_allocations_and_exact_bytes() {
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("a", "x"), ("b", "y"), ("c", "z")])
            .unwrap();
        let addresses: Vec<_> = queue
            .jobs()
            .iter()
            .map(|job| (job.key.as_ptr(), job.adapter_id.as_ptr()))
            .collect();
        assert_eq!(queue.start_next().unwrap(), Some(1));
        queue.cancel_batch(&[3, 1, 3]).unwrap();
        assert_indexes(&queue);
        for (job, (key, adapter)) in queue.jobs().iter().zip(addresses) {
            assert_eq!(job.key.as_ptr(), key);
            assert_eq!(job.adapter_id.as_ptr(), adapter);
        }
        assert_eq!(
            fs::read_to_string(&path).unwrap(),
            format!("{HEADER}\n1\ta\tx\tcancelled\t1\n2\tb\ty\tqueued\t0\n3\tc\tz\tcancelled\t0\n")
        );
        assert_eq!(queue.start_next().unwrap(), Some(2));
    }

    // Estes seis cenários esperam esgotar os nomes antes da quota.
    // 6 × 128 resíduos simultâneos excederiam as 640 unidades comuns.
    static COLLISION_FIXTURE: std::sync::Mutex<()> = std::sync::Mutex::new(());

    #[test]
    fn recovery_at_capacity_preserves_bytes_and_releases_lock_on_failed_save() {
        let _collision = COLLISION_FIXTURE.lock().unwrap_or_else(|e| e.into_inner());
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut before = format!("{HEADER}\n");
        let mut expected = before.clone();
        for id in 1..=MAX_JOBS {
            let (state, attempts) = match id % 4 {
                0 => ("running", 1),
                1 => ("queued", 0),
                2 => ("succeeded", 2),
                _ => ("interrupted", 3),
            };
            let recovered = if state == "running" {
                "interrupted"
            } else {
                state
            };
            writeln!(before, "{id}\tjob-{id}\tx\t{state}\t{attempts}").unwrap();
            writeln!(expected, "{id}\tjob-{id}\tx\t{recovered}\t{attempts}").unwrap();
        }
        fs::write(&path, &before).unwrap();
        for candidate in 0..MAX_SAVE_CANDIDATES {
            let mut temporary = path.as_os_str().to_owned();
            temporary.push(format!(".tmp-{}-{candidate}", std::process::id()));
            fs::write(PathBuf::from(temporary), b"ocupado").unwrap();
        }
        assert!(matches!(Queue::open(&path), Err(QueueError::Io(_))));
        assert_eq!(fs::read_to_string(&path).unwrap(), before);
        let mut first = path.as_os_str().to_owned();
        first.push(format!(".tmp-{}-0", std::process::id()));
        fs::remove_file(PathBuf::from(first)).unwrap();
        let queue = Queue::open(&path).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), expected);
        assert_eq!(queue.jobs().len(), MAX_JOBS);
        assert_indexes(&queue);
    }

    #[test]
    fn resident_indexes_are_unchanged_on_failed_persistence() {
        let _collision = COLLISION_FIXTURE.lock().unwrap_or_else(|e| e.into_inner());
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue.submit("a", "x").unwrap();
        let before = fs::read(&path).unwrap();
        for candidate in 0..MAX_SAVE_CANDIDATES {
            let mut temporary = path.as_os_str().to_owned();
            temporary.push(format!(".tmp-{}-{candidate}", std::process::id()));
            fs::write(PathBuf::from(temporary), b"ocupado").unwrap();
        }
        assert!(matches!(queue.start_next(), Err(QueueError::Io(_))));
        assert!(matches!(queue.cancel_batch(&[1]), Err(QueueError::Io(_))));
        queue.cancel_batch(&[]).unwrap();
        assert!(matches!(queue.submit("b", "x"), Err(QueueError::Io(_))));
        assert!(matches!(
            queue.submit_batch(&[("c", "x"), ("d", "x")]),
            Err(QueueError::Io(_))
        ));
        assert_indexes(&queue);
        assert_eq!(queue.jobs().len(), 1);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_eq!(queue.submit("a", "x").unwrap(), 1);
        assert!(queue.by_key("b").is_none());
        assert!(queue.by_key("c").is_none());
    }

    #[test]
    fn a_replaced_candidate_is_never_published_or_removed_on_failure() {
        for fail in [false, true] {
            let fixture = Fixture::new();
            let path = fixture.file();
            fs::write(&path, "original").unwrap();
            let mut name = path.as_os_str().to_owned();
            name.push(format!(".tmp-{}-0", std::process::id()));
            let temp = PathBuf::from(name);
            let saved = fixture.0.join("saved");
            let result = replace_file(
                &path,
                "staged",
                None,
                |p| fs::File::create_new(p),
                |_| {
                    fs::rename(&temp, &saved)?;
                    fs::copy(&saved, &temp)?;
                    if fail {
                        return Err(QueueError::LockNeedsReview);
                    }
                    Ok(())
                },
            );
            assert!(result.is_err());
            assert_eq!(fs::read(path).unwrap(), b"original");
            assert_eq!(fs::read(saved).unwrap(), b"staged");
            assert_eq!(fs::read(temp).unwrap(), b"staged");
        }
    }

    #[test]
    fn a_divergent_candidate_is_preserved_instead_of_confirming_its_original_bytes() {
        for fail in [false, true] {
            let fixture = Fixture::new();
            let path = fixture.file();
            let mut name = path.as_os_str().to_owned();
            name.push(format!(".tmp-{}-0", std::process::id()));
            let temp = PathBuf::from(name);
            let result = replace_file(
                &path,
                "staged",
                None,
                |p| fs::File::create_new(p),
                |_| {
                    fs::write(&temp, b"edited")?;
                    if fail {
                        return Err(QueueError::LockNeedsReview);
                    }
                    Ok(())
                },
            );
            assert!(result.is_err());
            assert!(!path.exists());
            assert_eq!(fs::read(temp).unwrap(), b"edited");
        }
    }

    #[test]
    fn simple_publication_detects_changes_during_sync_and_requires_reopening() {
        fn change_document(path: &Path) -> io::Result<()> {
            sync_parent(path)?;
            let data = fs::read_to_string(path)?.replace("\ta\t", "\tz\t");
            fs::write(path, data)
        }
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open_with_sync(&path, change_document).unwrap();
        assert!(matches!(
            queue.submit("a", "fixture"),
            Err(QueueError::DurabilityUncertain(_))
        ));
        assert_eq!(queue.get(1).unwrap().key, "a");
        let visible = fs::read(&path).unwrap();
        assert_eq!(parse_document(&visible).unwrap()[0].key, "z");
        assert!(matches!(
            queue.submit("b", "fixture"),
            Err(QueueError::ReopenRequired)
        ));
        assert_eq!(fs::read(&path).unwrap(), visible);
        drop(queue);
        let mut next = Queue::review_reopening(&path).unwrap().reopen().unwrap();
        assert_eq!(next.submit("z", "fixture").unwrap(), 1);
    }

    #[test]
    fn failed_rename_cleans_only_the_acquired_temporary() {
        let fixture = Fixture::new();
        let destination = fixture.file();
        fs::create_dir(&destination).unwrap();
        let sentinel = destination.join("sentinel");
        fs::write(&sentinel, b"preservar").unwrap();
        let mut occupied = destination.as_os_str().to_owned();
        occupied.push(format!(".tmp-{}-0", std::process::id()));
        let occupied = PathBuf::from(occupied);
        fs::write(&occupied, b"alheio").unwrap();

        assert!(replace_file(
            &destination,
            "fixture",
            None,
            crate::workspace::create_exclusive,
            |_| Ok(())
        )
        .is_err());
        assert_eq!(fs::read(&sentinel).unwrap(), b"preservar");
        assert_eq!(fs::read(&occupied).unwrap(), b"alheio");
        assert_eq!(fs::read_dir(&fixture.0).unwrap().count(), 2);
    }

    fn fail_sync(_: &Path) -> io::Result<()> {
        Err(io::Error::other("falha sintética depois de rename"))
    }

    #[test]
    fn fixture_retry_after_uncertain_publication_requires_a_matching_reopening() {
        use super::fixture::{CaptureEcho, FixtureContracts, FixtureSpec};
        use crate::recovery::ReleaseError;
        for separate in [true, false] {
            let files = Fixture::new();
            let path = files.file();
            let root = files.0.join("areas");
            fs::create_dir(&root).unwrap();
            let mut queue = Queue::create_tracked(&path, &root).unwrap();
            let descriptor = include_bytes!("../tests/fixtures/adapter-descriptor-v1.tsv");
            let mut contracts = FixtureContracts::new(&queue, "1", descriptor).unwrap();
            let spec = FixtureSpec {
                key: "key",
                descriptor,
                payload: b"requeue",
                capture: CaptureEcho::MetadataOnly,
            };
            let ids = contracts.submit(&mut queue, &[spec]).unwrap();
            let mut first = contracts
                .start(&mut queue, &root, &ids)
                .unwrap()
                .pop()
                .unwrap()
                .into_custody();
            queue.interrupt(1).unwrap();
            let interrupted = fs::read(&path).unwrap();
            let pending = first.recovery(&queue).unwrap();
            queue.sync_directory = fail_sync;
            let empty = ProcessCleanup::ConfirmedEmpty;
            let result = if separate {
                let receipt = queue.release_custodied(pending, empty).unwrap();
                queue
                    .requeue_released(&[&receipt])
                    .map_err(ReleaseError::Observation)
            } else {
                queue.recover_custodied(vec![(pending, empty)])
            };
            assert!(matches!(
                result,
                Err(ReleaseError::Observation(RecoveryError::Queue(
                    QueueError::DurabilityUncertain(_)
                )))
            ));
            let committed = fs::read(&path).unwrap();
            assert!(contracts.start(&mut queue, &root, &ids).is_err());
            assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
            drop(queue);
            fs::write(&path, &interrupted).unwrap();
            let mut previous = Queue::open_tracked(&path).unwrap();
            assert!(contracts.submit(&mut previous, &[spec]).is_err());
            assert!(first.recovery(&previous).is_err());
            drop(previous);
            fs::write(&path, &committed).unwrap();
            let mut queue = Queue::open_tracked(&path).unwrap();
            let next = contracts
                .start(&mut queue, &root, &ids)
                .unwrap()
                .pop()
                .unwrap();
            assert_eq!(next.request(&queue).unwrap().request_id, 2);
            queue.cancel(1).unwrap();
            let mut second = next.into_custody();
            let observation = second.terminal(&queue).unwrap();
            queue.finish_custodied(vec![(observation, empty)]).unwrap();
            assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        }
    }

    #[test]
    fn fixture_preserves_contract_and_custody_at_all_three_uncertain_publications() {
        use super::fixture::{
            record_fixture_batch, CaptureEcho, Completion, FixtureContracts, FixtureError,
            FixtureSpec, ECHO_FILE,
        };
        use crate::exchange::{encode_response, Response};
        use crate::recovery::ReleaseError;

        let files = Fixture::new();
        let path = files.file();
        let root = files.0.join("areas");
        fs::create_dir(&root).unwrap();
        let mut queue = Queue::create_tracked(&path, &root).unwrap();
        let spec = FixtureSpec {
            key: "key",
            descriptor: include_bytes!("../tests/fixtures/adapter-descriptor-v1.tsv"),
            payload: b"binary\0",
            capture: CaptureEcho::File { max_bytes: 7 },
        };
        let empty = ProcessCleanup::ConfirmedEmpty;
        let mut contracts = FixtureContracts::new(&queue, "1", spec.descriptor).unwrap();
        queue.sync_directory = fail_sync;
        assert!(matches!(
            contracts.submit(&mut queue, &[spec]),
            Err(FixtureError::Custody(ReleaseError::Queue(
                QueueError::DurabilityUncertain(_)
            )))
        ));
        let submitted = fs::read(&path).unwrap();
        assert!(contracts.start(&mut queue, &root, &[1]).is_err());
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        let ids = contracts.submit(&mut queue, &[spec]).unwrap();
        assert_eq!(ids, [1]);
        assert_eq!(fs::read(&path).unwrap(), submitted);
        queue.sync_directory = fail_sync;
        let Err(FixtureError::Start(error)) = contracts.start(&mut queue, &root, &ids) else {
            panic!("a substituição sem confirmação retém a guarda")
        };
        let mut owner = error.into_parts().1.pop().unwrap();
        assert_eq!(owner.attempt_id().attempt, 1);
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        queue
            .recover_custodied(vec![(owner.recovery(&queue).unwrap(), empty)])
            .unwrap();
        let mut second = contracts
            .start(&mut queue, &root, &ids)
            .unwrap()
            .pop()
            .unwrap();
        let request = second.request(&queue).unwrap();
        assert_eq!(request.request_id, 2);
        let simulated = encode_response(
            request,
            &Response {
                request_id: request.request_id,
                status: Status::Ok,
                payload: spec.payload.to_vec(),
            },
        );
        let observation = second
            .observe(&queue)
            .unwrap()
            .complete(
                empty,
                Completion::Exited {
                    exit: ExitStatus::default(),
                    frame: Some(&simulated),
                },
            )
            .unwrap();
        queue.sync_directory = fail_sync;
        assert!(matches!(
            record_fixture_batch(&mut queue, vec![observation]),
            Err(FixtureError::Custody(ReleaseError::Queue(
                QueueError::DurabilityUncertain(_)
            )))
        ));
        assert!(matches!(second.observe(&queue), Err(FixtureError::Sealed)));
        let visible = fs::read(&path).unwrap();
        let report = TrackedSnapshot::parse(&visible)
            .unwrap()
            .inspect_areas(&root)
            .unwrap();
        assert_eq!(report.pending_terminal, 1);
        let echo = root.join(&report.areas[0].name).join(ECHO_FILE);
        assert_eq!(fs::read(&echo).unwrap(), spec.payload);
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        assert_eq!(queue.get(1).unwrap().state, State::Succeeded);
        assert_eq!(queue.get(1).unwrap().attempts, 2);
        assert_eq!(contracts.submit(&mut queue, &[spec]).unwrap(), [1]);
        assert!(contracts.start(&mut queue, &root, &ids).is_err());
        assert_eq!(fs::read(&path).unwrap(), visible);
        // Uma confirmação incerta não pode ser reconstruída pela fotografia.
        assert!(matches!(
            fixture::check_recorded_log(&queue, &[&second], "1", &mut &[][..]),
            Err(fixture::LogReviewError::Selection)
        ));
        let mut guard = second.into_custody();
        queue
            .finish_custodied(vec![(guard.terminal(&queue).unwrap(), empty)])
            .unwrap();
        assert!(!echo.exists());
        assert_eq!(fs::read_dir(root).unwrap().count(), 0);
    }

    #[test]
    fn uncertain_start_keeps_original_guards_without_replaying_or_writing_again() {
        use crate::recovery::{ReconcileAction, ReconcileRequest, ReleaseError};
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let root = fixture.0.join("areas");
        fs::create_dir(&root).unwrap();
        let mut queue = Queue::create_tracked(&path, &root).unwrap();
        queue
            .submit_batch(&[("a", "fixture"), ("b", "fixture"), ("later", "fixture")])
            .unwrap();
        let plan = || {
            OutputPlan::new(
                &["out"],
                Quota {
                    max_files: 1,
                    max_total_bytes: 3,
                    max_entries: 2,
                },
            )
            .unwrap()
        };
        let before = fs::read(&path).unwrap();
        let wrong = vec![(queue.jobs()[1].clone(), plan())];
        let error = queue.start_retaining_custody(&root, wrong).err().unwrap();
        assert!(matches!(error.cause(), ReleaseError::NotCurrentHead));
        assert_eq!(error.retained_count(), 0);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        let prefix = queue
            .jobs()
            .iter()
            .take(2)
            .map(|job| (job.clone(), plan()))
            .collect();
        queue.sync_directory = fail_sync;
        let error = queue.start_retaining_custody(&root, prefix).err().unwrap();
        assert_eq!(error.retained_count(), 2);
        assert!(!format!("{error:?}").contains("areas"));
        let (cause, mut owners) = error.into_parts();
        assert!(matches!(
            cause,
            ReleaseError::Queue(QueueError::DurabilityUncertain(_))
        ));
        assert!(owners[0].write_output(&queue, "out", b"bad").is_err());
        assert_eq!(queue.jobs()[0].state, State::Running);
        assert_eq!(queue.jobs()[1].state, State::Running);
        assert_eq!(queue.jobs()[2].state, State::Queued);
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        assert_eq!(queue.jobs()[0].state, State::Interrupted);
        assert!(owners[1].write_output(&queue, "out", b"old").is_err());
        let visible = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
        queue.cancel_reviewed(&visible, &[2]).unwrap();
        let requests = [
            ReconcileRequest {
                id: owners[0].attempt_id(),
                action: ReconcileAction::Retry,
            },
            ReconcileRequest {
                id: owners[1].attempt_id(),
                action: ReconcileAction::Finish,
            },
        ];
        let selection = queue
            .prepare_reconciliation(&root, &mut owners, &requests)
            .unwrap();
        let observations = requests
            .iter()
            .rev()
            .map(|req| {
                selection
                    .begin_observation(req.id)
                    .unwrap()
                    .complete(ProcessCleanup::ConfirmedEmpty)
            })
            .collect();
        selection.record(&mut queue, observations).unwrap();
        drop(queue);
        let queue = Queue::open_tracked(&path).unwrap();
        assert!(queue.inspect_areas(&root).unwrap().areas.is_empty());
        assert_eq!(
            queue
                .jobs()
                .iter()
                .map(|j| (j.state, j.attempts))
                .collect::<Vec<_>>(),
            [
                (State::Queued, 1),
                (State::Cancelled, 1),
                (State::Queued, 0)
            ]
        );
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
    }

    #[test]
    fn tracked_sync_failure_keeps_the_visible_prefix_and_requires_reopening() {
        use crate::recovery::ReleaseError;
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let root = fixture.0.join("areas");
        fs::create_dir(&root).unwrap();
        let mut queue = Queue::create_tracked(&path, &root).unwrap();
        queue.submit_batch(&[("a", "x"), ("b", "x")]).unwrap();
        let quota = Quota {
            max_files: 0,
            max_total_bytes: 0,
            max_entries: 1,
        };
        let requests = queue
            .jobs()
            .iter()
            .map(|job| (job.clone(), OutputPlan::new(&[], quota).unwrap()))
            .collect();
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.start_custodied_batch(&root, requests),
            Err(ReleaseError::Queue(QueueError::DurabilityUncertain(_)))
        ));
        let visible = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible.jobs());
        assert_eq!(visible.inspect_areas(&root).unwrap().matching_metadata, 2);
        assert!(matches!(queue.cancel(1), Err(QueueError::ReopenRequired)));
        drop(queue);
        assert!(matches!(
            Queue::open_storage(&path, fail_sync, OpenMode::Existing),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let mut queue = Queue::open_tracked(&path).unwrap();
        let snapshot = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(snapshot.inspect_areas(&root).unwrap().interrupted, 2);
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.cancel_reviewed(&snapshot, &[2, 1]),
            Err(QueueError::DurabilityUncertain(_))
        ));
        drop(queue);
        let queue = Queue::open_tracked(&path).unwrap();
        let review = queue.inspect_areas(&root).unwrap();
        assert_eq!((review.pending_terminal, review.matching_metadata), (2, 2));
    }

    #[test]
    fn tracked_lock_changed_during_sync_keeps_visible_state_and_requires_reopening() {
        fn change_lock(path: &Path) -> io::Result<()> {
            sync_parent(path)?;
            fs::hard_link(LockGuard::path(path), path.with_extension("alias"))
        }
        let fixture = Fixture::new();
        let path = fixture.file();
        let root = fixture.0.join("areas");
        fs::create_dir(&root).unwrap();
        let mut queue = Queue::create_tracked(&path, &root).unwrap();
        queue.sync_directory = change_lock;
        assert!(matches!(
            queue.submit("a", "fixture"),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let visible = fs::read(&path).unwrap();
        assert_eq!(
            queue.jobs(),
            TrackedSnapshot::parse(&visible).unwrap().jobs()
        );
        assert_eq!(queue.get(1).unwrap().key, "a");
        fs::remove_file(path.with_extension("alias")).unwrap();
        assert!(matches!(
            queue.submit("b", "fixture"),
            Err(QueueError::ReopenRequired)
        ));
        assert_eq!(fs::read(&path).unwrap(), visible);
        drop(queue);
        let mut fresh = Queue::open_tracked(&path).unwrap();
        assert_eq!(fresh.submit("a", "fixture").unwrap(), 1);
        assert_eq!(fresh.submit("b", "fixture").unwrap(), 2);
    }

    #[test]
    fn uncertain_mixed_publication_exposes_both_changes_and_requires_a_new_opening() {
        use crate::recovery::ReleaseError;
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let root = fixture.0.join("areas");
        fs::create_dir(&root).unwrap();
        let mut queue = Queue::create_tracked(&path, &root).unwrap();
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x")])
            .unwrap();
        let quota = Quota {
            max_files: 0,
            max_total_bytes: 0,
            max_entries: 1,
        };
        let requests = queue
            .jobs()
            .iter()
            .map(|job| (job.clone(), OutputPlan::new(&[], quota).unwrap()))
            .collect();
        let mut owners = queue.start_custodied_batch(&root, requests).unwrap();
        let [retry, finish, retained] = owners.as_mut_slice() else {
            unreachable!()
        };
        queue.interrupt_batch(&[1, 3]).unwrap();
        queue.fail(2).unwrap();
        let empty = ProcessCleanup::ConfirmedEmpty;
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.reconcile_custodied(
                vec![(retry.recovery(&queue).unwrap(), empty)],
                vec![(finish.terminal(&queue).unwrap(), empty)],
            ),
            Err(ReleaseError::Queue(QueueError::DurabilityUncertain(_)))
        ));
        let current = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), current.jobs());
        assert_indexes(&queue);
        assert_eq!(current.binding_count(), 1);
        assert_eq!(current.inspect_areas(&root).unwrap().matching_metadata, 1);
        assert_eq!(queue.get(1).unwrap().state, State::Queued);
        assert_eq!(queue.get(2).unwrap().state, State::Failed);
        assert!(matches!(
            retained.recovery(&queue),
            Err(ReleaseError::Queue(QueueError::ReopenRequired))
        ));
        drop(queue);
        let queue = Queue::open_tracked(&path).unwrap();
        assert_eq!(queue.jobs(), current.jobs());
        assert_indexes(&queue);
        assert!(retry.recovery(&queue).is_err());
        assert!(finish.terminal(&queue).is_err());
        assert!(retained.recovery(&queue).is_ok());
    }

    #[test]
    fn tracked_removals_never_replay_after_uncertain_publication() {
        use crate::recovery::ReleaseError;
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let root = fixture.0.join("areas");
        fs::create_dir(&root).unwrap();
        let mut queue = Queue::create_tracked(&path, &root).unwrap();
        queue.submit_batch(&[("a", "x"), ("b", "x")]).unwrap();
        let quota = Quota {
            max_files: 0,
            max_total_bytes: 0,
            max_entries: 1,
        };
        let requests = queue
            .jobs()
            .iter()
            .map(|job| (job.clone(), OutputPlan::new(&[], quota).unwrap()))
            .collect();
        let mut owners = queue.start_custodied_batch(&root, requests).unwrap();
        queue.interrupt(1).unwrap();
        queue.succeed(2).unwrap();
        let empty = ProcessCleanup::ConfirmedEmpty;
        let pending = owners[0].recovery(&queue).unwrap();
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.recover_custodied(vec![(pending, empty)]),
            Err(ReleaseError::Observation(RecoveryError::Queue(
                QueueError::DurabilityUncertain(_)
            )))
        ));
        assert_eq!(queue.get(1).unwrap().state, State::Queued);
        assert!(matches!(
            owners[1].terminal(&queue),
            Err(ReleaseError::Queue(QueueError::ReopenRequired))
        ));
        let snapshot = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(snapshot.binding_count(), 1);
        assert_eq!(snapshot.inspect_areas(&root).unwrap().matching_metadata, 1);
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        assert!(owners[0].recovery(&queue).is_err());
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.finish_custodied(vec![(owners[1].terminal(&queue).unwrap(), empty)]),
            Err(ReleaseError::Queue(QueueError::DurabilityUncertain(_)))
        ));
        drop(queue);
        let queue = Queue::open_tracked(&path).unwrap();
        assert!(owners[1].terminal(&queue).is_err());
        assert_eq!(queue.get(2).unwrap().state, State::Succeeded);
        assert!(queue.inspect_areas(&root).unwrap().areas.is_empty());
        assert!(fs::read_dir(root).unwrap().next().is_none());
    }

    #[test]
    fn post_rename_failure_keeps_visible_state_and_blocks_all_mutations() {
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        assert!(matches!(
            queue.submit("a", "x"),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let bytes = fs::read(&path).unwrap();
        let visible = parse_document(&bytes).unwrap();
        assert_eq!(visible, queue.jobs());
        assert_eq!(queue.next_id, 2);
        assert!(matches!(
            queue.submit("a", "x"),
            Err(QueueError::ReopenRequired)
        ));
        assert!(matches!(
            queue.submit("b", "x"),
            Err(QueueError::ReopenRequired)
        ));
        assert!(matches!(
            queue.start_next(),
            Err(QueueError::ReopenRequired)
        ));
        for result in [
            queue.succeed(1),
            queue.fail(1),
            queue.cancel(1),
            queue.requeue(1),
        ] {
            assert!(matches!(result, Err(QueueError::ReopenRequired)));
        }
        assert_eq!(fs::read(&path).unwrap(), bytes);
        assert_eq!(queue.jobs(), visible);
        assert!(matches!(Queue::open(&path), Err(QueueError::Locked)));
        drop(queue);

        // Reabrir confirma o estado visível, não a durabilidade histórica.
        let mut reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.submit("a", "x").unwrap(), 1);
        assert_eq!(reopened.submit("b", "x").unwrap(), 2);
    }

    #[test]
    fn batch_post_rename_failure_preserves_entire_visible_batch() {
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        let requests = [("a", "x"), ("b", "y"), ("a", "x")];
        assert!(matches!(
            queue.submit_batch(&requests),
            Err(QueueError::DurabilityUncertain(_))
        ));
        assert_indexes(&queue);
        assert_eq!(queue.next_id, 3);
        assert_eq!(queue.jobs().len(), 2);
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        for batch in [&requests[..], &[][..]] {
            assert!(matches!(
                queue.submit_batch(batch),
                Err(QueueError::ReopenRequired)
            ));
        }
        drop(queue);
        let mut reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.submit_batch(&requests).unwrap(), [1, 2, 1]);
        assert_eq!(reopened.submit("c", "x").unwrap(), 3);
    }

    #[test]
    fn guarded_attempts_share_the_marker_without_retaining_the_lock() {
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("a", "fixture"), ("b", "fixture")])
            .unwrap();
        let marker = Arc::downgrade(&queue._lock.file);
        let mut start = |id| {
            let job = queue.get(id).unwrap().clone();
            let plan = OutputPlan::new(
                &[],
                Quota {
                    max_files: 0,
                    max_total_bytes: 0,
                    max_entries: 1,
                },
            )
            .unwrap();
            queue.start_guarded(&job, &fixture.0, plan).unwrap()
        };
        let mut first = start(1);
        let mut second = start(2);
        drop(queue);
        assert_eq!(marker.strong_count(), 2);
        let reopened = Queue::open(&path).unwrap();
        for area in [&mut first, &mut second] {
            area.recovery(&reopened)
                .unwrap()
                .release(ProcessCleanup::ConfirmedEmpty)
                .unwrap();
        }
        drop(first);
        assert!(marker.upgrade().is_some());
        drop(second);
        assert!(marker.upgrade().is_none());
        assert!(matches!(Queue::open(&path), Err(QueueError::Locked)));
    }

    #[test]
    fn uncertain_guarded_start_never_delivers_a_workspace_or_reuses_the_attempt() {
        use crate::recovery::ReleaseError;
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        fs::write(&path, format!("{HEADER}\n2\ta\tx\tqueued\t0\n")).unwrap();
        let root = path.parent().unwrap().join("areas");
        fs::create_dir(&root).unwrap();
        let plan = || {
            OutputPlan::new(
                &[],
                Quota {
                    max_files: 0,
                    max_total_bytes: 0,
                    max_entries: 1,
                },
            )
            .unwrap()
        };
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        let job = queue.get(2).unwrap().clone();
        assert!(matches!(
            queue.start_guarded(&job, &root, plan()),
            Err(ReleaseError::Queue(QueueError::DurabilityUncertain(_)))
        ));
        assert_indexes(&queue);
        assert_eq!(queue.get(2).unwrap().state, State::Running);
        assert_eq!(
            queue.jobs(),
            parse_document(&fs::read(&path).unwrap()).unwrap()
        );
        assert!(matches!(
            queue.start_guarded(&job, &root, plan()),
            Err(ReleaseError::Queue(QueueError::ReopenRequired))
        ));
        assert!(fs::read_dir(root).unwrap().next().is_none());
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        let job = queue.get(2).unwrap();
        assert_eq!((job.state, job.attempts), (State::Interrupted, 1));
        assert_eq!(queue.start_next().unwrap(), None);
    }

    #[test]
    fn custodied_batch_sync_failure_requires_reopening_without_replaying() {
        use crate::recovery::ReleaseError;
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let areas = fixture.0.join("areas");
        fs::create_dir(&areas).unwrap();
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("first", "x"), ("second", "x")])
            .unwrap();
        let mut prepare = |id| {
            let job = queue.get(id).unwrap().clone();
            let quota = Quota {
                max_files: 0,
                max_total_bytes: 0,
                max_entries: 1,
            };
            let plan = OutputPlan::new(&[], quota).unwrap();
            queue.start_custodied(&job, &areas, plan).unwrap()
        };
        let mut a = prepare(1);
        let mut b = prepare(2);
        queue.interrupt_batch(&[1, 2]).unwrap();
        let empty = ProcessCleanup::ConfirmedEmpty;
        let batch = vec![
            (a.recovery(&queue).unwrap(), empty),
            (b.recovery(&queue).unwrap(), empty),
        ];
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.recover_custodied(batch),
            Err(ReleaseError::Observation(RecoveryError::Queue(
                QueueError::DurabilityUncertain(_)
            )))
        ));
        assert!(fs::read_dir(&areas).unwrap().next().is_none());
        assert_indexes(&queue);
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert!(visible
            .iter()
            .all(|job| job.state == State::Queued && job.attempts == 1));
        assert!(matches!(
            queue.start_next(),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        assert!(a.recovery(&queue).is_err());
        assert!(b.recovery(&queue).is_err());
        assert_eq!(queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
    }

    #[test]
    fn uncertain_queue_sync_blocks_a_writer_even_when_its_job_did_not_change() {
        use crate::recovery::ReleaseError;
        use crate::workspace::{OutputPlan, Quota};
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        let id = queue.submit("first", "x").unwrap();
        let job = queue.get(id).unwrap().clone();
        let plan = OutputPlan::new(
            &["output"],
            Quota {
                max_files: 1,
                max_entries: 2,
                max_total_bytes: 2,
            },
        )
        .unwrap();
        let areas = path.parent().unwrap().join("areas");
        fs::create_dir(&areas).unwrap();
        let mut owner = queue.start_custodied(&job, &areas, plan).unwrap();
        let mut writer = owner.begin_output(&queue, "output", 2).unwrap();
        writer.append(&queue, b"a").unwrap();
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.submit("other", "x"),
            Err(QueueError::DurabilityUncertain(_))
        ));
        assert_eq!(queue.get(id).unwrap().state, State::Running);
        assert!(matches!(
            writer.append(&queue, b"b"),
            Err(ReleaseError::Queue(QueueError::ReopenRequired))
        ));
        assert!(writer.complete(&queue).is_err());
        let area = fs::read_dir(&areas)
            .unwrap()
            .next()
            .unwrap()
            .unwrap()
            .path();
        assert_eq!(fs::read(area.join("output")).unwrap(), b"a");
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        assert_eq!(queue.get(id).unwrap().state, State::Interrupted);
        assert!(owner.recovery(&queue).is_err());
        owner.finish(ProcessCleanup::ConfirmedEmpty).unwrap();
        assert!(fs::read_dir(&areas).unwrap().next().is_none());
        assert_eq!(queue.start_batch(2).unwrap(), [(2, 1)]);
    }

    #[test]
    fn observed_requeue_requires_reopen_after_uncertain_durability() {
        let fixture = Fixture::new();
        let path = fixture.file();
        fs::write(&path, format!("{HEADER}\n2\ta\tx\tinterrupted\t1\n")).unwrap();
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        let attempt = queue.interrupted_attempt(2, 1, "x").unwrap();
        let observations = [(&attempt, ProcessCleanup::ConfirmedEmpty)];
        assert!(matches!(
            queue.requeue_observed(&observations),
            Err(RecoveryError::Queue(QueueError::DurabilityUncertain(_)))
        ));
        assert_indexes(&queue);
        assert_eq!(queue.get(2).unwrap().state, State::Queued);
        assert!(matches!(
            queue.interrupted_attempt(2, 1, "x"),
            Err(QueueError::ReopenRequired)
        ));
        assert!(matches!(
            queue.requeue_observed(&observations),
            Err(RecoveryError::Queue(QueueError::ReopenRequired))
        ));
        drop(queue);
        let mut reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.start_batch(1).unwrap(), [(2, 2)]);
    }

    #[test]
    fn requeue_batch_preserves_visible_fifo_on_sync_failure() {
        let fixture = Fixture::new();
        let path = fixture.file();
        fs::write(
            &path,
            format!("{HEADER}\n2\ta\tx\tinterrupted\t1\n9\tb\tx\tinterrupted\t2\n"),
        )
        .unwrap();
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        assert!(matches!(
            queue.requeue_batch(&[9, 2]),
            Err(QueueError::DurabilityUncertain(_))
        ));
        assert_indexes(&queue);
        assert_eq!(
            queue.jobs(),
            parse_document(&fs::read(&path).unwrap()).unwrap()
        );
        assert!(matches!(
            queue.requeue_batch(&[]),
            Err(QueueError::ReopenRequired)
        ));
        assert!(matches!(
            queue.start_next(),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let mut reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.start_batch(2).unwrap(), [(2, 2), (9, 3)]);
    }

    #[test]
    fn post_rename_failure_during_transition_keeps_other_jobs_and_new_state() {
        let fixture = Fixture::new();
        let path = fixture.file();
        fs::write(
            &path,
            format!("{HEADER}\n2\ta\tx\tqueued\t0\n9\tb\tx\tqueued\t0\n"),
        )
        .unwrap();
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        assert!(matches!(
            queue.cancel(9),
            Err(QueueError::DurabilityUncertain(_))
        ));
        assert_indexes(&queue);
        assert_eq!(queue.get(2).unwrap().state, State::Queued);
        assert_eq!(queue.get(9).unwrap().state, State::Cancelled);
        assert_eq!(queue.next_id, 10);
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert!(matches!(queue.cancel(2), Err(QueueError::ReopenRequired)));
    }

    #[test]
    fn cancel_batch_post_rename_failure_preserves_entire_visible_batch() {
        let fixture = Fixture::new();
        let path = fixture.file();
        fs::write(
            &path,
            format!("{HEADER}\n2\ta\tx\tqueued\t0\n9\tb\tx\tinterrupted\t1\n"),
        )
        .unwrap();
        let mut queue = Queue::open_with_sync(&path, fail_sync).unwrap();
        assert!(matches!(
            queue.cancel_batch(&[9, 2, 9]),
            Err(QueueError::DurabilityUncertain(_))
        ));
        assert_indexes(&queue);
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert!(visible.iter().all(|job| job.state == State::Cancelled));
        assert_eq!(visible[1].attempts, 1);
        assert!(matches!(
            queue.cancel_batch(&[]),
            Err(QueueError::ReopenRequired)
        ));
        assert!(matches!(
            queue.cancel_batch(&[2]),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert_eq!(queue.start_next().unwrap(), None);
        assert_eq!(queue.submit("c", "x").unwrap(), 10);
    }

    #[test]
    fn start_batch_preserves_persistence_boundaries() {
        let _collision = COLLISION_FIXTURE.lock().unwrap_or_else(|e| e.into_inner());
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x")])
            .unwrap();
        let before = fs::read(&path).unwrap();
        let original = queue.jobs().to_vec();
        let mut occupied = Vec::new();
        for candidate in 0..MAX_SAVE_CANDIDATES {
            let mut temporary = path.as_os_str().to_owned();
            temporary.push(format!(".tmp-{}-{candidate}", std::process::id()));
            let temporary = PathBuf::from(temporary);
            fs::write(&temporary, b"ocupado").unwrap();
            occupied.push(temporary);
        }
        assert!(matches!(queue.start_batch(2), Err(QueueError::Io(_))));
        assert!(queue.start_batch(0).unwrap().is_empty());
        assert_eq!(queue.jobs(), original);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_indexes(&queue);
        for temporary in occupied {
            fs::remove_file(temporary).unwrap();
        }
        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.start_batch(2),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        for job in &visible[..2] {
            assert_eq!(job.state, State::Running);
            assert_eq!(job.attempts, 1);
        }
        assert_eq!(visible[2].state, State::Queued);
        assert_eq!(visible[2].attempts, 0);
        assert_indexes(&queue);
        assert!(matches!(
            queue.start_batch(0),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        for job in &queue.jobs()[..2] {
            assert_eq!(job.state, State::Interrupted);
            assert_eq!(job.attempts, 1);
        }
        assert_eq!(queue.start_batch(2).unwrap(), vec![(3, 1)]);
    }

    #[test]
    fn attempt_outcome_preserves_persistence_boundaries() {
        let _collision = COLLISION_FIXTURE.lock().unwrap_or_else(|e| e.into_inner());
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue.submit("a", "x").unwrap();
        assert_eq!(queue.start_next().unwrap(), Some(1));
        let before = fs::read(&path).unwrap();
        let original = queue.jobs().to_vec();
        let mut occupied = Vec::new();
        for candidate in 0..MAX_SAVE_CANDIDATES {
            let mut temporary = path.as_os_str().to_owned();
            temporary.push(format!(".tmp-{}-{candidate}", std::process::id()));
            let temporary = PathBuf::from(temporary);
            fs::write(&temporary, b"ocupado").unwrap();
            occupied.push(temporary);
        }
        assert!(matches!(
            queue.record_attempt_outcome(1, 1, AttemptOutcome::Succeeded),
            Err(QueueError::Io(_))
        ));
        assert_eq!(queue.jobs(), original);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_indexes(&queue);
        for temporary in occupied {
            fs::remove_file(temporary).unwrap();
        }

        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.record_attempt_outcome(1, 1, AttemptOutcome::Succeeded),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert_eq!(visible[0].state, State::Succeeded);
        assert_eq!(visible[0].attempts, 1);
        assert_indexes(&queue);
        assert!(matches!(
            queue.record_attempt_outcome(1, 0, AttemptOutcome::Failed),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let queue = Queue::open(&path).unwrap();
        assert_eq!(queue.jobs(), visible);
    }

    #[test]
    fn outcome_batch_preserves_persistence_boundaries() {
        let _collision = COLLISION_FIXTURE.lock().unwrap_or_else(|e| e.into_inner());
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x")])
            .unwrap();
        queue.start_batch(2).unwrap();
        let outcomes = [
            (2, 1, AttemptOutcome::Interrupted),
            (1, 1, AttemptOutcome::Succeeded),
        ];
        let before = fs::read(&path).unwrap();
        let original = queue.jobs().to_vec();
        let mut occupied = Vec::new();
        for candidate in 0..MAX_SAVE_CANDIDATES {
            let mut temporary = path.as_os_str().to_owned();
            temporary.push(format!(".tmp-{}-{candidate}", std::process::id()));
            let temporary = PathBuf::from(temporary);
            fs::write(&temporary, b"ocupado").unwrap();
            occupied.push(temporary);
        }
        assert!(matches!(
            queue.record_attempt_outcomes(&outcomes),
            Err(QueueError::Io(_))
        ));
        assert_eq!(queue.jobs(), original);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_indexes(&queue);
        for temporary in occupied {
            fs::remove_file(temporary).unwrap();
        }

        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.record_attempt_outcomes(&outcomes),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert_eq!(visible[0].state, State::Succeeded);
        assert_eq!(visible[1].state, State::Interrupted);
        assert_eq!(visible[2].state, State::Queued);
        assert_indexes(&queue);
        assert!(matches!(
            queue.record_attempt_outcomes(&[]),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let queue = Queue::open(&path).unwrap();
        assert_eq!(queue.jobs(), visible);
    }

    #[test]
    fn interruption_batch_preserves_state_at_both_persistence_boundaries() {
        let _collision = COLLISION_FIXTURE.lock().unwrap_or_else(|e| e.into_inner());
        let fixture = Fixture::new();
        let path = fixture.file();
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x")])
            .unwrap();
        assert_eq!(queue.start_next().unwrap(), Some(1));
        assert_eq!(queue.start_next().unwrap(), Some(2));
        let before = fs::read(&path).unwrap();
        let original = queue.jobs().to_vec();
        let mut occupied = Vec::new();
        for candidate in 0..MAX_SAVE_CANDIDATES {
            let mut temporary = path.as_os_str().to_owned();
            temporary.push(format!(".tmp-{}-{candidate}", std::process::id()));
            let temporary = PathBuf::from(temporary);
            fs::write(&temporary, b"ocupado").unwrap();
            occupied.push(temporary);
        }
        assert!(matches!(queue.interrupt(1), Err(QueueError::Io(_))));
        assert!(matches!(
            queue.interrupt_batch(&[2, 1]),
            Err(QueueError::Io(_))
        ));
        assert_eq!(queue.jobs(), original);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_indexes(&queue);
        queue.interrupt_batch(&[]).unwrap();
        for temporary in occupied {
            fs::remove_file(temporary).unwrap();
        }

        queue.sync_directory = fail_sync;
        assert!(matches!(
            queue.interrupt_batch(&[2, 1, 2]),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert_eq!(visible[0].state, State::Interrupted);
        assert_eq!(visible[1].state, State::Interrupted);
        assert_eq!(visible[0].attempts, 1);
        assert_eq!(visible[1].attempts, 1);
        assert_eq!(visible[2].state, State::Queued);
        assert_indexes(&queue);
        assert!(matches!(
            queue.interrupt(1),
            Err(QueueError::ReopenRequired)
        ));
        assert!(matches!(
            queue.interrupt_batch(&[]),
            Err(QueueError::ReopenRequired)
        ));
        drop(queue);
        let mut queue = Queue::open(&path).unwrap();
        assert_eq!(queue.jobs(), visible);
        assert_eq!(queue.start_next().unwrap(), Some(3));
    }

    #[test]
    fn failed_lock_sync_preserves_sidecar_and_releases_handle_before_recovery() {
        let fixture = Fixture::new();
        let path = fixture.file();
        let original = format!("{HEADER}\n1\ta\tx\trunning\t1\n");
        fs::write(&path, &original).unwrap();
        let mut sidecar = path.as_os_str().to_owned();
        sidecar.push(".lock");
        let sidecar = PathBuf::from(sidecar);
        // A falha ocorre antes de Queue::open poder alterar o documento.
        // Exercitar tanto a primeira inicialização como a reabertura.
        for _ in 0..2 {
            assert!(matches!(
                LockGuard::acquire_with_sync(&path, |_, _| Err(io::Error::other("fixture"))),
                Err(QueueError::Io(_))
            ));
            assert_eq!(fs::read(&sidecar).unwrap(), LOCK_MARKER);
            assert_eq!(fs::read(&path).unwrap(), original.as_bytes());
        }
        let reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.get(1).unwrap().state, State::Interrupted);
        assert_eq!(reopened.get(1).unwrap().attempts, 1);

        #[cfg(unix)]
        {
            // Um duplicado da descrição aberta reproduz deterministicamente
            // a retenção temporária do handle por um fork antes de exec.
            let retained = reopened._lock.file.try_clone().unwrap();
            assert!(matches!(Queue::open(&path), Err(QueueError::Locked)));
            drop(reopened);
            let next = Queue::open(&path).unwrap();
            assert_eq!(next.get(1).unwrap().state, State::Interrupted);
            assert_eq!(next.get(1).unwrap().attempts, 1);
            // Fechar a descrição antiga não pode libertar o novo dono.
            drop(retained);
            assert!(matches!(Queue::open(&path), Err(QueueError::Locked)));
            drop(next);
            assert!(Queue::open(&path).is_ok());
            assert_eq!(fs::read(&sidecar).unwrap(), LOCK_MARKER);
        }
    }

    #[test]
    fn post_rename_failure_during_recovery_releases_lock_and_preserves_result() {
        let fixture = Fixture::new();
        let path = fixture.file();
        {
            let mut queue = Queue::open(&path).unwrap();
            queue.submit("a", "x").unwrap();
            assert_eq!(queue.start_next().unwrap(), Some(1));
        }
        assert!(matches!(
            Queue::open_with_sync(&path, fail_sync),
            Err(QueueError::DurabilityUncertain(_))
        ));
        let visible = parse_document(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(visible[0].state, State::Interrupted);
        assert_eq!(visible[0].attempts, 1);
        let reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.jobs(), visible);
    }
}
