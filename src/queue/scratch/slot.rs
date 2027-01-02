//! Reserva da verificação local. O único descritor fica no dono da fila.
//! Nenhum método exporta um caminho ou um handle para um produtor.
use super::{budget::Charge, FileId, SLOT_BYTES};
use crate::workspace::WorkspaceError;
use std::fs::{File, OpenOptions};
use std::io::{Read, Seek, Write};
use std::path::Path;

const FILL: u8 = 0xA5;
const PAGE: [u8; 4096] = [FILL; 4096];
const _: () = assert!(SLOT_BYTES.is_multiple_of(PAGE.len()));

pub(super) struct Slot {
    file: File,
    // Rust fecha o ficheiro antes de devolver a parcela.
    _charge: Charge,
    original: FileId,
    #[cfg(windows)]
    name: String,
    reference: Box<[u8]>,
    written: usize,
    failed: bool,
}

impl Slot {
    pub(super) fn reserve(
        root: &Path,
        parent: FileId,
        reference: &[u8],
        charge: Charge,
    ) -> Result<Self, WorkspaceError> {
        if !crate::queue::publication_budget::root::directory(root) {
            return Err(WorkspaceError::InvalidRoot);
        }
        if reference.len() > SLOT_BYTES {
            return Err(WorkspaceError::QuotaExceeded);
        }
        if crate::workspace::directory_id(root)? != parent {
            return Err(WorkspaceError::IdentityChanged);
        }
        #[cfg(windows)]
        let (mut file, name) = open(root)?;
        #[cfg(not(windows))]
        let mut file = open(root)?;
        // Recusar um objeto fora do volume da abertura antes de o ampliar.
        let original = check_extent(&file, 0)?;
        if original.0 != parent.0
            || original.1 == 0
            || original == parent
            || crate::workspace::directory_id(root)? != parent
        {
            return Err(WorkspaceError::IdentityChanged);
        }
        // Em NTFS o crescimento em blocos de 4 KiB chegou a reservar
        // 128 KiB para 64 KiB. Fixar primeiro o fim e materializar todos
        // os bytes, pois set_len sozinho pode criar um ficheiro esparso.
        static INITIAL: [u8; SLOT_BYTES] = [FILL; SLOT_BYTES];
        biolab_native_quota::prepare(&file, SLOT_BYTES)?;
        file.set_len(SLOT_BYTES as u64)?;
        if check_extent(&file, SLOT_BYTES as u64)? != original
            || crate::workspace::directory_id(root)? != parent
        {
            return Err(WorkspaceError::IdentityChanged);
        }
        file.rewind()?;
        file.write_all(&INITIAL)?;
        file.sync_all()?;
        if check_extent(&file, SLOT_BYTES as u64)? != original
            || crate::workspace::directory_id(root)? != parent
        {
            return Err(WorkspaceError::IdentityChanged);
        }
        file.rewind()?;
        Ok(Self {
            file,
            original,
            _charge: charge,
            #[cfg(windows)]
            name,
            reference: reference.into(),
            written: 0,
            failed: false,
        })
    }

    pub(super) fn identity(&self) -> Result<FileId, WorkspaceError> {
        if check_extent(&self.file, SLOT_BYTES as u64)? != self.original {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(self.original)
    }

    fn check_position(&mut self, expected: usize) -> Result<(), WorkspaceError> {
        if self.file.stream_position()? != expected as u64 {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        Ok(())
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
        self.check_position(self.written)?;
        self.identity()?;
        self.file.write_all(data)?;
        self.check_position(end)?;
        self.identity()?;
        self.written = end;
        self.failed = false;
        Ok(())
    }

    pub(super) fn verify(&mut self) -> Result<usize, WorkspaceError> {
        if self.failed || self.written != self.reference.len() {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        self.failed = true;
        self.check_position(self.written)?;
        self.file.sync_all()?;
        self.identity()?;
        self.file.rewind()?;
        // A reserva é física mesmo para uma entrega vazia. Os bytes não
        // usados devem manter o padrão de criação até à confirmação.
        let mut expected = self.reference.as_ref();
        let mut block = [0; PAGE.len()];
        for _ in 0..SLOT_BYTES / PAGE.len() {
            self.file.read_exact(&mut block)?;
            let (part, rest) = expected.split_at(expected.len().min(PAGE.len()));
            if *part != block[..part.len()] || block[part.len()..] != PAGE[part.len()..] {
                return Err(WorkspaceError::ContentChanged);
            }
            expected = rest;
        }
        self.identity()?;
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
fn check_extent(file: &File, bytes: u64) -> Result<FileId, WorkspaceError> {
    use std::os::unix::fs::MetadataExt;
    let info = file.metadata()?;
    if !info.is_file()
        || info.nlink() != 0
        || info.len() != bytes
        || info.blocks().checked_mul(512) != Some(bytes)
    {
        return Err(WorkspaceError::IdentityChanged);
    }
    Ok((info.dev(), info.ino()))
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
fn check_extent(file: &File, bytes: u64) -> Result<FileId, WorkspaceError> {
    use std::os::windows::fs::MetadataExt;
    const SPARSE_OR_COMPRESSED: u32 = 0x200 | 0x800;
    let info = file.metadata()?;
    if !info.is_file()
        || info.len() != bytes
        || info.file_attributes() & (SPARSE_OR_COMPRESSED | 0x400) != 0
        || biolab_native_quota::allocation(file, bytes)? != bytes
    {
        return Err(WorkspaceError::IdentityChanged);
    }
    crate::workspace::handle_id(file)
}

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
fn open(_: &Path) -> Result<File, WorkspaceError> {
    Err(WorkspaceError::ForbiddenEntry)
}

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
fn check_extent(_: &File, _: u64) -> Result<FileId, WorkspaceError> {
    Err(WorkspaceError::ForbiddenEntry)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::queue::scratch::{Finish, ScratchError, ScratchQueue};
    use crate::queue::{ProcessCleanup, QueueError, State};
    use crate::workspace::TaskWorkspace;
    use std::fs;
    use std::io::SeekFrom;

    #[test]
    fn reservations_require_the_original_volume_directory_and_distinct_objects() {
        let home = TaskWorkspace::create(&std::env::temp_dir(), "scratch-identity").unwrap();
        let root = home.path().join("slots");
        fs::create_dir(&root).unwrap();
        let id = crate::workspace::directory_id(&root).unwrap();
        for wrong in [(id.0 ^ 1, id.1), (id.0, id.1 ^ 1)] {
            assert!(matches!(
                Slot::reserve(&root, wrong, b"a", Charge::acquire(1).unwrap()),
                Err(WorkspaceError::IdentityChanged)
            ));
            assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        }
        {
            let mut first = Slot::reserve(&root, id, b"a", Charge::acquire(1).unwrap()).unwrap();
            let mut second = Slot::reserve(&root, id, b"a", Charge::acquire(1).unwrap()).unwrap();
            let check =
                |slots: [&Slot; 2]| super::super::check_directory(&root, false, slots.into_iter());
            check([&first, &second]).unwrap();
            first.append(b"a").unwrap();
            second.append(b"a").unwrap();
            assert_eq!(first.verify().unwrap(), 1);
            assert_eq!(second.verify().unwrap(), 1);
            assert!(matches!(
                check([&first, &first]),
                Err(ScratchError::AllocationUnconfirmed)
            ));
            std::mem::swap(&mut first.file, &mut second.file);
            assert!(matches!(
                check([&first, &second]),
                Err(ScratchError::Storage(WorkspaceError::IdentityChanged))
            ));
        }
        {
            let mut first = Slot::reserve(&root, id, b"a", Charge::acquire(1).unwrap()).unwrap();
            let mut second = Slot::reserve(&root, id, b"b", Charge::acquire(1).unwrap()).unwrap();
            std::mem::swap(&mut first.file, &mut second.file);
            assert!(matches!(
                first.append(b"a"),
                Err(WorkspaceError::IdentityChanged)
            ));
            std::mem::swap(&mut first.file, &mut second.file);
            assert!(matches!(
                first.append(b"a"),
                Err(WorkspaceError::WriteUnconfirmed)
            ));
            assert_eq!(second.file.stream_position().unwrap(), 0);
            let mut byte = [0];
            second.file.read_exact(&mut byte).unwrap();
            assert_eq!(byte, [FILL]);
        }
        fs::remove_dir(&root).unwrap();
    }

    #[test]
    fn a_shorter_neighbour_blocks_every_delivery_until_reopening() {
        let home = TaskWorkspace::create(&std::env::temp_dir(), "scratch-neighbour").unwrap();
        let path = home.path().join("queue");
        let root = home.path().join("slots");
        fs::create_dir(&root).unwrap();
        let mut store = ScratchQueue::create(&path, &root).unwrap();
        store.submit(&["running", "lost", "queued"]).unwrap();
        // Simular uma divergência na reserva após o controlo inicial da fila.
        let original = store.root_id;
        let queued = fs::read(&path).unwrap();
        store.root_id.1 ^= 1;
        assert!(matches!(
            store.start(&[(1, b"a")]),
            Err(ScratchError::Storage(WorkspaceError::IdentityChanged))
        ));
        store.root_id = original;
        assert!(matches!(
            store.start(&[(1, b"a")]),
            Err(ScratchError::Queue(QueueError::ReopenRequired))
        ));
        assert_eq!(store.reserved_bytes(), 0);
        assert_eq!(fs::read(&path).unwrap(), queued);
        drop(store);
        let mut store = ScratchQueue::open(&path, &root).unwrap();
        let items = store.start(&[(1, b"a"), (2, b"b")]).unwrap();
        let before = fs::read(&path).unwrap();
        let shortened = &store.slots[&2].file;
        shortened.set_len(SLOT_BYTES as u64 - 1).unwrap();
        shortened.sync_all().unwrap();
        assert!(matches!(
            store.append(&items[0], b"a"),
            Err(ScratchError::Storage(WorkspaceError::IdentityChanged))
        ));
        assert_eq!(store.slots[&1].written, 0);
        assert!(matches!(
            store.start(&[(3, b"c")]),
            Err(ScratchError::Queue(QueueError::ReopenRequired))
        ));
        assert_eq!(fs::read(&path).unwrap(), before);
        drop(store);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        let reopened = ScratchQueue::open(&path, &root).unwrap();
        assert_eq!(
            reopened.jobs().iter().map(|j| j.state).collect::<Vec<_>>(),
            [State::Interrupted, State::Interrupted, State::Queued]
        );
    }

    #[test]
    fn exact_delivery_also_requires_an_intact_unused_tail_and_position() {
        let home = TaskWorkspace::create(&std::env::temp_dir(), "scratch-tail").unwrap();
        let path = home.path().join("queue");
        let root = home.path().join("slots");
        fs::create_dir(&root).unwrap();
        let mut store = ScratchQueue::create(&path, &root).unwrap();
        store.submit(&["one", "two", "three", "four"]).unwrap();
        let block = [0x73; 4097];
        let items = store
            .start(&[(1, b"x"), (2, &block), (3, b""), (4, b"z")])
            .unwrap();
        let empty = ProcessCleanup::ConfirmedEmpty;
        for (index, reference) in [b"x".as_slice(), &block, b""].iter().enumerate() {
            if !reference.is_empty() {
                store.append(&items[index], reference).unwrap();
            }
            let file = &mut store.slots.get_mut(&(index as u64 + 1)).unwrap().file;
            file.seek(SeekFrom::End(-1)).unwrap();
            file.write_all(&[0x5C]).unwrap();
            file.seek(SeekFrom::Start(reference.len() as u64)).unwrap();
            let before = fs::read(&path).unwrap();
            assert!(matches!(
                store.finish(&items[index], Finish::Verify, empty),
                Err(ScratchError::Storage(WorkspaceError::ContentChanged))
            ));
            assert_eq!(fs::read(&path).unwrap(), before);
            assert!(store.finish(&items[index], Finish::Verify, empty).is_err());
            store.finish(&items[index], Finish::Failed, empty).unwrap();
        }
        let file = &mut store.slots.get_mut(&4).unwrap().file;
        file.seek(SeekFrom::End(0)).unwrap();
        assert!(store.append(&items[3], b"z").is_err());
        assert_eq!(
            store.slots[&4].file.metadata().unwrap().len(),
            SLOT_BYTES as u64
        );
        store.finish(&items[3], Finish::Cancelled, empty).unwrap();
        assert_eq!(store.reserved_bytes(), 0);
    }
}
