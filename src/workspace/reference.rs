//! Manter uma identidade viva não confere a guarda da área. Não ler marcadores
//! nem tomar um bloqueio enquanto o operador revê a proposta.
use super::{inventory::FileId, is_real_dir, WorkspaceError};
use std::fs::File;
use std::io;
use std::path::Path;

pub(crate) struct ObjectReference {
    _handle: File,
}

impl ObjectReference {
    pub(crate) fn directory(path: &Path, expected: FileId) -> Result<Self, WorkspaceError> {
        let handle = attributes(path)?;
        let metadata = handle.metadata()?;
        if !is_real_dir(&metadata) || directory_handle_id(&handle, &metadata)? != expected {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(Self { _handle: handle })
    }

    #[cfg(target_os = "linux")]
    pub(super) fn marker(path: &Path, expected: FileId) -> Result<Self, WorkspaceError> {
        let handle = attributes(path)?;
        if !handle.metadata()?.is_file() || super::handle_id(&handle)? != expected {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(Self { _handle: handle })
    }
}

#[cfg(windows)]
fn attributes(path: &Path) -> io::Result<File> {
    super::windows_handle::open_attributes(path)
}

#[cfg(target_os = "linux")]
fn attributes(path: &Path) -> io::Result<File> {
    use std::os::unix::fs::OpenOptionsExt;
    // O_PATH permite fstat mas não leitura de dados. O_NOFOLLOW conserva
    // o próprio objeto final para recusar uma ligação pela sua natureza.
    const O_PATH: i32 = 0o10000000;
    const O_NOFOLLOW: i32 = 0o400000;
    File::options()
        .read(true)
        .custom_flags(O_PATH | O_NOFOLLOW)
        .open(path)
}

#[cfg(all(unix, not(target_os = "linux")))]
fn attributes(path: &Path) -> io::Result<File> {
    // Noutros Unix usa-se apenas para a pasta já verificada, nunca para um marcador.
    File::open(path)
}

#[cfg(unix)]
fn directory_handle_id(_: &File, metadata: &std::fs::Metadata) -> io::Result<FileId> {
    use std::os::unix::fs::MetadataExt;
    Ok((metadata.dev(), metadata.ino()))
}

#[cfg(windows)]
fn directory_handle_id(handle: &File, _: &std::fs::Metadata) -> io::Result<FileId> {
    let info = winapi_util::file::information(handle)?;
    super::windows_handle::object_id(&info)
}
