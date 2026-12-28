//! Projeção da decisão sobre todas as linhas. A reabertura interrompe
//! sempre o lote ativo inteiro. Nenhuma seleção pode ocultar esse efeito.
use super::{AttemptId, Job, Publication, ScratchError, ScratchSummary, State, MAX_SLOTS};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecoveryAction<'a> {
    Settle,
    Interrupt,
    Abandon(&'a [AttemptId]),
    CancelWaiting(&'a [AttemptId]),
    RetryWatched(&'a [AttemptId]),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RecoveryChange {
    pub id: AttemptId,
    pub from: State,
    pub to: State,
}

pub(super) struct Projection {
    pub(super) changes: Vec<RecoveryChange>,
    pub(super) jobs: Vec<Job>,
}

impl Projection {
    pub(super) fn new(
        mut jobs: Vec<Job>,
        action: RecoveryAction<'_>,
        before: ScratchSummary,
    ) -> Result<Self, ScratchError> {
        use RecoveryAction::*;
        let (source, destination, selected) = match action {
            Settle => {
                if before.running != 0
                    || !matches!(before.publication, Publication::Before | Publication::After)
                {
                    return Err(ScratchError::Selection);
                }
                return Ok(Self {
                    changes: Vec::new(),
                    jobs,
                });
            }
            Interrupt => (State::Running, State::Interrupted, None),
            Abandon(ids) => (State::Interrupted, State::Cancelled, Some(ids)),
            CancelWaiting(ids) => (State::Queued, State::Cancelled, Some(ids)),
            RetryWatched(ids) if before.echo => (State::Interrupted, State::Queued, Some(ids)),
            RetryWatched(_) => return Err(ScratchError::Selection),
        };
        let mut requested = BTreeSet::new();
        if let Some(ids) = selected {
            if ids.is_empty()
                || ids.len() > MAX_SLOTS
                || !ids.iter().all(|id| requested.insert(*id))
            {
                return Err(ScratchError::Selection);
            }
        }
        let mut changes = Vec::new();
        for job in &mut jobs {
            let from = job.state;
            let id = AttemptId {
                job_id: job.id,
                attempt: job.attempts,
            };
            let target = match selected {
                None => from == State::Running,
                Some(_) => requested.remove(&id),
            };
            if !target {
                if from == State::Running {
                    return Err(ScratchError::Selection);
                }
                continue;
            }
            if from == State::Running && source != State::Running {
                job.validate_transition(State::Interrupted)?;
                job.state = State::Interrupted;
            }
            if job.state != source {
                return Err(ScratchError::Selection);
            }
            job.validate_transition(destination)?;
            job.state = destination;
            changes.push(RecoveryChange {
                id,
                from,
                to: destination,
            });
        }
        if changes.is_empty() || changes.len() > MAX_SLOTS || !requested.is_empty() {
            return Err(ScratchError::Selection);
        }
        Ok(Self { changes, jobs })
    }

    pub(super) fn retries(&self) -> bool {
        self.changes
            .first()
            .is_some_and(|change| change.to == State::Queued)
    }
}
