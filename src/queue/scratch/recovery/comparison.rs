use super::{
    DecisionStep, Job, Projection, Publication, RecoveryAction, RecoveryItem, ScratchError,
    ScratchSummary, State,
};
use crate::queue::storage::snapshot::compare_settled;
use std::path::Path;

#[cfg(test)]
mod model;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecoveryMatch {
    Unchanged,
    SettledOnly,
    InterruptedOnly,
    AfterAbandon,
    AfterCancelWaiting,
    Applied,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RecoveryComparison {
    pub outcome: RecoveryMatch,
    pub current: ScratchSummary,
    remaining: Option<Vec<RecoveryItem>>,
}

impl RecoveryComparison {
    /// Para Resolve, a seleção residual em ordem de fila. É informação
    /// para outra revisão, nunca uma autorização de escrita ou retoma.
    pub fn remaining(&self) -> Option<&[RecoveryItem]> {
        self.remaining.as_deref()
    }
}

impl RecoveryMatch {
    fn pending(self, item: RecoveryItem) -> bool {
        match self {
            Self::Unchanged | Self::SettledOnly => true,
            Self::InterruptedOnly => !matches!(item, RecoveryItem::Hold(_)),
            Self::AfterAbandon => matches!(
                item,
                RecoveryItem::CancelWaiting(_) | RecoveryItem::RetryWatched(_)
            ),
            Self::AfterCancelWaiting => matches!(item, RecoveryItem::RetryWatched(_)),
            Self::Applied => false,
        }
    }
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
    compare_reviewed(path, root, previous, action)
        .map(|result| result.map(|(comparison, _)| comparison))
}

pub(super) fn compare_reviewed(
    path: &Path,
    root: &Path,
    previous: &[u8],
    action: RecoveryAction<'_>,
) -> Result<Option<(RecoveryComparison, super::ScratchReopeningReview)>, ScratchError> {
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
            let remaining = match action {
                RecoveryAction::Resolve(items) => {
                    let mut pending = items
                        .iter()
                        .copied()
                        .filter(|item| outcome.pending(*item))
                        .collect::<Vec<_>>();
                    pending.sort_unstable_by_key(|item| item.id());
                    Some(pending)
                }
                _ => None,
            };
            Some(Ok(RecoveryComparison {
                outcome,
                current,
                remaining,
            }))
        },
    )?;
    compared
        .map(|(result, review)| result.map(|value| (value, review)))
        .transpose()
}

impl Projection {
    /// Retirar uma fase completa de cada vez, pela ordem inversa da publicação.
    /// A comparação de todas as linhas recusa subconjuntos, mudanças noutras
    /// tarefas e tentativas com estados finais plausíveis mas ordem impossível.
    fn classify(
        mut self,
        before: ScratchSummary,
        observed: &[Job],
        replaced: bool,
    ) -> Option<RecoveryMatch> {
        if self.jobs == observed {
            return (replaced != self.changes.is_empty()).then_some(RecoveryMatch::Applied);
        }
        for (step, outcome) in [
            (DecisionStep::RetryWatched, RecoveryMatch::Applied),
            (
                DecisionStep::CancelWaiting,
                RecoveryMatch::AfterCancelWaiting,
            ),
            (DecisionStep::Abandon, RecoveryMatch::AfterAbandon),
        ] {
            if self.selection(step).next().is_none() {
                continue;
            }
            if replaced && self.jobs == observed {
                return Some(outcome);
            }
            for change in self
                .changes
                .iter()
                .filter(|change| change.step() == Some(step))
            {
                let index = self
                    .jobs
                    .binary_search_by_key(&change.id.job_id, |job| job.id)
                    .ok()?;
                self.jobs[index].state = if change.from == State::Running {
                    State::Interrupted
                } else {
                    change.from
                };
            }
        }
        if replaced {
            return (before.running > 0 && self.jobs == observed)
                .then_some(RecoveryMatch::InterruptedOnly);
        }
        for change in self
            .changes
            .iter()
            .filter(|change| change.from == State::Running)
        {
            let index = self
                .jobs
                .binary_search_by_key(&change.id.job_id, |job| job.id)
                .ok()?;
            self.jobs[index].state = State::Running;
        }
        if self.jobs != observed {
            return None;
        }
        Some(if before.publication == Publication::Settled {
            RecoveryMatch::Unchanged
        } else {
            RecoveryMatch::SettledOnly
        })
    }
}
