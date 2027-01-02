//! Persistência da fila local. O bloqueio coordena os escritores cooperantes.
//! A verificação do ficheiro deteta alterações observáveis entre operações.
//! A pasta e os antecessores continuam a exigir proteção contra corridas.

mod checkpoint;
mod replacement;
pub(super) use replacement::replace_file;
use replacement::InitialDocument;
mod simple;
use super::scratch::{Kind, Lease, ScratchDirectory, ScratchError};
pub use simple::ReopeningReview;
use simple::SimpleFile;
pub(super) mod snapshot;
use checkpoint::{Checkpoint, Image};

use super::{
    parse_document, serialize, sync_parent, Job, LockGuard, MarkerMode, Queue, QueueError,
    TrackedSnapshot, Tracking, HEADER, LOCK_MARKER, MAX_FILE_BYTES, MAX_TRACKED_BYTES,
};
use crate::workspace::inventory::FileId;
use crate::workspace::{
    create_exclusive, directory_id, file_id, handle_id, is_real_file, ObjectReference,
};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::Path;

pub(super) enum OpenMode {
    Legacy,
    Create(FileId),
    CreateScratch(FileId, Kind),
    Existing,
    /// Abertura interna sem interrupção implícita e sem criar um sidecar.
    Preview,
    Record,
}

#[derive(Debug)]
pub(super) enum Storage {
    Simple(SimpleFile),
    Tracked(TrackedFile),
}

impl Storage {
    pub(super) fn tracked(&self) -> Option<&TrackedFile> {
        match self {
            Self::Simple(_) => None,
            Self::Tracked(file) => Some(file),
        }
    }

    pub(super) fn publish(
        &mut self,
        path: &Path,
        lock: &LockGuard,
        text: &str,
        replacement: Option<Tracking>,
    ) -> Result<(), QueueError> {
        match self {
            Self::Simple(file) if replacement.is_none() => file.publish(path, lock, text),
            Self::Simple(_) => Err(QueueError::BindingMismatch),
            Self::Tracked(file) => file.publish(path, lock, text, replacement),
        }
    }
}

pub(super) struct TrackedFile {
    origin: Origin,
    // Um descritor mantém o ID reservado enquanto esta imagem for a referência.
    original: File,
    data: Tracking,
    layout: Layout,
    // Imagem canónica desta abertura, no máximo 4 MiB. As entregas por
    // blocos não precisam de voltar a formatar até 10 000 tarefas.
    expected: Box<[u8]>,
}

impl std::fmt::Debug for TrackedFile {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("TrackedFile")
            .field("bytes", &self.expected.len())
            .finish_non_exhaustive()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Origin {
    pub(super) site: StorageSite,
    file: FileId,
}

/// O instante da revisão conserva os objetos mas não o bloqueio exclusivo.
pub(super) struct ReviewStorage {
    _document: ObjectReference,
    _marker: ObjectReference,
    _parent: ObjectReference,
}

impl Origin {
    /// Sentido único. Um registo histórico nunca constrói uma origem de escrita.
    pub(super) fn observed_ids(self) -> [FileId; 3] {
        [self.site.parent, self.site.lock, self.file]
    }
}

// O documento é substituído a cada gravação. A pasta e o bloqueio têm
// de continuar os mesmos enquanto houver guardas em custódia.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct StorageSite {
    parent: FileId,
    lock: FileId,
}

// Conservar os originais conferidos no sinal de prontidão. Uma revisão
// posterior não pode atribuir a saída a outra imagem com os mesmos IDs.
pub(super) struct RunningPublication {
    file: FileId,
    _original: File,
    bytes: Vec<u8>,
    record: Checkpoint,
}

impl RunningPublication {
    pub(super) fn same_as(&self, other: &Self) -> bool {
        self.file == other.file
            && self.bytes == other.bytes
            && self.record.same_publication(&other.record)
    }

    pub(super) fn jobs(&self) -> Result<Vec<Job>, QueueError> {
        Ok(snapshot::Document::parse(&self.bytes)?.jobs)
    }

    pub(super) fn matches(&self, origin: Origin) -> bool {
        self.file == origin.file
    }

    pub(super) fn check(
        &self,
        path: &Path,
        review: &snapshot::ScratchReopeningReview,
    ) -> Result<(), QueueError> {
        review.check_pair(path, self.file, &self.bytes, &self.record)
    }
}

// Uma fila copiada para uma saída não pode ser interrompida ao abrir.
// Conferir também antecessores resolvidos, inclusive através de um alias.
pub(super) fn storage_parent(path: &Path, root: FileId) -> Result<FileId, QueueError> {
    let parent = path.parent().ok_or(QueueError::DocumentChanged)?;
    let expected = directory_id(parent).map_err(|_| QueueError::DocumentChanged)?;
    let canonical = fs::canonicalize(parent)?;
    for ancestor in canonical.ancestors() {
        let id = directory_id(ancestor).map_err(|_| QueueError::DocumentChanged)?;
        if id == root {
            return Err(QueueError::StorageInsideAreas);
        }
        if ancestor == canonical && id != expected {
            return Err(QueueError::DocumentChanged);
        }
    }
    Ok(expected)
}

impl StorageSite {
    pub(super) fn retain_parent(&self, path: &Path) -> Result<ObjectReference, QueueError> {
        let parent = path.parent().ok_or(QueueError::DocumentChanged)?;
        ObjectReference::directory(parent, self.parent).map_err(|_| QueueError::DocumentChanged)
    }

    /// Leitura limitada enquanto o dono conserva o bloqueio. Uma transição
    /// pendente não é suficiente. Nunca liquidar a publicação neste percurso.
    pub(super) fn observe_running(
        &self,
        path: &Path,
        root: FileId,
        kind: &Kind,
        expected: &Job,
    ) -> Result<RunningPublication, QueueError> {
        let stable = || -> Result<(), QueueError> {
            kind.verify_layout(root)
                .map_err(|_| QueueError::BindingMismatch)?;
            if storage_parent(path, root)? != self.parent
                || checked_path(&LockGuard::path(path))? != self.lock
            {
                return Err(QueueError::BindingMismatch);
            }
            Ok(())
        };
        stable()?;
        let (file, original, bytes) = read_opened(path, MAX_TRACKED_BYTES)?;
        let document = snapshot::Document::parse(&bytes)?;
        if document.header != scratch_header(root, *self, kind).as_bytes()
            || expected.state != super::State::Running
            || !document.jobs.contains(expected)
        {
            return Err(QueueError::BindingMismatch);
        }
        let record = Checkpoint::open(path, Image { file, data: &bytes })?;
        if record.pending {
            return Err(QueueError::DocumentChanged);
        }
        verify_bytes(path, file, &bytes, MAX_TRACKED_BYTES)?;
        record.verify(path)?;
        stable()?;
        Ok(RunningPublication {
            file,
            _original: original,
            bytes,
            record,
        })
    }

    fn capture(path: &Path, root: FileId, lock: &LockGuard) -> Result<Self, QueueError> {
        Ok(Self {
            parent: storage_parent(path, root)?,
            lock: lock.checked_id(path)?,
        })
    }

    fn initialize(
        self,
        path: &Path,
        root: FileId,
        lock: &LockGuard,
        scratch: Option<Kind>,
        bytes: &[u8],
    ) -> Result<(Origin, File, Layout), QueueError> {
        self.verify(path, root, lock)?;
        let document = InitialDocument::stage(path, bytes)?;
        let (original, layout) = if let Some(kind) = scratch {
            let image = Image {
                file: document.id(),
                data: bytes,
            };
            let verify_site = || {
                self.verify(path, root, lock)?;
                kind.verify_layout(root)
                    .map_err(|_| QueueError::BindingMismatch)
            };
            // Preparar ambos os ficheiros antes de publicar o registo. Uma
            // queda entre os dois nomes nunca deixa uma fila sem registo.
            let record = Checkpoint::create(path, image, || {
                verify_site()?;
                document.check().map(drop)
            })?;
            let published = verify_site()
                .and_then(|()| record.verify(path))
                .and_then(|()| document.publish())
                .map_err(uncertain)?;
            (published, Layout::Scratch(record, kind))
        } else {
            self.verify(path, root, lock)?;
            checkpoint::require_non_scratch(path)?;
            (document.publish()?, Layout::Areas)
        };
        let (file, original) = original;
        Ok((Origin { site: self, file }, original, layout))
    }

    fn verify(&self, path: &Path, root: FileId, lock: &LockGuard) -> Result<(), QueueError> {
        if storage_parent(path, root)? != self.parent {
            return Err(QueueError::DocumentChanged);
        }
        if lock.checked_id(path)? != self.lock {
            return Err(QueueError::LockNeedsReview);
        }
        Ok(())
    }
}

impl OpenMode {
    pub(super) fn lock(&self, path: &Path) -> Result<LockGuard, QueueError> {
        if !matches!(self, Self::CreateScratch(..)) {
            checkpoint::require_non_scratch(path)?;
        }
        match self {
            Self::Legacy => simple::legacy_lock(path),
            Self::Create(root) | Self::CreateScratch(root, _) => {
                storage_parent(path, *root)?;
                if matches!(self, Self::CreateScratch(..)) {
                    checkpoint::require_absent(path)?;
                }
                require_new_document(path)?;
                LockGuard::fresh(path)
            }
            Self::Existing | Self::Preview | Self::Record => {
                let guard = LockGuard::existing(path, !matches!(self, Self::Preview))?;
                if matches!(self, Self::Existing) {
                    guard.sync_existing(path)?;
                }
                Ok(guard)
            }
        }
    }

    pub(super) fn load(
        self,
        path: &Path,
        lock: &mut LockGuard,
    ) -> Result<(Vec<Job>, Storage), QueueError> {
        match self {
            Self::Legacy => {
                SimpleFile::load(path, lock, true).map(|(jobs, file)| (jobs, Storage::Simple(file)))
            }
            Self::Create(root) | Self::CreateScratch(root, _) => {
                let scratch = if let Self::CreateScratch(_, kind) = self {
                    Some(kind)
                } else {
                    None
                };
                let data = Tracking {
                    root,
                    areas: BTreeMap::new(),
                };
                let site = StorageSite::capture(path, root, lock)?;
                let initial = if let Some(kind) = &scratch {
                    format!("{}{HEADER}\n", scratch_header(root, site, kind))
                } else {
                    data.encode(&format!("{HEADER}\n"))?
                };
                let (origin, original, layout) =
                    site.initialize(path, root, lock, scratch, initial.as_bytes())?;
                let tracked = TrackedFile {
                    origin,
                    original,
                    data,
                    layout,
                    expected: initial.into_bytes().into_boxed_slice(),
                };
                sync_parent(path).map_err(QueueError::DurabilityUncertain)?;
                tracked.verify(path, lock).map_err(uncertain)?;
                lock.finish_initialization(path).map_err(uncertain)?;
                tracked.verify(path, lock).map_err(uncertain)?;
                Ok((Vec::new(), Storage::Tracked(tracked)))
            }
            Self::Existing | Self::Preview | Self::Record => {
                let (source, original, bytes) = read_opened(path, MAX_TRACKED_BYTES)?;
                let snapshot = TrackedSnapshot::parse(&bytes)?;
                let site = StorageSite::capture(path, snapshot.tracking.root, lock)?;
                let origin = Origin { site, file: source };
                let tracked = TrackedFile {
                    origin,
                    original,
                    data: snapshot.tracking,
                    layout: Layout::Areas,
                    expected: bytes.into_boxed_slice(),
                };
                tracked.check_projection(&snapshot.jobs)?;
                tracked.verify(path, lock)?;
                Ok((snapshot.jobs, Storage::Tracked(tracked)))
            }
        }
    }
}

/// Diagnóstico com o bloqueio existente. Não abre áreas, cria ficheiros
/// ou converte tarefas em curso em interrupções.
pub fn inspect_tracked_bindings(
    path: &Path,
    root: &Path,
) -> Result<super::BindingReview, QueueError> {
    let path = Queue::resolve_storage_path(path)?;
    let root_id = directory_id(root).map_err(|_| QueueError::BindingMismatch)?;
    let lock = OpenMode::Preview.lock(&path)?;
    let site = StorageSite::capture(&path, root_id, &lock)?;
    let (file, _original, bytes) = read_opened(&path, MAX_TRACKED_BYTES)?;
    let ids = Origin { site, file }.observed_ids();
    let review = super::tracked::binding_review(&bytes, Some((root_id, ids)))?;
    verify_bytes(&path, file, &bytes, MAX_TRACKED_BYTES)?;
    checkpoint::require_non_scratch(&path)?;
    site.verify(&path, root_id, &lock)?;
    if directory_id(root).ok() != Some(root_id) {
        return Err(QueueError::BindingMismatch);
    }
    Ok(review)
}

fn identity(file: &File) -> Result<FileId, QueueError> {
    handle_id(file).map_err(|_| QueueError::DocumentChanged)
}

fn checked_path(path: &Path) -> Result<FileId, QueueError> {
    checked_bounded_path(path, MAX_TRACKED_BYTES)
}

pub(super) fn checked_bounded_path(path: &Path, limit: usize) -> Result<FileId, QueueError> {
    let metadata = fs::symlink_metadata(path)?;
    if !is_real_file(path, &metadata) {
        return Err(QueueError::DocumentChanged);
    }
    if metadata.len() > limit as u64 {
        return Err(QueueError::FileTooLarge);
    }
    Ok(file_id(path, &metadata)?)
}

impl LockGuard {
    fn fresh(queue: &Path) -> Result<Self, QueueError> {
        let guard =
            Self::create_marker(&Self::path(queue), true)?.ok_or(QueueError::LockNeedsReview)?;
        guard.sync_existing(queue)?;
        Ok(guard)
    }

    fn finish_initialization(&mut self, queue: &Path) -> Result<(), QueueError> {
        if !crate::queue::publication_budget::root::file(queue) {
            return Err(QueueError::PublicationCapacity);
        }
        use std::io::{Seek, Write};
        if !self.initializing {
            return Err(QueueError::LockNeedsReview);
        }
        #[cfg(test)]
        checkpoint::boundary(checkpoint::Creation::Visible);
        let original = self.checked_id(queue)?;
        let mut file = self.file.as_ref();
        file.rewind()?;
        file.write_all(LOCK_MARKER)?;
        self.initializing = false;
        self.sync_existing(queue)?;
        if self.checked_id(queue)? != original {
            return Err(QueueError::LockNeedsReview);
        }
        Ok(())
    }

    // Um diagnóstico ou uma desistência não podem criar o sidecar em falta.
    pub(super) fn existing(queue: &Path, write: bool) -> Result<Self, QueueError> {
        if write && !crate::queue::publication_budget::root::file(queue) {
            return Err(QueueError::PublicationCapacity);
        }
        let path = Self::path(queue);
        let expected = checked_path(&path).map_err(|_| QueueError::LockNeedsReview)?;
        let file = open_local_file(&path, write)?;
        if identity(&file).ok() != Some(expected) {
            return Err(QueueError::LockNeedsReview);
        }
        let guard = Self::validate(file, MarkerMode::Existing)?;
        if guard.checked_id(queue)? != expected {
            return Err(QueueError::LockNeedsReview);
        }
        Ok(guard)
    }

    pub(super) fn sync_existing(&self, queue: &Path) -> Result<(), QueueError> {
        self.file.sync_all()?;
        sync_parent(&Self::path(queue))?;
        Ok(())
    }

    pub(super) fn checked_id(&self, queue: &Path) -> Result<FileId, QueueError> {
        let current = checked_path(&Self::path(queue)).map_err(|_| QueueError::LockNeedsReview)?;
        if identity(&self.file).map_err(|_| QueueError::LockNeedsReview)? != current
            || self.file.metadata()?.len() != LOCK_MARKER.len() as u64
            || !self.has_marker()
        {
            return Err(QueueError::LockNeedsReview);
        }
        Ok(current)
    }

    // O descritor já está bloqueado. Reler nele evita abrir outro ficheiro
    // pelo mesmo nome e não depende da posição deixada pela inicialização.
    fn has_marker(&self) -> bool {
        let mut bytes = [0; LOCK_MARKER.len()];
        #[cfg(unix)]
        let read = std::os::unix::fs::FileExt::read_at(self.file.as_ref(), &mut bytes, 0);
        #[cfg(windows)]
        let read = std::os::windows::fs::FileExt::seek_read(self.file.as_ref(), &mut bytes, 0);
        read.is_ok_and(|n| n == bytes.len() && bytes == self.marker())
    }
}

// Recusar ligações no componente final e evitar bloquear numa FIFO
// entre a inspeção do nome e a confirmação da identidade do descritor.
fn open_local_file(path: &Path, write: bool) -> io::Result<File> {
    let mut options = fs::OpenOptions::new();
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(0o400000 | 0o4000); // O_NOFOLLOW | O_NONBLOCK
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        options.custom_flags(0x0020_0000); // FILE_FLAG_OPEN_REPARSE_POINT
    }
    options.read(true).write(write).open(path)
}

fn open_tracked_file(path: &Path, limit: usize) -> Result<(FileId, File), QueueError> {
    let source = checked_bounded_path(path, limit)?;
    let file = open_local_file(path, false)?;
    if identity(&file)? != source {
        return Err(QueueError::DocumentChanged);
    }
    Ok((source, file))
}

fn require_new_document(path: &Path) -> Result<(), QueueError> {
    match fs::symlink_metadata(path) {
        Ok(_) => Err(QueueError::DocumentChanged),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

fn parent_id(path: &Path) -> Result<FileId, QueueError> {
    let parent = path.parent().ok_or(QueueError::DocumentChanged)?;
    directory_id(parent).map_err(|_| QueueError::DocumentChanged)
}

pub(super) fn read_bounded_file(
    path: &Path,
    limit: usize,
) -> Result<(FileId, Vec<u8>), QueueError> {
    let (source, _, bytes) = read_opened(path, limit)?;
    Ok((source, bytes))
}

pub(super) fn read_opened(
    path: &Path,
    limit: usize,
) -> Result<(FileId, File, Vec<u8>), QueueError> {
    let (source, file) = open_tracked_file(path, limit)?;
    let length = file.metadata()?.len();
    let mut bytes = Vec::new();
    (&file).take(limit as u64 + 1).read_to_end(&mut bytes)?;
    if bytes.len() > limit {
        return Err(QueueError::FileTooLarge);
    }
    if bytes.len() as u64 != length || checked_bounded_path(path, limit)? != source {
        return Err(QueueError::DocumentChanged);
    }
    Ok((source, file, bytes))
}

fn uncertain(error: QueueError) -> QueueError {
    QueueError::DurabilityUncertain(io::Error::other(error))
}

enum Layout {
    Areas,
    Scratch(Checkpoint, Kind),
}

// As identidades são observadas pela abertura, nunca reconstruídas para
// aceder a um objeto cujo caminho viesse do documento.
fn scratch_header(root: FileId, site: StorageSite, kind: &Kind) -> String {
    let (name, suffix) = match kind {
        Kind::RoundTrip => ("biolab-scratch-queue", String::new()),
        Kind::Echo(pin) => ("biolab-scratch-echo", format!("\t{pin}")),
        Kind::SharedEcho(pin, directories) => (
            "biolab-shared-echo",
            format!("\t{pin}\t{}", directories.delivery.1),
        ),
    };
    format!(
        "{name}\t2\t{}\t{}\t{}\t{}\t{}\t{}\t{}{suffix}\n",
        std::env::consts::OS,
        root.0,
        root.1,
        site.parent.0,
        site.parent.1,
        site.lock.0,
        site.lock.1
    )
}

impl Layout {
    fn encode(&self, data: &Tracking, site: StorageSite, jobs: &str) -> Result<String, QueueError> {
        match self {
            Self::Areas => data.encode(jobs),
            Self::Scratch(_, kind) if data.areas.is_empty() => {
                if jobs.len() as u64 > MAX_FILE_BYTES {
                    return Err(QueueError::FileTooLarge);
                }
                let mut text = scratch_header(data.root, site, kind);
                text.push_str(jobs);
                Ok(text)
            }
            Self::Scratch(..) => Err(QueueError::BindingMismatch),
        }
    }
}

pub(super) fn verify_bytes(
    path: &Path,
    id: FileId,
    contents: &[u8],
    limit: usize,
) -> Result<(), QueueError> {
    verified_file(path, id, contents, limit).map(drop)
}

pub(super) fn verified_file(
    path: &Path,
    id: FileId,
    contents: &[u8],
    limit: usize,
) -> Result<File, QueueError> {
    let (source, mut file) = open_tracked_file(path, limit)?;
    if source != id {
        return Err(QueueError::DocumentChanged);
    }
    verify_contents(&mut file, contents)?;
    if checked_bounded_path(path, limit)? != source {
        return Err(QueueError::DocumentChanged);
    }
    Ok(file)
}

pub(super) fn verify_contents(file: &mut File, contents: &[u8]) -> Result<(), QueueError> {
    if file.metadata()?.len() != contents.len() as u64 {
        return Err(QueueError::DocumentChanged);
    }
    let mut buffer = [0; 16 * 1024];
    for expected in contents.chunks(buffer.len()) {
        let actual = &mut buffer[..expected.len()];
        file.read_exact(actual)?;
        if actual != expected {
            return Err(QueueError::DocumentChanged);
        }
    }
    if file.read(&mut buffer[..1])? != 0 {
        return Err(QueueError::DocumentChanged);
    }
    Ok(())
}

impl TrackedFile {
    pub(super) fn requires_reopening(&self, error: &QueueError) -> bool {
        self.pending()
            || (matches!(self.layout, Layout::Scratch(..))
                && matches!(
                    error,
                    QueueError::BindingMismatch
                        | QueueError::DocumentChanged
                        | QueueError::LockNeedsReview
                        | QueueError::StorageInsideAreas
                ))
    }

    pub(super) fn pending(&self) -> bool {
        matches!(&self.layout, Layout::Scratch(record,_) if record.pending)
    }

    fn settle(&mut self, path: &Path, lock: &LockGuard) -> Result<(), QueueError> {
        if self.pending() {
            if let Layout::Scratch(record, _) = &mut self.layout {
                record.settle(
                    path,
                    Image {
                        file: self.origin.file,
                        data: &self.expected,
                    },
                )?;
            }
            self.verify(path, lock)?;
        }
        Ok(())
    }

    fn check_projection(&self, jobs: &[Job]) -> Result<(), QueueError> {
        if self.expected.as_ref()
            != self
                .layout
                .encode(&self.data, self.origin.site, &serialize(jobs))?
                .as_bytes()
        {
            return Err(QueueError::DocumentChanged);
        }
        Ok(())
    }

    fn verify_files(&self, path: &Path, lock: &LockGuard) -> Result<(), QueueError> {
        verify_bytes(path, self.origin.file, &self.expected, MAX_TRACKED_BYTES)?;
        match &self.layout {
            Layout::Scratch(record, _) => record.verify(path)?,
            Layout::Areas => {
                checkpoint::require_non_scratch(path)?;
                self.data
                    .require_separate_storage(&self.origin.observed_ids())?;
            }
        }
        self.origin.site.verify(path, self.data.root, lock)
    }

    fn verify(&self, path: &Path, lock: &LockGuard) -> Result<(), QueueError> {
        self.verify_files(path, lock)?;
        if let Layout::Scratch(_, kind) = &self.layout {
            kind.verify_layout(self.data.root)
                .map_err(|_| QueueError::BindingMismatch)?;
        }
        Ok(())
    }

    pub(super) fn publish(
        &mut self,
        path: &Path,
        lock: &LockGuard,
        text: &str,
        replacement: Option<Tracking>,
    ) -> Result<(), QueueError> {
        let document = self.layout.encode(
            replacement.as_ref().unwrap_or(&self.data),
            self.origin.site,
            text,
        )?;
        self.origin.site.verify(path, self.data.root, lock)?;
        (self.origin.file, self.original) = match self.layout {
            Layout::Scratch(ref record, _) => {
                let excluded = record.baseline;
                replacement::replace_available(
                    path,
                    &document,
                    Some(self.expected.len()),
                    create_exclusive,
                    |candidate| Some(candidate) != excluded,
                    |candidate| {
                        self.verify(path, lock)?;
                        let Layout::Scratch(record, _) = &mut self.layout else {
                            return Err(QueueError::BindingMismatch);
                        };
                        record.prepare(
                            path,
                            Image {
                                file: self.origin.file,
                                data: &self.expected,
                            },
                            Image {
                                file: candidate,
                                data: document.as_bytes(),
                            },
                        )?;
                        self.verify(path, lock)
                    },
                )
            }
            Layout::Areas => replacement::replace_available(
                path,
                &document,
                Some(self.expected.len()),
                create_exclusive,
                |candidate| {
                    !self
                        .data
                        .reserved_for_publication(replacement.as_ref(), candidate)
                },
                |candidate| {
                    self.verify(path, lock)?;
                    let next = Origin {
                        site: self.origin.site,
                        file: candidate,
                    };
                    let ids = next.observed_ids();
                    self.data.require_separate_storage(&ids)?;
                    if let Some(proposed) = &replacement {
                        proposed.require_separate_storage(&ids)?;
                    }
                    Ok(())
                },
            ),
        }?;
        self.expected = document.into_bytes().into_boxed_slice();
        if let Some(data) = replacement {
            self.data = data;
        }
        Ok(())
    }
}

impl Queue {
    /// Validar a publicação sob o bloqueio da fila antes de criar a guarda
    /// transitória de Windows. Só as duas guardas permitem gravar a retoma.
    pub(super) fn reopen_scratch(
        path: &Path,
        directory: &ScratchDirectory<'_>,
        kind: Kind,
        claim: impl FnOnce() -> Result<Lease, ScratchError>,
    ) -> Result<(Self, Lease), ScratchError> {
        let root = directory.id;
        let path = Self::resolve_storage_path(path)?;
        let lock = LockGuard::existing(&path, true)?;
        let site = StorageSite::capture(&path, root, &lock)?;
        let (file, original, bytes) = read_opened(&path, snapshot::MAX_DOCUMENT_BYTES)?;
        let document = snapshot::Document::parse(&bytes)?;
        if document.header != scratch_header(root, site, &kind).as_bytes() {
            return Err(QueueError::BindingMismatch.into());
        }
        let jobs = document.jobs;
        let mut record = Checkpoint::open(&path, Image { file, data: &bytes })?;
        if let Some(review) = directory.review {
            review.check_pair(&path, file, &bytes, &record)?;
            record.baseline = review.baseline;
        }
        let mut tracked = TrackedFile {
            origin: Origin { site, file },
            original,
            data: Tracking {
                root,
                areas: BTreeMap::new(),
            },
            layout: Layout::Scratch(record, kind),
            expected: bytes.into_boxed_slice(),
        };
        tracked.check_projection(&jobs)?;
        let lease = claim()?;
        lock.sync_existing(&path)?;
        tracked.verify_files(&path, &lock)?;
        // A pasta pode ter mudado durante a sincronização. Uma divergência
        // observável deve travar ambas as escritas, incluindo a liquidação.
        directory.verify_leased_directory()?;
        if tracked.pending() {
            tracked.settle(&path, &lock)?;
            directory.verify_leased_directory()?;
        }
        let queue = Self::from_locked(
            path,
            lock,
            jobs,
            Storage::Tracked(tracked),
            sync_parent,
            false,
        )?;
        Ok((queue, lease))
    }

    pub(crate) fn storage_site(&self) -> StorageSite {
        match &self.storage {
            Storage::Simple(file) => file.site,
            Storage::Tracked(file) => file.origin.site,
        }
    }

    pub(super) fn storage_origin(&self) -> Result<Origin, QueueError> {
        self.storage
            .tracked()
            .map(|file| file.origin)
            .ok_or(QueueError::BindingMismatch)
    }

    pub(super) fn retain_storage_parent(&self) -> Result<ObjectReference, QueueError> {
        self.storage_site().retain_parent(&self.path)
    }

    pub(super) fn into_review_storage(self) -> Result<ReviewStorage, QueueError> {
        let origin = self.storage_origin()?;
        Ok(ReviewStorage {
            _parent: self.retain_storage_parent()?,
            _document: ObjectReference::file(&self.path, origin.file)
                .map_err(|_| QueueError::DocumentChanged)?,
            _marker: ObjectReference::file(&LockGuard::path(&self.path), origin.site.lock)
                .map_err(|_| QueueError::LockNeedsReview)?,
        })
    }

    pub(super) fn tracking(&self) -> Option<&Tracking> {
        self.storage.tracked().map(|file| &file.data)
    }

    /// Conservar o erro da pasta para distinguir ocupação e perda da
    /// identidade antes de iniciar uma publicação.
    pub(super) fn check_scratch_document(&self) -> Result<(), ScratchError> {
        self.ensure_writable()?;
        let file = self.storage.tracked().ok_or(QueueError::BindingMismatch)?;
        let Layout::Scratch(_, kind) = &file.layout else {
            return Err(QueueError::BindingMismatch.into());
        };
        file.verify_files(&self.path, &self._lock)?;
        kind.verify_layout(file.data.root)
    }

    /// Uma confirmação em memória não cobre uma substituição externa da fila.
    pub(crate) fn check_document(&self) -> Result<(), QueueError> {
        self.ensure_writable()?;
        match &self.storage {
            Storage::Simple(file) => file.verify(&self.path, &self._lock),
            Storage::Tracked(file) => file.verify(&self.path, &self._lock),
        }
    }

    /// O rename já teve sucesso. Uma divergência posterior tem o mesmo
    /// tratamento que uma falha de sincronização, sem desfazer nem repetir.
    pub(super) fn confirm_publication(&mut self) -> Result<(), QueueError> {
        (self.sync_directory)(&self.path).map_err(QueueError::DurabilityUncertain)?;
        if let Storage::Tracked(file) = &mut self.storage {
            file.check_projection(&self.jobs).map_err(uncertain)?;
        }
        self.check_document().map_err(uncertain)?;
        if let Storage::Tracked(file) = &mut self.storage {
            file.settle(&self.path, &self._lock).map_err(uncertain)?;
        }
        Ok(())
    }
}
