//! Uma continuação exige a decisão inicial completa, uma publicação
//! estabilizada e nova confirmação do operador para cada ação restante.
use super::{
    comparison::compare_reviewed, RecoveryAction, RecoveryItem, RecoveryMatch, RecoveryPlan,
    ScratchError,
};
use crate::queue::QueueError;
use std::path::Path;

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
        let (saved, outer) = super::capture::load_pair(previous, root)?;
        let mut plan = Self::prepare_remaining(path, root, saved.contents(), original)?;
        if plan.review.outer_root() != outer {
            return Err(QueueError::BindingMismatch.into());
        }
        plan.saved = Some(saved);
        plan.check_evidence()?;
        Ok(plan)
    }

    pub(super) fn check_evidence(&self) -> Result<(), ScratchError> {
        if let Some(guard) = self.review.delivery() {
            guard.verify()?;
        }
        if let Some(saved) = &self.saved {
            saved
                .verify(self.review.outer_root())
                .map_err(|_| QueueError::DocumentChanged)?;
        }
        Ok(())
    }
}
