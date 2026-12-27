//! Persistência da fila local. O bloqueio coordena os escritores cooperantes.
//! A verificação do ficheiro deteta alterações observáveis entre operações.
//! A pasta e os antecessores continuam a exigir proteção contra corridas.

use super::{
    parse_document, replace_file, serialize, sync_parent, Job, LockGuard, Queue, QueueError,
    TrackedSnapshot, Tracking, HEADER, LOCK_MARKER, MAX_FILE_BYTES, MAX_TRACKED_BYTES,
};
use crate::workspace::inventory::FileId;
use crate::workspace::{create_exclusive, file_id, handle_id, is_real_file};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::Path;

pub(super) enum OpenMode {
    Legacy,
    Create(FileId),
    Existing,
    /// Abertura interna sem interrupção implícita e sem criar um sidecar.
    Preview,
    Record,
}

#[derive(Debug)]
pub(super) struct TrackedFile {
    pub(super) source: FileId,
    data: Tracking,
}

impl OpenMode {
    pub(super) fn load(self, path: &Path) -> Result<(Vec<Job>, Option<TrackedFile>), QueueError> {
        match self {
            Self::Legacy => Ok((legacy_jobs(path)?, None)),
            Self::Create(root) => {
                let data = Tracking {
                    root,
                    areas: BTreeMap::new(),
                };
                let initial = data.encode(&format!("{HEADER}\n"))?;
                let mut file = create_exclusive(path)?;
                file.write_all(initial.as_bytes())?;
                file.sync_all()?;
                let source = identity(&file)?;
                sync_parent(path).map_err(QueueError::DurabilityUncertain)?;
                Ok((Vec::new(), Some(TrackedFile { source, data })))
            }
            Self::Existing | Self::Preview | Self::Record => {
                let (source, bytes) = read_tracked(path)?;
                let snapshot = TrackedSnapshot::parse(&bytes)?;
                Ok((
                    snapshot.jobs,
                    Some(TrackedFile {
                        source,
                        data: snapshot.tracking,
                    }),
                ))
            }
        }
    }
}

fn legacy_jobs(path: &Path) -> Result<Vec<Job>, QueueError> {
    let metadata = match fs::symlink_metadata(path) {
        Ok(metadata) => metadata,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(error) => return Err(error.into()),
    };
    if !metadata.is_file() {
        return Err(QueueError::Corrupt { line: 0 });
    }
    if metadata.len() > MAX_FILE_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    let mut bytes = Vec::new();
    File::open(path)?
        .take(MAX_FILE_BYTES + 1)
        .read_to_end(&mut bytes)?;
    parse_document(&bytes)
}

fn identity(file: &File) -> Result<FileId, QueueError> {
    handle_id(file).map_err(|_| QueueError::DocumentChanged)
}

fn checked_path(path: &Path) -> Result<FileId, QueueError> {
    let metadata = fs::symlink_metadata(path)?;
    if !is_real_file(path, &metadata) {
        return Err(QueueError::DocumentChanged);
    }
    if metadata.len() > MAX_TRACKED_BYTES as u64 {
        return Err(QueueError::FileTooLarge);
    }
    Ok(file_id(path, &metadata)?)
}

impl LockGuard {
    // Um diagnóstico ou uma desistência não podem criar o sidecar em falta.
    pub(super) fn existing(queue: &Path, write: bool) -> Result<Self, QueueError> {
        let path = Self::path(queue);
        let expected = checked_path(&path).map_err(|_| QueueError::LockNeedsReview)?;
        let file = fs::OpenOptions::new().read(true).write(write).open(&path)?;
        let guard = Self::validate(file, false)?;
        if guard.checked_id(queue)? != expected {
            return Err(QueueError::LockNeedsReview);
        }
        Ok(guard)
    }

    pub(super) fn sync_existing(&self, queue: &Path) -> Result<(), QueueError> {
        self._file.sync_all()?;
        sync_parent(&Self::path(queue))?;
        Ok(())
    }

    pub(super) fn checked_id(&self, queue: &Path) -> Result<FileId, QueueError> {
        let current = checked_path(&Self::path(queue)).map_err(|_| QueueError::LockNeedsReview)?;
        if identity(&self._file)? != current
            || self._file.metadata()?.len() != LOCK_MARKER.len() as u64
        {
            return Err(QueueError::LockNeedsReview);
        }
        Ok(current)
    }
}

fn read_tracked(path: &Path) -> Result<(FileId, Vec<u8>), QueueError> {
    let source = checked_path(path)?;
    let file = File::open(path)?;
    if identity(&file)? != source {
        return Err(QueueError::DocumentChanged);
    }
    let mut bytes = Vec::new();
    file.take(MAX_TRACKED_BYTES as u64 + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() > MAX_TRACKED_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    if checked_path(path)? != source {
        return Err(QueueError::DocumentChanged);
    }
    Ok((source, bytes))
}

impl TrackedFile {
    fn verify(&self, path: &Path, jobs: &[Job]) -> Result<(), QueueError> {
        let (source, bytes) = read_tracked(path)?;
        if source != self.source || bytes != self.data.encode(&serialize(jobs))?.as_bytes() {
            return Err(QueueError::DocumentChanged);
        }
        Ok(())
    }

    pub(super) fn publish(
        &mut self,
        path: &Path,
        jobs: &[Job],
        text: &str,
        replacement: Option<Tracking>,
    ) -> Result<(), QueueError> {
        let document = replacement.as_ref().unwrap_or(&self.data).encode(text)?;
        self.source = replace_file(path, &document, create_exclusive, |file| {
            self.verify(path, jobs)?;
            identity(file)
        })?;
        if let Some(data) = replacement {
            self.data = data;
        }
        Ok(())
    }
}

impl Queue {
    pub(super) fn tracking(&self) -> Option<&Tracking> {
        self.tracked.as_ref().map(|file| &file.data)
    }

    /// Uma confirmação em memória não cobre uma substituição externa da fila.
    pub(crate) fn check_document(&self) -> Result<(), QueueError> {
        self.ensure_writable()?;
        if let Some(file) = &self.tracked {
            file.verify(&self.path, &self.jobs)?;
        }
        Ok(())
    }
}
