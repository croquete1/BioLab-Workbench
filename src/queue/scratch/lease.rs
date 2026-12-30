//! Exclusão entre filas com documentos diferentes e a mesma pasta.
//! O bloqueio nunca é aberto a partir de dados de uma fila.
use super::ScratchError;
#[cfg(target_os = "linux")]
use crate::queue::LockGuard;
#[cfg(not(windows))]
use crate::workspace::WorkspaceError;
#[cfg(any(not(target_os = "linux"), test))]
use std::fs::File;
use std::path::Path;

pub(in crate::queue) struct Lease {
    #[cfg(target_os = "linux")]
    _guard: LockGuard,
    #[cfg(not(target_os = "linux"))]
    _handle: File,
}

impl Lease {
    #[cfg(all(test, target_os = "linux"))]
    pub(super) fn fork_reference(&self) -> File {
        self._guard.file.try_clone().unwrap()
    }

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
        use std::fs::OpenOptions;
        use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
        // Em Linux o bloqueio incide no inode do diretório, mesmo por alias.
        const O_DIRECTORY: i32 = 0o200000;
        const O_NOFOLLOW: i32 = 0o400000;
        let handle = OpenOptions::new()
            .read(true)
            .custom_flags(O_DIRECTORY | O_NOFOLLOW)
            .open(root)
            .map_err(WorkspaceError::Io)?;
        // Partilhar o protocolo de libertação explícita do bloqueio da fila.
        // Um fork pode manter uma referência ao diretório até exec.
        LockGuard::try_exclusive(&handle)?;
        let guard = LockGuard {
            file: handle.into(),
            initializing: false,
        };
        let info = guard.file.metadata().map_err(WorkspaceError::Io)?;
        if crate::workspace::directory_id(root)? != (info.dev(), info.ino()) {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        Ok(Self { _guard: guard })
    }

    #[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
    pub(super) fn acquire(_: &Path) -> Result<Self, ScratchError> {
        Err(WorkspaceError::ForbiddenEntry.into())
    }
}
