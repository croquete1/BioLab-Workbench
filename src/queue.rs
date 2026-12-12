//! Fila persistente de tarefas (F02.2).
//!
//! Estados explícitos, transições fechadas, submissão idempotente por chave e gravação
//! atómica (ficheiro temporário + `rename`). Ao reabrir, tarefas que estavam `running`
//! passam a `interrupted`; nunca são retomadas nem dadas como concluídas sem decisão
//! explícita. Não executa nada: não há executor, processos nem adaptadores aqui.

use crate::validate_reference;
use std::fmt;
use std::fs;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};

pub const HEADER: &str = "biolab-queue\t1";
pub const MAX_JOBS: usize = 10_000;
pub const MAX_FILE_BYTES: u64 = 2 * 1024 * 1024;
const MAX_ATTEMPTS: u32 = 1_000;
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

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Job {
    pub id: u64,
    /// Chave de idempotência fornecida por quem submete (identificador canónico v1).
    pub key: String,
    pub adapter_id: String,
    pub state: State,
    pub attempts: u32,
}

#[derive(Debug)]
pub enum QueueError {
    InvalidKey,
    InvalidAdapter,
    /// A mesma chave já existe com outro adaptador.
    KeyConflict,
    UnknownJob,
    InvalidTransition {
        from: State,
        to: State,
    },
    Full,
    TooManyAttempts,
    Corrupt {
        line: usize,
    },
    /// Outro processo tem a fila aberta, ou ficou um bloqueio de uma sessão que terminou mal.
    Locked,
    FileTooLarge,
    Io(io::Error),
}

impl fmt::Display for QueueError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidKey => f.write_str("chave de idempotência inválida"),
            Self::InvalidAdapter => f.write_str("identificador de adaptador inválido"),
            Self::KeyConflict => f.write_str("chave já usada com outro adaptador"),
            Self::UnknownJob => f.write_str("tarefa desconhecida"),
            Self::InvalidTransition { from, to } => {
                write!(f, "transição inválida: {} → {}", from.as_str(), to.as_str())
            }
            Self::Full => f.write_str("fila cheia"),
            Self::TooManyAttempts => f.write_str("número de tentativas acima do limite"),
            Self::Corrupt { line } => write!(f, "ficheiro da fila inválido na linha {line}"),
            Self::Locked => f.write_str(
                "fila bloqueada por outro processo; se nenhum estiver ativo, remover o ficheiro .lock manualmente",
            ),
            Self::FileTooLarge => f.write_str("ficheiro da fila acima do limite"),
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

fn valid_id(value: &str) -> bool {
    validate_reference(crate::SCHEMA_VERSION, value, &"1".repeat(64)).is_ok()
}

/// Fila ligada a um ficheiro. Cada mutação é gravada antes de ser aplicada em memória.
#[derive(Debug)]
pub struct Queue {
    path: PathBuf,
    jobs: Vec<Job>,
    next_id: u64,
    _lock: LockGuard,
}

/// Bloqueio exclusivo por ficheiro `<fila>.lock`, criado com `create_new` e removido no fim.
/// Um bloqueio deixado por uma sessão terminada abruptamente não é removido automaticamente:
/// sem verificar a identidade do processo dono, retomar a fila seria arriscar duas escritas.
#[derive(Debug)]
struct LockGuard {
    path: PathBuf,
}

impl LockGuard {
    fn acquire(queue: &Path) -> Result<Self, QueueError> {
        let mut path = queue.as_os_str().to_owned();
        path.push(".lock");
        let path = PathBuf::from(path);
        match fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
        {
            Ok(mut file) => {
                // O PID é informativo para diagnóstico manual; não é usado para decidir nada.
                let written =
                    writeln!(file, "{}", std::process::id()).and_then(|_| file.sync_all());
                if let Err(error) = written {
                    let _ = fs::remove_file(&path);
                    return Err(error.into());
                }
                Ok(Self { path })
            }
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => Err(QueueError::Locked),
            Err(error) => Err(error.into()),
        }
    }
}

impl Drop for LockGuard {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}

impl Queue {
    /// Abre com bloqueio exclusivo (ou começa vazia se o ficheiro não existir) e marca
    /// `running` como `interrupted`. Em erro, o bloqueio é libertado.
    pub fn open(path: &Path) -> Result<Self, QueueError> {
        let lock = LockGuard::acquire(path)?;
        let jobs = match fs::symlink_metadata(path) {
            Ok(metadata) => {
                if !metadata.is_file() {
                    return Err(QueueError::Corrupt { line: 0 });
                }
                if metadata.len() > MAX_FILE_BYTES {
                    return Err(QueueError::FileTooLarge);
                }
                // O tamanho observado antes da abertura pode estar desatualizado.
                // Ler apenas até ao limite mais um byte, sem aceitar um prefixo truncado.
                let mut bytes = Vec::new();
                fs::File::open(path)?
                    .take(MAX_FILE_BYTES + 1)
                    .read_to_end(&mut bytes)?;
                parse_document(&bytes)?
            }
            Err(error) if error.kind() == io::ErrorKind::NotFound => Vec::new(),
            Err(error) => return Err(error.into()),
        };
        let next_id = jobs.iter().map(|job| job.id).max().unwrap_or(0) + 1;
        let mut queue = Self {
            path: path.to_owned(),
            jobs,
            next_id,
            _lock: lock,
        };
        // Recuperação: o processo anterior terminou sem registar o resultado.
        if queue.jobs.iter().any(|job| job.state == State::Running) {
            let mut recovered = queue.jobs.clone();
            for job in &mut recovered {
                if job.state == State::Running {
                    job.state = State::Interrupted;
                }
            }
            queue.commit(recovered)?;
        }
        Ok(queue)
    }

    pub fn jobs(&self) -> &[Job] {
        &self.jobs
    }

    pub fn get(&self, id: u64) -> Option<&Job> {
        self.jobs.iter().find(|job| job.id == id)
    }

    /// Submete uma tarefa; a mesma chave e adaptador devolvem a tarefa existente.
    pub fn submit(&mut self, key: &str, adapter_id: &str) -> Result<u64, QueueError> {
        if !valid_id(key) {
            return Err(QueueError::InvalidKey);
        }
        if !valid_id(adapter_id) {
            return Err(QueueError::InvalidAdapter);
        }
        if let Some(existing) = self.jobs.iter().find(|job| job.key == key) {
            return if existing.adapter_id == adapter_id {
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
        let mut jobs = self.jobs.clone();
        jobs.push(Job {
            id,
            key: key.to_owned(),
            adapter_id: adapter_id.to_owned(),
            state: State::Queued,
            attempts: 0,
        });
        self.commit(jobs)?;
        self.next_id += 1;
        Ok(id)
    }

    /// Passa a primeira tarefa `queued` (ordem de submissão) a `running`.
    pub fn start_next(&mut self) -> Result<Option<u64>, QueueError> {
        let Some(id) = self
            .jobs
            .iter()
            .find(|job| job.state == State::Queued)
            .map(|job| job.id)
        else {
            return Ok(None);
        };
        self.transition(id, State::Running)?;
        Ok(Some(id))
    }

    pub fn succeed(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Succeeded)
    }

    pub fn fail(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Failed)
    }

    pub fn cancel(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Cancelled)
    }

    /// Recoloca explicitamente uma tarefa interrompida na fila.
    pub fn requeue(&mut self, id: u64) -> Result<(), QueueError> {
        self.transition(id, State::Queued)
    }

    fn transition(&mut self, id: u64, to: State) -> Result<(), QueueError> {
        let index = self
            .jobs
            .iter()
            .position(|job| job.id == id)
            .ok_or(QueueError::UnknownJob)?;
        let from = self.jobs[index].state;
        if !from.can_become(to) {
            return Err(QueueError::InvalidTransition { from, to });
        }
        let mut jobs = self.jobs.clone();
        jobs[index].state = to;
        if to == State::Running {
            if jobs[index].attempts >= MAX_ATTEMPTS {
                return Err(QueueError::TooManyAttempts);
            }
            jobs[index].attempts += 1;
        }
        self.commit(jobs)
    }

    /// Grava primeiro; só depois substitui o estado em memória.
    fn commit(&mut self, jobs: Vec<Job>) -> Result<(), QueueError> {
        save_atomic(&self.path, &serialize(&jobs))?;
        self.jobs = jobs;
        Ok(())
    }
}

fn serialize(jobs: &[Job]) -> String {
    let mut text = String::from(HEADER);
    text.push('\n');
    for job in jobs {
        text.push_str(&format!(
            "{}\t{}\t{}\t{}\t{}\n",
            job.id,
            job.key,
            job.adapter_id,
            job.state.as_str(),
            job.attempts
        ));
    }
    text
}

fn parse_number(value: &str, max: u64) -> Option<u64> {
    crate::adapter::parse_canonical_integer(value, max)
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
    let mut keys = std::collections::HashSet::new();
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
        if !valid_id(key)
            || !valid_id(adapter_id)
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

/// Em Unix, sincroniza o diretório para que o `rename` sobreviva a uma falha de energia.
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

/// Escreve num temporário ao lado do destino, sincroniza e substitui por `rename`.
fn save_atomic(path: &Path, text: &str) -> io::Result<()> {
    path.file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "caminho sem nome"))?;
    let mut temporary = path.as_os_str().to_owned();
    temporary.push(format!(".tmp-{}", std::process::id()));
    let temporary = PathBuf::from(temporary);
    // Um temporário com o mesmo nome só pode ser resto de uma gravação anterior interrompida.
    match fs::remove_file(&temporary) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(error),
        _ => {}
    }
    let result = (|| {
        let mut file = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temporary)?;
        file.write_all(text.as_bytes())?;
        file.sync_all()?;
        drop(file);
        fs::rename(&temporary, path)?;
        sync_parent(path)
    })();
    if result.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    result
}
