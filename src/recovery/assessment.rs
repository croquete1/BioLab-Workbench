//! Diagnóstico do observador que ainda conserva as guardas. Uma tentativa
//! sem guarda continua visível, mesmo que o nome ou o marcador coincidam.

use super::{CustodiedAttempt, GuardedAttempt, ReleaseError};
use crate::queue::{AreaStatus, Queue, QueueError, State, MAX_JOBS};
use crate::workspace::WorkspaceError;
use std::borrow::Borrow;
use std::collections::BTreeMap;
use std::path::Path;

/// Referência local na fila do chamador. Não confere propriedade da área.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct AttemptId {
    pub job_id: u64,
    pub attempt: u32,
}

pub use crate::workspace::ReconcileAction;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CustodyCondition {
    NoGuard,
    Running,
    WriteUnconfirmed,
    AttemptsExhausted,
    InconsistentGuard,
    InventoryUnverified,
    /// Ainda exige pedido explícito, nova observação e conferência integral.
    AwaitingObservation {
        action: ReconcileAction,
        already_removed: bool,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CustodyRow {
    pub id: AttemptId,
    pub state: State,
    pub area: AreaStatus,
    pub condition: CustodyCondition,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CustodyReport {
    pub job_count: usize,
    pub unassigned: usize,
    pub unclassified_entries: usize,
    /// Todas as associações da fila por ID, sem caminhos ou chaves.
    pub attempts: Vec<CustodyRow>,
}

impl CustodiedAttempt {
    pub fn attempt_id(&self) -> AttemptId {
        AttemptId {
            job_id: self.guard.running.id,
            attempt: self.guard.running.attempts,
        }
    }
}

pub(super) fn index<T: Borrow<CustodiedAttempt>>(
    queue: &Queue,
    owners: impl ExactSizeIterator<Item = T>,
) -> Result<BTreeMap<AttemptId, T>, ReleaseError> {
    if !queue.is_tracked() {
        return Err(QueueError::BindingMismatch.into());
    }
    if owners.len() > MAX_JOBS {
        return Err(QueueError::Full.into());
    }
    let mut by_attempt = BTreeMap::new();
    for owner in owners {
        let bound = owner.borrow();
        bound.guard.check_source(queue)?;
        if by_attempt.insert(bound.attempt_id(), owner).is_some() {
            return Err(QueueError::DuplicateOutcome.into());
        }
    }
    Ok(by_attempt)
}

impl GuardedAttempt {
    pub(super) fn check_inventory(&self, action: ReconcileAction) -> Result<(), WorkspaceError> {
        match action {
            ReconcileAction::Retry => self.custody.check_release(&self.workspace, &self.plan),
            ReconcileAction::Finish => self.custody.check_discard(&self.workspace, &self.plan),
        }
    }

    fn condition(&self, queue: &Queue, state: State, area: AreaStatus) -> CustodyCondition {
        use CustodyCondition::*;
        if !queue.get(self.running.id).is_some_and(|job| {
            job.key == self.running.key && job.adapter_id == self.running.adapter_id
        }) {
            return InconsistentGuard;
        }
        let action = match state {
            State::Running => {
                return if self.check_binding(queue).is_ok()
                    && queue.check_running(&self.running).is_ok()
                {
                    Running
                } else {
                    InconsistentGuard
                };
            }
            State::Interrupted => match self.bind(queue) {
                Ok(_) => ReconcileAction::Retry,
                Err(ReleaseError::Queue(QueueError::TooManyAttempts)) => return AttemptsExhausted,
                Err(_) => return InconsistentGuard,
            },
            _ if self.check_terminal(queue).is_ok() => ReconcileAction::Finish,
            _ => return InconsistentGuard,
        };

        // Uma remoção anterior só é reconhecida pela própria guarda.
        let Ok(already_removed) = self.workspace.removed() else {
            return InventoryUnverified;
        };
        let expected = if already_removed {
            AreaStatus::AreaNotSeen
        } else {
            AreaStatus::MetadataMatchUnverified
        };
        if area != expected {
            return InventoryUnverified;
        }
        match self.check_inventory(action) {
            Ok(()) => AwaitingObservation {
                action,
                already_removed,
            },
            Err(WorkspaceError::WriteUnconfirmed) => WriteUnconfirmed,
            Err(_) => InventoryUnverified,
        }
    }
}

impl Queue {
    /// Confrontar as associações atuais com as guardas apresentadas. Uma
    /// guarda antiga da mesma fila nunca corresponde à tentativa seguinte.
    pub fn inspect_custody(
        &self,
        root: &Path,
        owners: &[CustodiedAttempt],
    ) -> Result<CustodyReport, ReleaseError> {
        self.inspect_originals(root, owners.iter())
    }

    pub(crate) fn inspect_originals<'a>(
        &self,
        root: &Path,
        owners: impl ExactSizeIterator<Item = &'a CustodiedAttempt>,
    ) -> Result<CustodyReport, ReleaseError> {
        let by_attempt = index(self, owners)?;
        let report = self.inspect_areas(root)?;
        let mut attempts = Vec::new();
        for row in report.areas {
            let Some(info) = row.attempt else { continue };
            let id = AttemptId {
                job_id: info.job_id,
                attempt: info.attempt,
            };
            let condition = by_attempt
                .get(&id)
                .map_or(CustodyCondition::NoGuard, |owner| {
                    owner.guard.condition(self, info.state, row.status)
                });
            attempts.push(CustodyRow {
                id,
                state: info.state,
                area: row.status,
                condition,
            });
        }
        self.check_root(root)?;
        self.check_document()?;
        Ok(CustodyReport {
            job_count: report.job_count,
            unassigned: report.unassigned,
            unclassified_entries: report.unclassified_entries,
            attempts,
        })
    }
}
