//! Publicação comum à fila simples, fila com áreas e registo transitório.
//! A pasta local tem de estar protegida durante a verificação e a substituição.
mod initial;
use super::{identity, parent_id, verified_file, FileId, ObjectReference, QueueError};
use crate::queue::MAX_SAVE_CANDIDATES;
pub(super) use initial::InitialDocument;
use std::fs::{self, File};
use std::io::{self, Seek, Write};
use std::path::{Path, PathBuf};

#[cfg(test)]
mod tests;

struct Candidate<'a> {
    path: PathBuf,
    id: FileId,
    parent: FileId,
    _folder: ObjectReference,
    _file: ObjectReference,
    reservation: crate::queue::publication_budget::Reservation<'static>,
    previous: Option<crate::queue::publication_budget::Reservation<'static>>,
    // Só se pode remover o prefixo efetivamente escrito no objeto original.
    expected: Option<&'a [u8]>,
}

impl Candidate<'_> {
    // Durante a preparação conjunta o registo também tem um nome privado.
    // Medir no instante de publicar cada documento, após verificar o próprio.
    fn check_capacity(&self) -> Result<(), QueueError> {
        if !crate::queue::publication_budget::still_covered(
            &self.path,
            self.path.file_name(),
            self.previous.as_ref(),
        ) {
            return Err(QueueError::PublicationCapacity);
        }
        Ok(())
    }

    fn check_parent(&self) -> Result<(), QueueError> {
        if !crate::queue::publication_budget::root::file(&self.path) {
            return Err(QueueError::PublicationCapacity);
        }
        if parent_id(&self.path)? != self.parent {
            return Err(QueueError::DocumentChanged);
        }
        Ok(())
    }
}

impl Drop for Candidate<'_> {
    fn drop(&mut self) {
        let Some(bytes) = self.expected else { return };
        if self.check_parent().is_ok() && remove_original(&self.path, self.id, bytes).is_ok() {
            self.reservation.confirm_removed();
        }
    }
}

fn remove_original(path: &Path, id: FileId, bytes: &[u8]) -> Result<(), QueueError> {
    if !crate::queue::publication_budget::root::file(path) {
        return Err(QueueError::PublicationCapacity);
    }
    let _original = verified_file(path, id, bytes, bytes.len())?;
    fs::remove_file(path)?;
    Ok(())
}

fn acquire(
    path: &Path,
    create: fn(&Path) -> io::Result<File>,
    mut available: impl FnMut(FileId) -> bool,
    reservation: &mut crate::queue::publication_budget::Reservation<'_>,
) -> Result<(PathBuf, FileId, File), QueueError> {
    path.file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "caminho sem nome"))?;
    let mut reserved = Vec::new();
    for attempt in 0..MAX_SAVE_CANDIDATES {
        let mut temporary = path.as_os_str().to_owned();
        temporary.push(format!(".tmp-{}-{attempt}", std::process::id()));
        let temporary = PathBuf::from(temporary);
        // A inspeção uniformiza os erros para pastas e ligações nos dois SO.
        // A aquisição continua a exigir criação exclusiva.
        match fs::symlink_metadata(&temporary) {
            Ok(_) => continue,
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error.into()),
        }
        let file = match create(&temporary) {
            Ok(file) => file,
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error.into()),
        };
        // A criação já consumiu a reserva, mesmo se a identidade falhar.
        reservation.track_private();
        let id = identity(&file)?;
        if available(id) {
            return Ok((temporary, id, file));
        }
        // Um disco pode voltar a atribuir imediatamente o número da área
        // já removida. Conservar o objeto vazio, sem nome, até escolher
        // outro. Em Windows o escritor exclusivo tem de fechar primeiro.
        reserved.push(verified_file(&temporary, id, &[], 0)?);
        drop(file);
        remove_original(&temporary, id, &[])?;
        reservation.confirm_removed();
    }
    if !reserved.is_empty() {
        return Err(QueueError::BindingMismatch);
    }
    Err(io::Error::new(
        io::ErrorKind::AlreadyExists,
        "sem nome temporário disponível para a fila",
    )
    .into())
}

fn stage<'a>(
    path: &Path,
    bytes: &'a [u8],
    create: fn(&Path) -> io::Result<File>,
    available: impl FnMut(FileId) -> bool,
) -> Result<(Candidate<'a>, File), QueueError> {
    if !crate::queue::publication_budget::root::file(path) {
        return Err(QueueError::PublicationCapacity);
    }
    let parent = parent_id(path)?;
    let folder = path.parent().ok_or(QueueError::DocumentChanged)?;
    let retained =
        ObjectReference::directory(folder, parent).map_err(|_| QueueError::DocumentChanged)?;
    let previous = crate::queue::publication_budget::account_previous(path)
        .map_err(|_| QueueError::PublicationCapacity)?;
    let mut reservation = crate::queue::publication_budget::reserve(bytes.len())
        .ok_or(QueueError::PublicationCapacity)?;
    let (temporary, id, file) = acquire(path, create, available, &mut reservation)?;
    let reference =
        ObjectReference::file(&temporary, id).map_err(|_| QueueError::DocumentChanged)?;
    let mut candidate = Candidate {
        path: temporary,
        id,
        parent,
        _folder: retained,
        _file: reference,
        reservation,
        previous,
        expected: Some(&[]),
    };
    // O escritor exclusivo fecha antes da tentativa de remover um prefixo.
    let mut writer = file;
    if !candidate.reservation.permits(&writer, 0)? || writer.stream_position()? != 0 {
        return Err(QueueError::DocumentChanged);
    }
    if !candidate.reservation.prepare(&writer)? {
        return Err(QueueError::PublicationCapacity);
    }
    candidate.expected = Some(bytes);
    if let Err(error) = writer.write_all(bytes) {
        candidate.expected = writer
            .stream_position()
            .ok()
            .and_then(|n| usize::try_from(n).ok())
            .and_then(|n| bytes.get(..n));
        return Err(error.into());
    }
    writer.sync_all()?;
    if !candidate.reservation.permits(&writer, bytes.len())? {
        return Err(QueueError::PublicationCapacity);
    }
    candidate.check_parent()?;
    Ok((candidate, writer))
}

/// O chamador sincroniza o diretório depois de atualizar o estado em memória.
pub(in crate::queue) fn replace_file(
    path: &Path,
    text: &str,
    previous_len: Option<usize>,
    create: fn(&Path) -> io::Result<File>,
    prepare: impl FnOnce(FileId) -> Result<(), QueueError>,
) -> Result<(FileId, File), QueueError> {
    replace_available(path, text, previous_len, create, |_| true, prepare)
}

/// Só a escolha do objeto vazio pode avançar para o nome seguinte.
/// A preparação e a publicação nunca são repetidas.
pub(super) fn replace_available(
    path: &Path,
    text: &str,
    previous_len: Option<usize>,
    create: fn(&Path) -> io::Result<File>,
    available: impl FnMut(FileId) -> bool,
    prepare: impl FnOnce(FileId) -> Result<(), QueueError>,
) -> Result<(FileId, File), QueueError> {
    let bytes = text.as_bytes();
    let (mut candidate, writer) = stage(path, bytes, create, available)?;
    let id = candidate.id;
    prepare(id)?;
    candidate.check_parent()?;
    let original = verified_file(&candidate.path, id, bytes, bytes.len())?;
    if !candidate.reservation.permits(&original, bytes.len())? {
        return Err(QueueError::PublicationCapacity);
    }
    candidate.check_capacity()?;
    drop(writer);
    fs::rename(&candidate.path, path)?;
    candidate.reservation.published(previous_len);
    candidate.expected = None;
    Ok((id, original))
}
