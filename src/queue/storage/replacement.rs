//! Publicação comum à fila simples, fila com áreas e registo transitório.
//! A pasta local tem de estar protegida durante a verificação e a substituição.
use super::{identity, verified_file, FileId, QueueError};
use crate::queue::MAX_SAVE_CANDIDATES;
use std::fs::{self, File};
use std::io::{self, Seek, Write};
use std::path::{Path, PathBuf};

#[cfg(test)]
mod tests;

struct Candidate<'a> {
    path: PathBuf,
    id: FileId,
    // Só se pode remover o prefixo efetivamente escrito no objeto original.
    expected: Option<&'a [u8]>,
}

impl Drop for Candidate<'_> {
    fn drop(&mut self) {
        let Some(bytes) = self.expected else { return };
        let _ = remove_original(&self.path, self.id, bytes);
    }
}

fn remove_original(path: &Path, id: FileId, bytes: &[u8]) -> Result<(), QueueError> {
    let _original = verified_file(path, id, bytes, bytes.len())?;
    fs::remove_file(path)?;
    Ok(())
}

fn acquire(
    path: &Path,
    create: fn(&Path) -> io::Result<File>,
    mut available: impl FnMut(FileId) -> bool,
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

/// O chamador sincroniza o diretório depois de atualizar o estado em memória.
pub(in crate::queue) fn replace_file(
    path: &Path,
    text: &str,
    create: fn(&Path) -> io::Result<File>,
    prepare: impl FnOnce(FileId) -> Result<(), QueueError>,
) -> Result<(FileId, File), QueueError> {
    replace_available(path, text, create, |_| true, prepare)
}

/// Só a escolha do objeto vazio pode avançar para o nome seguinte.
/// A preparação e a publicação nunca são repetidas.
pub(super) fn replace_available(
    path: &Path,
    text: &str,
    create: fn(&Path) -> io::Result<File>,
    available: impl FnMut(FileId) -> bool,
    prepare: impl FnOnce(FileId) -> Result<(), QueueError>,
) -> Result<(FileId, File), QueueError> {
    let (temporary, id, file) = acquire(path, create, available)?;
    let bytes = text.as_bytes();
    let mut candidate = Candidate {
        path: temporary,
        id,
        expected: Some(bytes),
    };
    // Fechar o escritor antes de Drop do candidato em todos os retornos.
    let mut writer = file;
    if let Err(error) = writer.write_all(bytes) {
        candidate.expected = writer
            .stream_position()
            .ok()
            .and_then(|n| usize::try_from(n).ok())
            .and_then(|n| bytes.get(..n));
        return Err(error.into());
    }
    writer.sync_all()?;
    prepare(id)?;
    let original = verified_file(&candidate.path, id, bytes, bytes.len())?;
    drop(writer);
    fs::rename(&candidate.path, path)?;
    candidate.expected = None;
    Ok((id, original))
}
