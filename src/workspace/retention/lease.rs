//! Exclusão entre donos do orçamento de conteúdo na mesma raiz física.
//! Não abrir um ficheiro indicado pela fila nem publicar nomes de bloqueio.
use super::{directory_id, FileId, WorkspaceError};
use std::fs::File;
use std::path::Path;

pub(super) struct Lease {
    _handle: File,
}

impl Lease {
    pub(super) fn acquire(path: &Path, expected: FileId) -> Result<Self, WorkspaceError> {
        let (lease, observed) = claim(path)?;
        if observed != expected || directory_id(path)? != expected {
            return Err(WorkspaceError::IdentityChanged);
        }
        // Não seguir, abrir ou apagar uma área deixada por outro dono.
        // A primeira admissão só é segura depois de reconciliar os restos.
        for (index, entry) in std::fs::read_dir(path)?.enumerate() {
            if index >= crate::workspace::MAX_WORKSPACE_SCAN_ENTRIES {
                return Err(WorkspaceError::TooManyEntries);
            }
            if entry?
                .file_name()
                .to_str()
                .is_some_and(crate::workspace::inventory::valid_attempt_name)
            {
                return Err(WorkspaceError::WriteUnconfirmed);
            }
        }
        if directory_id(path)? != expected {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(lease)
    }
}

#[cfg(windows)]
fn claim(path: &Path) -> Result<(Lease, FileId), WorkspaceError> {
    use std::os::windows::fs::OpenOptionsExt;
    // A segunda abertura também pede FILE_ADD_FILE. Partilhar apenas
    // leitura permite inventários sem consentir outro dono da reserva.
    const FILE_ADD_FILE: u32 = 0x0002;
    const FILE_READ_ATTRIBUTES: u32 = 0x0080;
    const FILE_SHARE_READ: u32 = 0x0001;
    const OPEN_REPARSE_POINT: u32 = 0x0020_0000;
    const BACKUP_SEMANTICS: u32 = 0x0200_0000;
    let file = File::options()
        .access_mode(FILE_ADD_FILE | FILE_READ_ATTRIBUTES)
        .share_mode(FILE_SHARE_READ)
        .custom_flags(OPEN_REPARSE_POINT | BACKUP_SEMANTICS)
        .open(path)
        .map_err(|error| match error.raw_os_error() {
            Some(32) => WorkspaceError::QuotaExceeded,
            _ => error.into(),
        })?;
    if !file.metadata()?.is_dir() {
        return Err(WorkspaceError::InvalidRoot);
    }
    let id = crate::workspace::windows_handle::object_id(&winapi_util::file::information(&file)?)?;
    Ok((Lease { _handle: file }, id))
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn claim(path: &Path) -> Result<(Lease, FileId), WorkspaceError> {
    use std::fs::TryLockError;
    use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
    const O_DIRECTORY: i32 = 0o200000;
    const O_NOFOLLOW: i32 = 0o400000;
    let file = File::options()
        .read(true)
        .custom_flags(O_DIRECTORY | O_NOFOLLOW)
        .open(path)?;
    file.try_lock().map_err(|error| match error {
        TryLockError::WouldBlock => WorkspaceError::QuotaExceeded,
        TryLockError::Error(error) => error.into(),
    })?;
    let lease = Lease { _handle: file };
    let metadata = lease._handle.metadata()?;
    Ok((lease, (metadata.dev(), metadata.ino())))
}

#[cfg(target_os = "linux")]
impl Drop for Lease {
    fn drop(&mut self) {
        // Um fork concorrente pode conservar o descritor até ao exec.
        let _ = self._handle.unlock();
    }
}

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
fn claim(_: &Path) -> Result<(Lease, FileId), WorkspaceError> {
    Err(WorkspaceError::ForbiddenEntry)
}
