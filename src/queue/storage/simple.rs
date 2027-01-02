//! A fila TSV simples não tem raiz de áreas nem registo de publicação.
//! Uma abertura vazia também tem um estado de disco a preservar.
use super::{
    checkpoint, create_exclusive, is_real_file, parent_id, parse_document, read_opened,
    replace_file, require_new_document, sync_parent, uncertain, verify_bytes, FileId,
    InitialDocument, Job, LockGuard, Queue, QueueError, Storage, StorageSite, HEADER,
    MAX_FILE_BYTES,
};
use crate::queue::{
    compare_reopening, pending_attempts, reopening_summary, PendingAttempt, ReopeningSummary,
};
use std::fs::{self, File};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::Arc;

const LIMIT: usize = MAX_FILE_BYTES as usize;

struct Document {
    file: FileId,
    bytes: Box<[u8]>,
    // O objeto continua vivo mesmo que o nome desapareça, evitando reutilização do ID.
    _original: File,
}

pub(in crate::queue) struct SimpleFile {
    pub(super) site: StorageSite,
    document: Option<Document>,
}

impl std::fmt::Debug for SimpleFile {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("SimpleFile")
            .field("bytes", &self.document.as_ref().map(|doc| doc.bytes.len()))
            .finish_non_exhaustive()
    }
}

fn document_present(path: &Path, allow_new: bool) -> Result<bool, QueueError> {
    match fs::symlink_metadata(path) {
        Ok(metadata) if is_real_file(path, &metadata) => Ok(true),
        Ok(_) => Err(QueueError::Corrupt { line: 0 }),
        Err(error) if allow_new && error.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(error) => Err(error.into()),
    }
}

pub(super) fn legacy_lock(path: &Path) -> Result<LockGuard, QueueError> {
    match fs::symlink_metadata(LockGuard::path(path)) {
        Ok(_) => {
            let lock = LockGuard::existing(path, true)?;
            lock.sync_existing(path)?;
            Ok(lock)
        }
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            // Evitar criar um marcador junto de um destino recusado. Voltar
            // a conferir o documento sob o bloqueio antes de o interpretar.
            parent_id(path)?;
            document_present(path, true)?;
            LockGuard::acquire(path)
        }
        Err(error) => Err(error.into()),
    }
}

fn missing_document(error: QueueError) -> QueueError {
    match error {
        QueueError::Io(err) if err.kind() == io::ErrorKind::NotFound => QueueError::DocumentChanged,
        other => other,
    }
}

impl SimpleFile {
    pub(super) fn load(
        path: &Path,
        lock: &LockGuard,
        allow_new: bool,
    ) -> Result<(Vec<Job>, Self), QueueError> {
        let site = StorageSite {
            parent: parent_id(path)?,
            lock: lock.checked_id(path)?,
        };
        let (jobs, document) = if document_present(path, allow_new)? {
            let (file, original, bytes) = read_opened(path, LIMIT)?;
            let jobs = parse_document(&bytes)?;
            (
                jobs,
                Some(Document {
                    file,
                    bytes: bytes.into_boxed_slice(),
                    _original: original,
                }),
            )
        } else {
            (Vec::new(), None)
        };
        let storage = Self { site, document };
        storage.verify(path, lock)?;
        Ok((jobs, storage))
    }

    fn check_site(&self, path: &Path, lock: &LockGuard) -> Result<(), QueueError> {
        if parent_id(path)? != self.site.parent {
            return Err(QueueError::DocumentChanged);
        }
        if lock.checked_id(path)? != self.site.lock {
            return Err(QueueError::LockNeedsReview);
        }
        checkpoint::require_non_scratch(path)
    }

    pub(super) fn verify(&self, path: &Path, lock: &LockGuard) -> Result<(), QueueError> {
        self.check_site(path, lock)?;
        match &self.document {
            Some(doc) => {
                verify_bytes(path, doc.file, &doc.bytes, LIMIT).map_err(missing_document)?
            }
            None => require_new_document(path)?,
        }
        self.check_site(path, lock)
    }

    pub(super) fn publish(
        &mut self,
        path: &Path,
        lock: &LockGuard,
        text: &str,
    ) -> Result<(), QueueError> {
        if text.len() > LIMIT {
            return Err(QueueError::FileTooLarge);
        }
        self.verify(path, lock)?;
        let bytes = Box::from(text.as_bytes());
        let (file, original) = replace_file(
            path,
            text,
            self.document.as_ref().map(|doc| doc.bytes.len()),
            create_exclusive,
            |_| self.verify(path, lock),
        )?;
        self.document = Some(Document {
            file,
            bytes,
            _original: original,
        });
        Ok(())
    }
}

/// Revisão local da fila simples antes de gravar interrupções. Não conserva
/// o bloqueio enquanto se aguarda a decisão, nem autoriza a execução.
#[must_use = "examinar a fila e decidir se deve ser reaberta"]
pub struct ReopeningReview {
    path: PathBuf,
    jobs: Vec<Job>,
    storage: SimpleFile,
    // Impedir a reutilização dos identificadores se houver várias substituições
    // durante a decisão. A guarda exclusiva original é libertada explicitamente.
    marker: Arc<File>,
}

impl Queue {
    /// Cria uma fila vazia num destino novo. Recusa um TSV ou marcador
    /// preexistente. Uma inicialização interrompida exige inspeção local.
    pub fn create_simple(path: &Path) -> Result<Self, QueueError> {
        let path = Self::resolve_storage_path(path)?;
        let parent = parent_id(&path)?;
        checkpoint::require_non_scratch(&path)?;
        require_new_document(&path)?;
        let mut lock = LockGuard::fresh(&path)?;
        let mut storage = SimpleFile {
            site: StorageSite {
                parent,
                lock: lock.checked_id(&path)?,
            },
            document: None,
        };
        storage.verify(&path, &lock)?;
        let bytes = format!("{HEADER}\n").into_bytes().into_boxed_slice();
        let initial = InitialDocument::stage(&path, &bytes)?;
        storage.verify(&path, &lock)?;
        let (file, original) = initial.publish()?;
        storage.document = Some(Document {
            file,
            bytes,
            _original: original,
        });
        sync_parent(&path).map_err(QueueError::DurabilityUncertain)?;
        storage.verify(&path, &lock).map_err(uncertain)?;
        lock.finish_initialization(&path).map_err(uncertain)?;
        storage.verify(&path, &lock).map_err(uncertain)?;
        Self::from_locked(
            path,
            lock,
            Vec::new(),
            Storage::Simple(storage),
            sync_parent,
            false,
        )
    }

    /// Compara o TSV anterior com a fila simples local sem a reabrir para escrita.
    /// A comparação cobre todas as tarefas, mas não confirma a origem do TSV.
    pub fn check_local_reopening(
        path: &Path,
        previous: &[u8],
    ) -> Result<Option<ReopeningSummary>, QueueError> {
        let expected = parse_document(previous)?;
        let current = Self::review_reopening(path)?;
        Ok(compare_reopening(expected, current.jobs()))
    }

    /// Exige o TSV v1 e o marcador v2 existentes. Ao contrário de [`Queue::open`],
    /// não cria ficheiros nem transforma tarefas em curso em interrompidas.
    pub fn review_reopening(path: &Path) -> Result<ReopeningReview, QueueError> {
        let path = Self::resolve_storage_path(path)?;
        let lock = LockGuard::existing(&path, false)?;
        let (jobs, storage) = SimpleFile::load(&path, &lock, false)?;
        let marker = Arc::clone(&lock.file);
        Ok(ReopeningReview {
            path,
            jobs,
            storage,
            marker,
        })
    }
}

impl ReopeningReview {
    /// Tarefas como estavam no disco, sem projetar a recuperação.
    pub fn jobs(&self) -> &[Job] {
        &self.jobs
    }

    pub fn summary(&self) -> ReopeningSummary {
        reopening_summary(&self.jobs)
    }

    pub fn pending(&self) -> Vec<PendingAttempt> {
        pending_attempts(&self.jobs)
    }

    /// Consome a decisão. Uma divergência exige nova revisão, sem aplicar
    /// a fotografia anterior ao documento entretanto publicado.
    pub fn reopen(self) -> Result<Queue, QueueError> {
        let Self {
            path,
            jobs,
            storage,
            marker,
        } = self;
        let lock = LockGuard::existing(&path, true)?;
        storage.verify(&path, &lock)?;
        lock.sync_existing(&path)?;
        storage.verify(&path, &lock)?;
        drop(marker);
        Queue::from_locked(
            path,
            lock,
            jobs,
            Storage::Simple(storage),
            sync_parent,
            false,
        )
    }
}
