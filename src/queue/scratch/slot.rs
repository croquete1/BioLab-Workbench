//! Reserva da verificação local. O único descritor fica no dono da fila.
//! Nenhum método exporta um caminho ou um handle para um produtor.
use super::SLOT_BYTES;
use crate::workspace::WorkspaceError;
use std::fs::{File, OpenOptions};
use std::io::{Read, Seek, Write};
use std::path::Path;

pub(super) struct Slot {
    file: File,
    #[cfg(windows)]
    name: String,
    reference: Box<[u8]>,
    written: usize,
    failed: bool,
}

impl Slot {
    pub(super) fn reserve(root: &Path, reference: &[u8]) -> Result<Self, WorkspaceError> {
        if reference.len() > SLOT_BYTES {
            return Err(WorkspaceError::QuotaExceeded);
        }
        #[cfg(windows)]
        let (mut file, name) = open(root)?;
        #[cfg(not(windows))]
        let mut file = open(root)?;
        // set_len sozinho pode criar um ficheiro esparso. Materializar
        // a extensão inteira antes de tornar a tentativa visível.
        const PAGE: [u8; 4096] = [0xA5; 4096];
        for _ in 0..SLOT_BYTES / PAGE.len() {
            file.write_all(&PAGE)?;
        }
        file.sync_all()?;
        check_extent(&file)?;
        file.rewind()?;
        Ok(Self {
            file,
            #[cfg(windows)]
            name,
            reference: reference.into(),
            written: 0,
            failed: false,
        })
    }

    pub(super) fn reference(&self) -> &[u8] {
        &self.reference
    }

    pub(super) fn visible_name(&self) -> Option<&str> {
        #[cfg(windows)]
        return Some(&self.name);
        #[cfg(not(windows))]
        None
    }

    pub(super) fn append(&mut self, data: &[u8]) -> Result<(), WorkspaceError> {
        if self.failed {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        // Uma entrega ambígua, parcial ou excessiva não é corrigível por
        // uma segunda escrita. Continua a ser possível desistir.
        self.failed = true;
        if data.is_empty() {
            return Err(WorkspaceError::InvalidChunk);
        }
        let end = self
            .written
            .checked_add(data.len())
            .filter(|&value| value <= self.reference.len())
            .ok_or(WorkspaceError::QuotaExceeded)?;
        if data != &self.reference[self.written..end] {
            return Err(WorkspaceError::ContentChanged);
        }
        check_extent(&self.file)?;
        self.file.write_all(data)?;
        self.written = end;
        self.failed = false;
        Ok(())
    }

    pub(super) fn verify(&mut self) -> Result<usize, WorkspaceError> {
        if self.failed || self.written != self.reference.len() {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        self.failed = true;
        self.file.sync_all()?;
        check_extent(&self.file)?;
        self.file.rewind()?;
        let mut block = [0; 4096];
        for part in self.reference.chunks(block.len()) {
            self.file.read_exact(&mut block[..part.len()])?;
            if *part != block[..part.len()] {
                return Err(WorkspaceError::ContentChanged);
            }
        }
        Ok(self.written)
    }
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn open(root: &Path) -> Result<File, WorkspaceError> {
    use std::os::unix::fs::OpenOptionsExt;
    // ABI Linux x86-64, asm-generic/fcntl.h. O_EXCL impede publicar
    // posteriormente o inode sem nome. Não cair em create + unlink.
    const O_TMPFILE: i32 = 0o20200000;
    const O_EXCL: i32 = 0o200;
    const O_NOFOLLOW: i32 = 0o400000;
    Ok(OpenOptions::new()
        .read(true)
        .write(true)
        .mode(0o600)
        .custom_flags(O_TMPFILE | O_EXCL | O_NOFOLLOW)
        .open(root)?)
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn check_extent(file: &File) -> Result<(), WorkspaceError> {
    use std::os::unix::fs::MetadataExt;
    let info = file.metadata()?;
    if !info.is_file()
        || info.nlink() != 0
        || info.len() != SLOT_BYTES as u64
        || info.blocks().checked_mul(512) != Some(SLOT_BYTES as u64)
    {
        return Err(WorkspaceError::IdentityChanged);
    }
    Ok(())
}

#[cfg(windows)]
fn open(root: &Path) -> Result<(File, String), WorkspaceError> {
    let name = format!("scratch-{}", crate::workspace::unique_suffix());
    Ok((temporary(&root.join(&name))?, name))
}

#[cfg(windows)]
pub(super) fn temporary(path: &Path) -> Result<File, WorkspaceError> {
    use std::os::windows::fs::OpenOptionsExt;
    const FILE_FLAG_DELETE_ON_CLOSE: u32 = 0x0400_0000;
    const FILE_FLAG_OPEN_REPARSE_POINT: u32 = 0x0020_0000;
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .share_mode(0)
        .custom_flags(FILE_FLAG_DELETE_ON_CLOSE | FILE_FLAG_OPEN_REPARSE_POINT)
        .open(path)?;
    Ok(file)
}

#[cfg(windows)]
fn check_extent(file: &File) -> Result<(), WorkspaceError> {
    use std::os::windows::fs::MetadataExt;
    const SPARSE_OR_COMPRESSED: u32 = 0x200 | 0x800;
    let info = file.metadata()?;
    crate::workspace::handle_id(file)?;
    if !info.is_file()
        || info.len() != SLOT_BYTES as u64
        || info.file_attributes() & SPARSE_OR_COMPRESSED != 0
    {
        return Err(WorkspaceError::IdentityChanged);
    }
    Ok(())
}

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
fn open(_: &Path) -> Result<File, WorkspaceError> {
    Err(WorkspaceError::ForbiddenEntry)
}

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
fn check_extent(_: &File) -> Result<(), WorkspaceError> {
    Err(WorkspaceError::ForbiddenEntry)
}
