//! Comparação exata para saídas pequenas. Só os bytes entregues ao escritor
//! alimentam a referência. Nunca reconstruir uma referência lendo a pasta.
use super::removal::{Entry, Inventory};
use super::{handle_id, TaskWorkspace, WorkspaceError};
use std::collections::BTreeMap;
use std::fs::File;
use std::io::{self, Read};
use std::path::Path;

#[derive(Default)]
pub(super) struct Contents(Option<BTreeMap<String, Vec<u8>>>);

impl Contents {
    pub(super) fn new(retain: bool) -> Self {
        Self(retain.then(BTreeMap::new))
    }

    /// A quota já inclui as saídas completas e o tamanho declarado desta.
    /// Reservar a referência inteira antes de abrir o destino ou criar pais.
    pub(super) fn reserve(&self, declared: u64) -> Result<Vec<u8>, WorkspaceError> {
        let mut bytes = Vec::new();
        if self.0.is_some() {
            let capacity = usize::try_from(declared).map_err(|_| WorkspaceError::QuotaExceeded)?;
            bytes
                .try_reserve_exact(capacity)
                .map_err(|_| WorkspaceError::QuotaExceeded)?;
        }
        Ok(bytes)
    }

    pub(super) fn begin(&mut self, relative: &str, bytes: Vec<u8>) {
        if let Some(files) = &mut self.0 {
            files.insert(relative.to_owned(), bytes);
        }
    }

    pub(super) fn append(
        &mut self,
        relative: &str,
        before: u64,
        prefix: &[u8],
    ) -> Result<(), WorkspaceError> {
        if let Some(files) = &mut self.0 {
            let expected = files
                .get_mut(relative)
                .ok_or(WorkspaceError::ContentChanged)?;
            if expected.len() as u64 != before
                || prefix.len() > expected.capacity() - expected.len()
            {
                return Err(WorkspaceError::ContentChanged);
            }
            expected.extend_from_slice(prefix);
        }
        Ok(())
    }

    pub(super) fn forget(&mut self, relative: &str) {
        if let Some(files) = &mut self.0 {
            files.remove(relative);
        }
    }

    pub(super) fn verify(
        &self,
        work: &TaskWorkspace,
        inventory: &Inventory,
    ) -> Result<(), WorkspaceError> {
        let Some(files) = &self.0 else {
            return Ok(());
        };
        let mut verified = 0;
        for (relative, entry) in &inventory.entries {
            if entry.bytes.is_some() {
                inventory.verify_parents(work, relative)?;
                self.verify_file(relative, &work.path.join(relative), entry)?;
                verified += 1;
            }
        }
        if files.len() != verified {
            return Err(WorkspaceError::ContentChanged);
        }
        Ok(())
    }

    pub(super) fn verify_file(
        &self,
        relative: &str,
        path: &Path,
        entry: &Entry,
    ) -> Result<(), WorkspaceError> {
        let Some(files) = &self.0 else {
            return Ok(());
        };
        let expected = files.get(relative).ok_or(WorkspaceError::ContentChanged)?;
        if entry.bytes != Some(expected.len() as u64) {
            return Err(WorkspaceError::ContentChanged);
        }
        entry.verify(path)?;
        let mut file = File::open(path)?;
        if handle_id(&file)? != entry.id {
            return Err(WorkspaceError::IdentityChanged);
        }
        compare(&mut file, expected)?;
        if handle_id(&file)? != entry.id {
            return Err(WorkspaceError::IdentityChanged);
        }
        entry.verify(path)
    }
}

fn compare(file: &mut File, expected: &[u8]) -> Result<(), WorkspaceError> {
    let mut buffer = [0; 8192];
    for chunk in expected.chunks(buffer.len()) {
        let actual = &mut buffer[..chunk.len()];
        if let Err(error) = file.read_exact(actual) {
            return Err(if error.kind() == io::ErrorKind::UnexpectedEof {
                WorkspaceError::ContentChanged
            } else {
                error.into()
            });
        }
        if actual != chunk {
            return Err(WorkspaceError::ContentChanged);
        }
    }
    loop {
        match file.read(&mut buffer[..1]) {
            Ok(0) => return Ok(()),
            Ok(_) => return Err(WorkspaceError::ContentChanged),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            Err(error) => return Err(error.into()),
        }
    }
}
