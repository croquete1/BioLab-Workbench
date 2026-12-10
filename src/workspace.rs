//! Diretório temporário exclusivo por tarefa (F02.3, primeira fatia).
//!
//! Cria um diretório novo e exclusivo dentro de uma raiz indicada, valida caminhos de
//! saída por allowlist, recolhe as saídas com quotas e remove tudo no fim, em sucesso,
//! erro ou cancelamento (`Drop`). Não cria processos, não isola rede, CPU ou memória e
//! não substitui o sandboxing de processos, que continua por implementar e rever.

use std::fmt;
use std::fs;
use std::io;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const MAX_TASK_ID_LENGTH: usize = 64;
const MAX_NAME_LENGTH: usize = 64;
pub const MAX_DEPTH: usize = 4;
const CREATE_ATTEMPTS: u32 = 16;

/// Limites de recolha de saídas; não são quotas de disco do sistema operativo.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Quota {
    pub max_files: usize,
    pub max_total_bytes: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Output {
    /// Caminho relativo canónico, com `/` como separador.
    pub relative: String,
    pub bytes: u64,
}

#[derive(Debug)]
pub enum WorkspaceError {
    InvalidTaskId,
    InvalidRoot,
    InvalidOutputPath,
    /// Nome fora da allowlist, ligação simbólica, junção ou ficheiro especial.
    ForbiddenEntry,
    TooDeep,
    TooManyFiles,
    QuotaExceeded,
    Exhausted,
    Io(io::Error),
}

impl fmt::Display for WorkspaceError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidTaskId => f.write_str("identificador de tarefa inválido"),
            Self::InvalidRoot => f.write_str("raiz de temporários inválida"),
            Self::InvalidOutputPath => f.write_str("caminho de saída fora da allowlist"),
            // O nome não é citado: vem de quem escreveu no diretório e não é confiável.
            Self::ForbiddenEntry => f.write_str("entrada proibida no diretório de trabalho"),
            Self::TooDeep => f.write_str("profundidade de saídas acima do limite"),
            Self::TooManyFiles => f.write_str("número de saídas acima da quota"),
            Self::QuotaExceeded => f.write_str("tamanho total das saídas acima da quota"),
            Self::Exhausted => f.write_str("não foi possível criar um diretório exclusivo"),
            Self::Io(error) => write!(f, "erro de sistema de ficheiros: {}", error.kind()),
        }
    }
}

impl std::error::Error for WorkspaceError {}

impl From<io::Error> for WorkspaceError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

/// Mesmas regras canónicas dos identificadores de evidência v1.
fn valid_task_id(id: &str) -> bool {
    let bytes = id.as_bytes();
    let alphanumeric = |byte: &u8| byte.is_ascii_lowercase() || byte.is_ascii_digit();
    !bytes.is_empty()
        && bytes.len() <= MAX_TASK_ID_LENGTH
        && bytes.first().is_some_and(alphanumeric)
        && bytes.last().is_some_and(alphanumeric)
        && bytes.iter().all(|byte| alphanumeric(byte) || *byte == b'-')
}

/// Nome de componente permitido: minúsculas, dígitos, `.`, `_` e `-`, sem começar por `.`.
/// Exclui à partida separadores, `..`, nomes reservados com `:` e diferenças só de caixa.
fn valid_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    !bytes.is_empty()
        && bytes.len() <= MAX_NAME_LENGTH
        && bytes[0] != b'.'
        && bytes.iter().all(|byte| {
            byte.is_ascii_lowercase() || byte.is_ascii_digit() || matches!(byte, b'.' | b'_' | b'-')
        })
        && !is_windows_reserved(name)
}

fn is_windows_reserved(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or("");
    matches!(stem, "con" | "prn" | "aux" | "nul")
        || ((stem.starts_with("com") || stem.starts_with("lpt"))
            && stem.len() == 4
            && stem.as_bytes()[3].is_ascii_digit())
}

/// Valida um caminho de saída relativo, separado por `/`, e devolve os componentes.
pub fn parse_output_path(relative: &str) -> Result<Vec<&str>, WorkspaceError> {
    let parts: Vec<&str> = relative.split('/').collect();
    if parts.is_empty() || parts.len() > MAX_DEPTH || !parts.iter().all(|part| valid_name(part)) {
        return Err(WorkspaceError::InvalidOutputPath);
    }
    Ok(parts)
}

fn unique_suffix() -> String {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |elapsed| elapsed.as_nanos());
    let count = COUNTER.fetch_add(1, Ordering::Relaxed);
    // Unicidade vem de create_dir exclusivo; o sufixo só reduz colisões.
    format!("{:x}-{:x}-{:x}", std::process::id(), nanos, count)
}

/// Diretório exclusivo de uma tarefa. É removido em `finish` ou ao sair de âmbito.
#[derive(Debug)]
pub struct TaskWorkspace {
    root: PathBuf,
    path: PathBuf,
    removed: bool,
}

impl TaskWorkspace {
    /// Cria `<raiz>/<tarefa>-<sufixo>`; falha se a raiz não for um diretório real.
    pub fn create(root: &Path, task_id: &str) -> Result<Self, WorkspaceError> {
        if !valid_task_id(task_id) {
            return Err(WorkspaceError::InvalidTaskId);
        }
        let metadata = fs::symlink_metadata(root).map_err(|_| WorkspaceError::InvalidRoot)?;
        if !metadata.is_dir() || metadata.file_type().is_symlink() {
            return Err(WorkspaceError::InvalidRoot);
        }
        let root = fs::canonicalize(root).map_err(|_| WorkspaceError::InvalidRoot)?;
        for _ in 0..CREATE_ATTEMPTS {
            let path = root.join(format!("{task_id}-{}", unique_suffix()));
            match create_private_dir(&path) {
                Ok(()) => {
                    return Ok(Self {
                        root,
                        path,
                        removed: false,
                    })
                }
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(error) => return Err(error.into()),
            }
        }
        Err(WorkspaceError::Exhausted)
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Caminho absoluto para uma saída permitida; cria os diretórios intermédios.
    pub fn output_path(&self, relative: &str) -> Result<PathBuf, WorkspaceError> {
        let parts = parse_output_path(relative)?;
        let mut path = self.path.clone();
        for directory in &parts[..parts.len() - 1] {
            path.push(directory);
            match fs::symlink_metadata(&path) {
                Ok(metadata) if metadata.is_dir() && !metadata.file_type().is_symlink() => {}
                Ok(_) => return Err(WorkspaceError::ForbiddenEntry),
                Err(error) if error.kind() == io::ErrorKind::NotFound => fs::create_dir(&path)?,
                Err(error) => return Err(error.into()),
            }
        }
        path.push(parts[parts.len() - 1]);
        Ok(path)
    }

    /// Lista as saídas, sem seguir ligações; falha por inteiro em qualquer violação.
    pub fn collect_outputs(&self, quota: Quota) -> Result<Vec<Output>, WorkspaceError> {
        let mut outputs = Vec::new();
        let mut total: u64 = 0;
        self.walk(&self.path, "", 0, quota, &mut outputs, &mut total)?;
        outputs.sort_by(|a, b| a.relative.cmp(&b.relative));
        Ok(outputs)
    }

    fn walk(
        &self,
        directory: &Path,
        prefix: &str,
        depth: usize,
        quota: Quota,
        outputs: &mut Vec<Output>,
        total: &mut u64,
    ) -> Result<(), WorkspaceError> {
        for entry in fs::read_dir(directory)? {
            let entry = entry?;
            let name = entry.file_name();
            let name = name.to_str().unwrap_or("\u{fffd}");
            let relative = if prefix.is_empty() {
                name.to_owned()
            } else {
                format!("{prefix}/{name}")
            };
            if !valid_name(name) {
                return Err(WorkspaceError::ForbiddenEntry);
            }
            // symlink_metadata não segue ligações; junções Windows também não são diretórios aqui.
            let metadata = fs::symlink_metadata(entry.path())?;
            let kind = metadata.file_type();
            if kind.is_symlink() || is_reparse_point(&metadata) {
                return Err(WorkspaceError::ForbiddenEntry);
            }
            if kind.is_dir() {
                if depth + 1 >= MAX_DEPTH {
                    return Err(WorkspaceError::TooDeep);
                }
                self.walk(&entry.path(), &relative, depth + 1, quota, outputs, total)?;
            } else if kind.is_file() {
                if outputs.len() >= quota.max_files {
                    return Err(WorkspaceError::TooManyFiles);
                }
                *total = total.saturating_add(metadata.len());
                if *total > quota.max_total_bytes {
                    return Err(WorkspaceError::QuotaExceeded);
                }
                outputs.push(Output {
                    relative,
                    bytes: metadata.len(),
                });
            } else {
                return Err(WorkspaceError::ForbiddenEntry);
            }
        }
        Ok(())
    }

    /// Remove o diretório e devolve o erro, em vez de o ignorar como em `Drop`.
    pub fn finish(mut self) -> Result<(), WorkspaceError> {
        self.remove()
    }

    fn remove(&mut self) -> Result<(), WorkspaceError> {
        if self.removed {
            return Ok(());
        }
        // Só remover se ainda for um diretório real, filho direto da raiz canónica.
        if self.path.parent() != Some(self.root.as_path())
            || self
                .path
                .components()
                .any(|part| matches!(part, Component::ParentDir))
        {
            return Err(WorkspaceError::InvalidRoot);
        }
        match fs::symlink_metadata(&self.path) {
            Ok(metadata) if metadata.is_dir() && !metadata.file_type().is_symlink() => {
                // remove_dir_all da std não segue ligações simbólicas (desde Rust 1.58.1).
                fs::remove_dir_all(&self.path)?;
            }
            Ok(_) => {
                // O diretório foi substituído por outra coisa: remover só a entrada, sem a seguir.
                fs::remove_file(&self.path).or_else(|_| fs::remove_dir(&self.path))?;
            }
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error.into()),
        }
        self.removed = true;
        Ok(())
    }
}

impl Drop for TaskWorkspace {
    fn drop(&mut self) {
        // Limpeza em erro ou cancelamento; falhas não podem ser propagadas a partir de Drop.
        let _ = self.remove();
    }
}

#[cfg(unix)]
fn create_private_dir(path: &Path) -> io::Result<()> {
    use std::os::unix::fs::DirBuilderExt;
    fs::DirBuilder::new().mode(0o700).create(path)
}

#[cfg(not(unix))]
fn create_private_dir(path: &Path) -> io::Result<()> {
    fs::create_dir(path)
}

#[cfg(windows)]
fn is_reparse_point(metadata: &fs::Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
    metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
}

#[cfg(not(windows))]
fn is_reparse_point(_: &fs::Metadata) -> bool {
    false
}
