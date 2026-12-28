//! Uma continuação exige a decisão inicial completa, uma publicação
//! estabilizada e nova confirmação do operador para cada ação restante.
use super::{
    comparison::compare_reviewed, RecoveryAction, RecoveryItem, RecoveryMatch, RecoveryPlan,
    ScratchError,
};
use crate::queue::scratch::MAX_PUBLICATION_BYTES;
use crate::queue::storage::{read_opened, verify_bytes};
use crate::queue::Queue;
use crate::workspace::inventory::FileId;
use std::fs::File;
use std::path::{Path, PathBuf};

pub(super) struct SavedPair {
    path: PathBuf,
    id: FileId,
    _original: File,
    bytes: Vec<u8>,
}

impl SavedPair {
    fn load(path: &Path) -> Result<Self, ScratchError> {
        let path = Queue::resolve_storage_path(path)?;
        let (id, original, bytes) = read_opened(&path, MAX_PUBLICATION_BYTES)?;
        Ok(Self {
            path,
            id,
            _original: original,
            bytes,
        })
    }

    fn verify(&self) -> Result<(), ScratchError> {
        Ok(verify_bytes(
            &self.path,
            self.id,
            &self.bytes,
            MAX_PUBLICATION_BYTES,
        )?)
    }
}

impl RecoveryPlan {
    /// Só os prefixos parciais de Resolve admitem continuação. O plano
    /// retém os originais observados ao conferir a diferença e impede
    /// reutilizar a identidade da fila inicial em qualquer fase posterior.
    pub fn prepare_remaining(
        path: &Path,
        root: &Path,
        previous: &[u8],
        original: &[RecoveryItem],
    ) -> Result<Self, ScratchError> {
        let (result, review) =
            compare_reviewed(path, root, previous, RecoveryAction::Resolve(original))?
                .ok_or(ScratchError::Selection)?;
        if !matches!(
            result.outcome,
            RecoveryMatch::InterruptedOnly
                | RecoveryMatch::AfterAbandon
                | RecoveryMatch::AfterCancelWaiting
        ) {
            return Err(ScratchError::Selection);
        }
        let remaining = result.remaining().ok_or(ScratchError::Selection)?;
        Self::from_review(review, RecoveryAction::Resolve(remaining))
    }

    /// Variante para o terminal. Conservar a cópia aberta e voltar a
    /// conferir a identidade e os bytes depois da última pergunta.
    pub fn prepare_remaining_from_file(
        path: &Path,
        root: &Path,
        previous: &Path,
        original: &[RecoveryItem],
    ) -> Result<Self, ScratchError> {
        let saved = SavedPair::load(previous)?;
        let mut plan = Self::prepare_remaining(path, root, &saved.bytes, original)?;
        saved.verify()?;
        plan.saved = Some(saved);
        Ok(plan)
    }

    pub(super) fn check_saved(&self) -> Result<(), ScratchError> {
        if let Some(saved) = &self.saved {
            saved.verify()?;
        }
        Ok(())
    }
}
