//! O par guardado é uma fotografia privada do que foi revisto. A abertura
//! para escrita continua a exigir os originais, o bloqueio e o plano local.
use super::{
    check_recovery_decision, EchoWatch, ProcessCleanup, RecoveryAction, RecoveryComparison,
    RecoveryPlan, ScratchError,
};
use crate::queue::history::{Destination, HistoryError, Input};
use crate::queue::scratch::MAX_PUBLICATION_BYTES;
use crate::queue::{Queue, QueueError};
use crate::workspace::{directory_id, inventory::FileId};
use std::path::Path;

/// A preparação não cria o destino. Confirmar o plano antes de guardar.
#[must_use]
pub struct RecoveryCapture {
    plan: RecoveryPlan,
    destination: Destination,
}

/// Uma cópia para retoma não dispensa as observações originais em memória.
#[must_use]
pub struct WatchedCapture(RecoveryCapture);

impl WatchedCapture {
    pub fn plan(&self) -> &RecoveryPlan {
        self.0.plan()
    }

    /// A cópia preserva os dois documentos, nunca as credenciais de retoma.
    /// O plano devolvido exige nova conferência das testemunhas em resume.
    pub fn save(
        self,
        witnesses: &mut [(&mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<RecoveryPlan, HistoryError> {
        self.plan()
            .check_witnesses(witnesses)
            .map_err(|_| HistoryError::DifferentContext)?;
        self.0.save()
    }
}

impl RecoveryPlan {
    /// Associar um destino novo ao plano original, antes do diálogo.
    /// A continuação conserva o par inicial. Nunca o substituir neste passo.
    pub fn preserve_before(self, path: &Path) -> Result<RecoveryCapture, HistoryError> {
        if self.projection.retries() {
            return Err(HistoryError::DifferentContext);
        }
        self.capture(path)
    }

    /// Preparar a preservação da imagem original de uma decisão supervisionada.
    pub fn preserve_for_resume(self, path: &Path) -> Result<WatchedCapture, HistoryError> {
        if !self.projection.retries() {
            return Err(HistoryError::DifferentContext);
        }
        self.capture(path).map(WatchedCapture)
    }

    fn capture(self, path: &Path) -> Result<RecoveryCapture, HistoryError> {
        if self.saved.is_some() || self.review.has_baseline() {
            return Err(HistoryError::DifferentContext);
        }
        let destination = Destination::new(path, self.review.outer_root(), ".tsv")?;
        Ok(RecoveryCapture {
            plan: self,
            destination,
        })
    }
}

impl RecoveryCapture {
    pub fn plan(&self) -> &RecoveryPlan {
        &self.plan
    }

    /// Depois de guardar, só este plano conserva a publicação confirmada.
    /// Mesmo em erro, nunca remover uma cópia já publicada nem alterar a fila.
    pub fn save(mut self) -> Result<RecoveryPlan, HistoryError> {
        let pair = self
            .plan
            .review
            .reviewed_pair()
            .map_err(|_| HistoryError::CurrentChanged)?;
        let saved = self.destination.publish_retained(
            &pair,
            MAX_PUBLICATION_BYTES,
            self.plan.review.paths().0,
        )?;
        self.plan
            .review
            .recheck()
            .map_err(|_| HistoryError::PublishedUnconfirmed)?;
        saved
            .verify(self.plan.review.outer_root())
            .map_err(|_| HistoryError::PublishedUnconfirmed)?;
        self.plan.saved = Some(saved);
        Ok(self.plan)
    }
}

pub(super) fn load_pair(path: &Path, root: &Path) -> Result<(Input, FileId), ScratchError> {
    let path = Queue::resolve_storage_path(path)?;
    let outer = directory_id(root)?;
    let saved = Input::outside_bounded(&path, outer, MAX_PUBLICATION_BYTES)
        .map_err(|_| QueueError::DocumentChanged)?;
    Ok((saved, outer))
}

/// Confrontar a decisão sem receber a cópia no terminal ou convertê-la
/// em autoridade. A conferência final inclui o nome e os bytes da prova.
pub fn check_recovery_decision_from_file(
    path: &Path,
    root: &Path,
    previous: &Path,
    action: RecoveryAction<'_>,
) -> Result<Option<RecoveryComparison>, ScratchError> {
    let (saved, outer) = load_pair(previous, root)?;
    let compared = check_recovery_decision(path, root, saved.contents(), action)?;
    if directory_id(root)? != outer {
        return Err(QueueError::BindingMismatch.into());
    }
    saved
        .verify(outer)
        .map_err(|_| QueueError::DocumentChanged)?;
    Ok(compared)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::queue::scratch::{DecisionStep, RecoveryItem, RecoveryStage, ScratchQueue};
    use crate::queue::State;
    use crate::recovery::AttemptId;
    use crate::workspace::TaskWorkspace;
    use std::fs;

    #[test]
    fn losing_the_copy_between_phases_stops_the_next_write_or_the_final_receipt() {
        for after_cancellations in [false, true] {
            let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-phases").unwrap();
            let root = owner.path().join("slots");
            let path = owner.path().join("queue");
            let target = owner.path().join("before.tsv");
            fs::create_dir(&root).unwrap();
            let mut queue = ScratchQueue::create(&path, &root).unwrap();
            queue.submit(&["started", "waiting"]).unwrap();
            let running = queue.start(&[(1, b"private")]).unwrap();
            let actions = [
                RecoveryItem::Abandon(running[0].id()),
                RecoveryItem::CancelWaiting(AttemptId {
                    job_id: 2,
                    attempt: 0,
                }),
            ];
            drop(queue);
            let plan = RecoveryPlan::prepare(&path, &root, RecoveryAction::Resolve(&actions))
                .unwrap()
                .preserve_before(&target)
                .unwrap()
                .save()
                .unwrap();
            let before = plan.before();
            let mut opened = ScratchQueue::open_plan(&plan.review).unwrap();
            assert_eq!(opened.jobs()[0].state, State::Interrupted);
            if after_cancellations {
                let confirmed = plan.cancellations(&mut opened, before).unwrap();
                fs::write(&target, b"alterado").unwrap();
                let error = plan.verify(&mut opened, before, confirmed).unwrap_err();
                assert_eq!(error.stage, RecoveryStage::Verification);
                assert_eq!(
                    (error.confirmed.abandoned, error.confirmed.cancelled_waiting),
                    (1, 1)
                );
                assert!(opened
                    .jobs()
                    .iter()
                    .all(|job| job.state == State::Cancelled));
            } else {
                fs::write(&target, b"alterado").unwrap();
                let error = plan.cancellations(&mut opened, before).unwrap_err();
                assert_eq!(error.stage, RecoveryStage::Decision);
                assert_eq!(error.writing, Some(DecisionStep::Abandon));
                assert_eq!(error.newly_interrupted, 1);
                assert_eq!(error.confirmed, Default::default());
                assert_eq!(opened.jobs()[0].state, State::Interrupted);
                assert_eq!(opened.jobs()[1].state, State::Queued);
            }
            assert_eq!(fs::read(&target).unwrap(), b"alterado");
        }
    }
}
