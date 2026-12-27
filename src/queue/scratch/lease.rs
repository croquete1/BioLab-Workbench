//! Exclusão entre filas com documentos diferentes e a mesma pasta.
//! O bloqueio nunca é aberto a partir de dados de uma fila.
use super::ScratchError;
#[cfg(not(windows))]
use crate::workspace::WorkspaceError;
use std::fs::File;
use std::path::Path;

pub(super) struct Lease {
    _handle: File,
}

impl Lease {
    #[cfg(windows)]
    pub(super) const NAME: &'static str = "scratch.active";

    #[cfg(windows)]
    pub(super) fn acquire(root: &Path) -> Result<Self, ScratchError> {
        let handle = super::slot::temporary(&root.join(Self::NAME))?;
        crate::workspace::handle_id(&handle)?;
        Ok(Self { _handle: handle })
    }

    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    pub(super) fn acquire(root: &Path) -> Result<Self, ScratchError> {
        use std::fs::{OpenOptions, TryLockError};
        use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
        // Em Linux o bloqueio incide no inode do diretório, mesmo por alias.
        const O_DIRECTORY: i32 = 0o200000;
        const O_NOFOLLOW: i32 = 0o400000;
        let handle = OpenOptions::new()
            .read(true)
            .custom_flags(O_DIRECTORY | O_NOFOLLOW)
            .open(root)
            .map_err(WorkspaceError::Io)?;
        match handle.try_lock() {
            Ok(()) => (),
            Err(TryLockError::WouldBlock) => return Err(crate::queue::QueueError::Locked.into()),
            Err(TryLockError::Error(e)) => return Err(WorkspaceError::Io(e).into()),
        }
        let info = handle.metadata().map_err(WorkspaceError::Io)?;
        if crate::workspace::directory_id(root)? != (info.dev(), info.ino()) {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        Ok(Self { _handle: handle })
    }

    #[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
    pub(super) fn acquire(_: &Path) -> Result<Self, ScratchError> {
        Err(WorkspaceError::ForbiddenEntry.into())
    }
}
