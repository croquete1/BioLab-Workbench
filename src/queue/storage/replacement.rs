//! Publicação comum à fila simples, fila com áreas e registo transitório.
//! A pasta local tem de estar protegida durante a verificação e a substituição.
use super::{identity, verified_file, FileId, QueueError};
use crate::queue::MAX_SAVE_CANDIDATES;
use std::fs::{self, File};
use std::io::{self, Seek, Write};
use std::path::{Path, PathBuf};

struct Candidate<'a> {
    path: PathBuf,
    id: FileId,
    // Só se pode remover o prefixo efetivamente escrito no objeto original.
    expected: Option<&'a [u8]>,
}

impl Drop for Candidate<'_> {
    fn drop(&mut self) {
        let Some(bytes) = self.expected else { return };
        if let Ok(_original) = verified_file(&self.path, self.id, bytes, bytes.len()) {
            let _ = fs::remove_file(&self.path);
        }
    }
}

fn acquire(
    path: &Path,
    create: fn(&Path) -> io::Result<File>,
) -> Result<(PathBuf, File), QueueError> {
    path.file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "caminho sem nome"))?;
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
        match create(&temporary) {
            Ok(file) => return Ok((temporary, file)),
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error.into()),
        }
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
    let (temporary, file) = acquire(path, create)?;
    let id = identity(&file)?;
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
