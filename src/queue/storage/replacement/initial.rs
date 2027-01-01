//! Criação sem sobrescrita. Preparar e sincronizar os bytes antes de
//! tornar visível o primeiro nome. A pasta tem de ser privada e estável.
use super::{stage, verified_file, Candidate, FileId, QueueError};
use crate::queue::storage::{require_new_document, uncertain, verify_contents};
use crate::workspace::{create_exclusive, is_publication_pair};
use std::fs::{self, File};
use std::io::Seek;
use std::path::Path;

#[cfg(test)]
mod tests;

pub(in crate::queue::storage) struct InitialDocument<'a> {
    path: &'a Path,
    bytes: &'a [u8],
    candidate: Candidate<'a>,
}

impl<'a> InitialDocument<'a> {
    pub(in crate::queue::storage) fn stage(
        path: &'a Path,
        bytes: &'a [u8],
    ) -> Result<Self, QueueError> {
        require_new_document(path)?;
        let (candidate, writer) = stage(path, bytes, create_exclusive, |_| true)?;
        drop(writer);
        let document = Self {
            path,
            bytes,
            candidate,
        };
        document.check()?;
        Ok(document)
    }

    pub(in crate::queue::storage) fn id(&self) -> FileId {
        self.candidate.id
    }

    pub(in crate::queue::storage) fn check(&self) -> Result<File, QueueError> {
        self.candidate.check_parent()?;
        require_new_document(self.path)?;
        let file = verified_file(
            &self.candidate.path,
            self.id(),
            self.bytes,
            self.bytes.len(),
        )?;
        if !self
            .candidate
            .reservation
            .permits(&file, self.bytes.len())?
        {
            return Err(QueueError::PublicationCapacity);
        }
        Ok(file)
    }

    pub(in crate::queue::storage) fn publish(mut self) -> Result<(FileId, File), QueueError> {
        let mut original = self.check()?;
        // rename pode substituir um destino criado após a última verificação.
        // A ligação exclusiva só torna visíveis os bytes já sincronizados.
        self.candidate.check_capacity()?;
        fs::hard_link(&self.candidate.path, self.path)?;
        self.candidate.expected = None;
        self.unlink_private_name(&mut original).map_err(uncertain)?;
        // O documento continua no disco após retirar o nome privado.
        let published =
            verified_file(self.path, self.id(), self.bytes, self.bytes.len()).map_err(uncertain)?;
        Ok((self.id(), published))
    }

    fn unlink_private_name(&self, original: &mut File) -> Result<(), QueueError> {
        original.rewind()?;
        verify_contents(original, self.bytes)?;
        self.candidate.check_parent()?;
        if !is_publication_pair(&self.candidate.path, self.path, self.id()) {
            return Err(QueueError::DocumentChanged);
        }
        fs::remove_file(&self.candidate.path)?;
        Ok(())
    }
}
