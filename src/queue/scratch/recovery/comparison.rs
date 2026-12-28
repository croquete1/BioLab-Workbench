use super::{Job, Projection, Publication, RecoveryAction, ScratchError, ScratchSummary, State};
use crate::queue::storage::snapshot::compare_settled;
use std::path::Path;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecoveryMatch {
    Unchanged,
    SettledOnly,
    InterruptedOnly,
    Applied,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RecoveryComparison {
    pub outcome: RecoveryMatch,
    pub current: ScratchSummary,
}

/// Confere todas as tarefas numa só observação após a perda do recibo.
/// Uma correspondência não prova que o pedido causou a alteração.
/// Uma publicação ainda pendente exige revisão própria antes da comparação.
pub fn check_recovery_decision(
    path: &Path,
    root: &Path,
    previous: &[u8],
    action: RecoveryAction<'_>,
) -> Result<Option<RecoveryComparison>, ScratchError> {
    let compared = compare_settled(
        path,
        root,
        previous,
        |before, jobs, current, observed, replaced| {
            let expected = match Projection::new(jobs, action, before) {
                Ok(value) => value,
                Err(error) => return Some(Err(error)),
            };
            let outcome = expected.classify(before, observed, replaced)?;
            Some(Ok(RecoveryComparison { outcome, current }))
        },
    )?;
    compared.transpose()
}

impl Projection {
    fn classify(
        mut self,
        before: ScratchSummary,
        observed: &[Job],
        replaced: bool,
    ) -> Option<RecoveryMatch> {
        if self.jobs == observed {
            return (replaced != self.changes.is_empty()).then_some(RecoveryMatch::Applied);
        }
        // Restaurar só os estados da seleção. Chaves, ordem, IDs, perfil e
        // contadores continuam sujeitos à comparação integral.
        for change in &self.changes {
            let index = self
                .jobs
                .binary_search_by_key(&change.id.job_id, |job| job.id)
                .ok()?;
            self.jobs[index].state = if replaced && change.from == State::Running {
                State::Interrupted
            } else {
                change.from
            };
        }
        if self.jobs != observed {
            return None;
        }
        if replaced {
            return (before.running > 0).then_some(RecoveryMatch::InterruptedOnly);
        }
        Some(if before.publication == Publication::Settled {
            RecoveryMatch::Unchanged
        } else {
            RecoveryMatch::SettledOnly
        })
    }
}
