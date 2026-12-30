//! Projeção da decisão sobre todas as linhas. A reabertura interrompe
//! sempre o lote ativo inteiro. Nenhuma seleção pode ocultar esse efeito.
use super::{AttemptId, Job, Publication, ScratchError, ScratchSummary, State, MAX_SLOTS};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecoveryAction<'a> {
    Settle,
    Interrupt,
    Abandon(&'a [AttemptId]),
    CancelWaiting(&'a [AttemptId]),
    RetryWatched(&'a [AttemptId]),
    Resolve(&'a [RecoveryItem]),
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

/// No lote misto, cada tarefa em curso tem de ser mencionada. Hold
/// confirma a sua interrupção sem autorizar outra alteração.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecoveryItem {
    Hold(AttemptId),
    Abandon(AttemptId),
    CancelWaiting(AttemptId),
    RetryWatched(AttemptId),
}

impl RecoveryItem {
    pub fn id(self) -> AttemptId {
        match self {
            Self::Hold(id)
            | Self::Abandon(id)
            | Self::CancelWaiting(id)
            | Self::RetryWatched(id) => id,
        }
    }

    fn destination(self, from: State, echo: bool) -> Result<State, ScratchError> {
        match (self, from) {
            (Self::Hold(_), State::Running) => Ok(State::Interrupted),
            (Self::Abandon(_), State::Running | State::Interrupted)
            | (Self::CancelWaiting(_), State::Queued) => Ok(State::Cancelled),
            (Self::RetryWatched(_), State::Running | State::Interrupted) if echo => {
                Ok(State::Queued)
            }
            _ => Err(ScratchError::Selection),
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct DecisionCounts {
    pub abandoned: usize,
    pub cancelled_waiting: usize,
    pub requeued: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DecisionStep {
    Abandon,
    CancelWaiting,
    RetryWatched,
}

impl RecoveryChange {
    /// A interrupção automática da abertura é sempre anterior a estes passos.
    pub fn step(&self) -> Option<DecisionStep> {
        match (self.from, self.to) {
            (State::Queued, State::Cancelled) => Some(DecisionStep::CancelWaiting),
            (_, State::Cancelled) => Some(DecisionStep::Abandon),
            (_, State::Queued) => Some(DecisionStep::RetryWatched),
            _ => None,
        }
    }
}

impl DecisionCounts {
    pub(super) fn include(&mut self, step: DecisionStep, count: usize) {
        match step {
            DecisionStep::Abandon => self.abandoned = count,
            DecisionStep::CancelWaiting => self.cancelled_waiting = count,
            DecisionStep::RetryWatched => self.requeued = count,
        }
    }
}

impl Projection {
    pub(super) fn new(
        jobs: Vec<Job>,
        action: RecoveryAction<'_>,
        before: ScratchSummary,
    ) -> Result<Self, ScratchError> {
        use RecoveryAction::*;
        match action {
            Settle => {
                if before.running != 0
                    || !matches!(before.publication, Publication::Before | Publication::After)
                {
                    return Err(ScratchError::Selection);
                }
                Ok(Self {
                    changes: Vec::new(),
                    jobs,
                })
            }
            Interrupt => {
                let active = jobs
                    .iter()
                    .filter(|job| job.state == State::Running)
                    .map(|job| {
                        RecoveryItem::Hold(AttemptId {
                            job_id: job.id,
                            attempt: job.attempts,
                        })
                    })
                    .collect::<Vec<_>>();
                Self::select(jobs, active.into_iter(), before.echo)
            }
            Abandon(ids) => Self::select(
                jobs,
                ids.iter().copied().map(RecoveryItem::Abandon),
                before.echo,
            ),
            CancelWaiting(ids) => Self::select(
                jobs,
                ids.iter().copied().map(RecoveryItem::CancelWaiting),
                before.echo,
            ),
            RetryWatched(ids) => Self::select(
                jobs,
                ids.iter().copied().map(RecoveryItem::RetryWatched),
                before.echo,
            ),
            Resolve(items) => Self::select(jobs, items.iter().copied(), before.echo),
        }
    }

    fn select(
        mut jobs: Vec<Job>,
        items: impl ExactSizeIterator<Item = RecoveryItem>,
        echo: bool,
    ) -> Result<Self, ScratchError> {
        if !(1..=MAX_SLOTS).contains(&items.len()) {
            return Err(ScratchError::Selection);
        }
        let mut requested = BTreeMap::new();
        for item in items {
            if requested.insert(item.id().job_id, item).is_some() {
                return Err(ScratchError::Selection);
            }
        }
        let mut changes = Vec::with_capacity(requested.len());
        for job in &mut jobs {
            let from = job.state;
            let Some(item) = requested.remove(&job.id) else {
                if from == State::Running {
                    return Err(ScratchError::Selection);
                }
                continue;
            };
            let id = item.id();
            if job.attempts != id.attempt {
                return Err(ScratchError::Selection);
            }
            let to = item.destination(from, echo)?;
            if from == State::Running {
                job.validate_transition(State::Interrupted)?;
                job.state = State::Interrupted;
            }
            if to != State::Interrupted {
                job.validate_transition(to)?;
                job.state = to;
            }
            changes.push(RecoveryChange { id, from, to });
        }
        if !requested.is_empty() {
            return Err(ScratchError::Selection);
        }
        Ok(Self { changes, jobs })
    }

    pub(super) fn selection(&self, step: DecisionStep) -> impl Iterator<Item = AttemptId> + '_ {
        self.changes
            .iter()
            .filter(move |change| change.step() == Some(step))
            .map(|change| change.id)
    }

    pub(super) fn retries(&self) -> bool {
        self.selection(DecisionStep::RetryWatched).next().is_some()
    }
}
