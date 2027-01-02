//! Histórico de recuperação local. Cada passo descreve uma alteração já
//! observada. A projeção não abre uma fila para escrita nem produz guardas.
mod capture;
mod chain;
mod comparison;
mod files;
mod hold;
mod inspection;
mod protocol;
mod record;

pub use capture::Capture;
pub use chain::{review_recovery_chain, AttemptDifference, ChainRelation, ChainReview};
pub use comparison::{ComparisonKind, HistoryChange, HistoryComparison, JobPosition};
pub use files::{
    read_history_file, save_capture, save_capture_from, save_report, save_report_from,
};
pub(in crate::queue) use files::{Destination, Input};
pub use hold::{check_recovery_hold, RecoveryHold};
pub use inspection::{InspectedJob, PreviousName, RecoveryInspection};
pub use protocol::{parse_attempt, MAX_HISTORY_BYTES, MAX_HISTORY_STEPS};
pub(crate) use record::{HistoryPlan, ReviewedQueue};

use super::{
    change::select, diff::compare_snapshots, AreaStatus, ChangedField, Job, QueueChange, State,
    TrackedSnapshot,
};
use crate::recovery::ReconcileAction as Action;
use crate::workspace::inventory::FileId;
use protocol::Decision;
use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HistoryError {
    Format,
    TooLarge,
    PublicationCapacity,
    InvalidSnapshot(usize),
    InvalidDecision(usize),
    DifferentRoot(usize),
    DifferentStorage(usize),
    DifferentJob {
        step: usize,
        job_id: u64,
        field: ChangedField,
    },
    Unavailable,
    CurrentChanged,
    InvalidHold,
    HoldConflict,
    UnresolvedAreas,
    DifferentContext,
    InputChanged,
    DestinationChanged,
    FileUnavailable,
    PublishedUnconfirmed,
}

impl HistoryError {
    pub fn is_conflict(self) -> bool {
        matches!(
            self,
            Self::DifferentRoot(_)
                | Self::DifferentStorage(_)
                | Self::DifferentJob { .. }
                | Self::CurrentChanged
                | Self::HoldConflict
                | Self::UnresolvedAreas
                | Self::DifferentContext
                | Self::InputChanged
                | Self::DestinationChanged
        )
    }
}

impl fmt::Display for HistoryError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Format => out.write_str("formato ou número de passos inválido"),
            Self::PublicationCapacity => out.write_str("capacidade de publicação indisponível"),
            Self::TooLarge => out.write_str("histórico acima do limite"),
            Self::InvalidSnapshot(n) => write!(out, "fotografia {n} inválida"),
            Self::InvalidDecision(n) => write!(out, "seleção ou alteração inválida no passo {n}"),
            Self::DifferentRoot(n) => write!(out, "a raiz diverge no passo {n}"),
            Self::DifferentStorage(n) => {
                write!(out, "identidade do armazenamento incompatível no passo {n}")
            }
            Self::DifferentJob {
                step,
                job_id,
                field,
            } => {
                write!(
                    out,
                    "o passo {step} diverge na tarefa {job_id} ({})",
                    field.as_str()
                )
            }
            Self::Unavailable => out.write_str("fila ou inventário local indisponível"),
            Self::CurrentChanged => out.write_str("a fila atual diverge da última fotografia"),
            Self::InvalidHold => out.write_str("seleção de cancelamentos inválida"),
            Self::HoldConflict => {
                out.write_str("o histórico não conserva as associações e decisões esperadas")
            }
            Self::UnresolvedAreas => out.write_str(
                "áreas divergentes ou entradas adicionais. Preserve a raiz e reveja o inventário",
            ),
            Self::DifferentContext => {
                out.write_str("as fotografias não partilham a pasta, o bloqueio e a raiz")
            }
            Self::InputChanged => out.write_str("a captura de entrada mudou durante a revisão"),
            Self::DestinationChanged => out.write_str("o destino já existe ou a pasta mudou"),
            Self::FileUnavailable => {
                out.write_str("ficheiro local indisponível ou localização inválida")
            }
            Self::PublishedUnconfirmed => {
                out.write_str("o destino foi criado. Confira os ficheiros antes de repetir")
            }
        }
    }
}

impl std::error::Error for HistoryError {}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct StepSummary {
    pub interrupted: usize,
    pub cancelled: usize,
    pub requeued: usize,
    pub terminal_released: usize,
    pub remaining_areas: usize,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AreaObservation {
    Pending(AreaStatus),
    FormerNameSeen,
    FormerNameNotSeen,
}

impl AreaObservation {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Pending(status) => status.as_str(),
            Self::FormerNameSeen => "former_name_seen",
            Self::FormerNameNotSeen => "former_name_not_seen",
        }
    }
}

/// Apenas tentativas com área na fotografia inicial, ordenadas por ID.
/// O número de cada passo começa em 1. Um estado inicial não é uma transição.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AttemptHistory {
    pub job_id: u64,
    pub attempt: u32,
    pub initial: State,
    pub current: State,
    pub interrupted_at: Option<usize>,
    pub cancelled_at: Option<usize>,
    pub released_at: Option<usize>,
    pub observation: Option<AreaObservation>,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct LocalObservation {
    pub matching: usize,
    pub attention: usize,
    pub former_names_seen: usize,
    pub other_unassigned: usize,
    pub unclassified_entries: usize,
}

pub struct RecoveryHistory {
    snapshot: TrackedSnapshot,
    observed_ids: [FileId; 3],
    steps: Vec<StepSummary>,
    attempts: Vec<AttemptHistory>,
    // Nomes canónicos apenas para comparar com o inventário enumerado.
    // Nunca construir caminhos com dados declarados no histórico.
    original_names: Vec<String>,
    local: Option<LocalObservation>,
}

impl RecoveryHistory {
    fn initial(snapshot: TrackedSnapshot, observed_ids: [FileId; 3]) -> Self {
        let mut attempts = Vec::with_capacity(snapshot.binding_count());
        let mut original_names = Vec::with_capacity(snapshot.binding_count());
        for job in snapshot.jobs() {
            if let Some(area) = snapshot.tracking.areas.get(&job.id) {
                original_names.push(area.name.clone());
                attempts.push(AttemptHistory {
                    job_id: job.id,
                    attempt: job.attempts,
                    initial: job.state,
                    current: job.state,
                    interrupted_at: None,
                    cancelled_at: None,
                    released_at: None,
                    observation: None,
                });
            }
        }
        Self {
            snapshot,
            observed_ids,
            steps: Vec::new(),
            attempts,
            original_names,
            local: None,
        }
    }

    pub fn steps(&self) -> &[StepSummary] {
        &self.steps
    }
    pub fn attempts(&self) -> &[AttemptHistory] {
        &self.attempts
    }
    pub fn job_count(&self) -> usize {
        self.snapshot.jobs().len()
    }
    pub fn pending(&self) -> usize {
        self.snapshot.binding_count()
    }
    pub fn local(&self) -> Option<LocalObservation> {
        self.local
    }

    /// O único estado que passa ao passo seguinte é o que foi calculado
    /// a partir da primeira fotografia e das decisões validadas até aqui.
    fn apply(&mut self, decision: Decision) -> Result<(), HistoryError> {
        let step = self.steps.len() + 1;
        let invalid = |_| HistoryError::InvalidDecision(step);
        let mut summary = StepSummary::default();
        match decision {
            Decision::Interrupt => {
                let (ids, _) =
                    select(self.snapshot.jobs(), QueueChange::InterruptRunning).map_err(invalid)?;
                summary.interrupted = ids.len();
                for id in ids {
                    self.transition(id, State::Interrupted)?;
                }
            }
            Decision::Cancel(selected) => {
                let (ids, _) = select(
                    self.snapshot.jobs(),
                    QueueChange::CancelInterrupted(&selected),
                )
                .map_err(invalid)?;
                summary.cancelled = ids.len();
                for id in ids {
                    self.transition(id, State::Cancelled)?;
                }
            }
            Decision::Reconcile(selected) => {
                for (id, (attempt, action)) in selected {
                    let job = self.job(id)?;
                    job.check_attempt(attempt)
                        .map_err(|_| HistoryError::InvalidDecision(step))?;
                    let target = match action {
                        Action::Retry => {
                            job.validate_transition(State::Queued)
                                .map_err(|_| HistoryError::InvalidDecision(step))?;
                            summary.requeued += 1;
                            State::Queued
                        }
                        Action::Finish if job.state.is_terminal() => {
                            summary.terminal_released += 1;
                            job.state
                        }
                        _ => return Err(HistoryError::InvalidDecision(step)),
                    };
                    if self.snapshot.tracking.areas.remove(&id).is_none() {
                        return Err(HistoryError::InvalidDecision(step));
                    }
                    self.transition(id, target)?;
                }
            }
        }
        summary.remaining_areas = self.snapshot.binding_count();
        self.steps.push(summary);
        Ok(())
    }

    fn job(&mut self, id: u64) -> Result<&mut Job, HistoryError> {
        let index = self
            .snapshot
            .jobs
            .binary_search_by_key(&id, |job| job.id)
            .map_err(|_| HistoryError::InvalidDecision(self.steps.len() + 1))?;
        Ok(&mut self.snapshot.jobs[index])
    }

    fn transition(&mut self, id: u64, target: State) -> Result<(), HistoryError> {
        let step = self.steps.len() + 1;
        self.job(id)?.state = target;
        let index = self
            .attempts
            .binary_search_by_key(&id, |attempt| attempt.job_id)
            .map_err(|_| HistoryError::InvalidDecision(step))?;
        let row = &mut self.attempts[index];
        if row.current == target || target == State::Queued {
            row.released_at = Some(step);
        } else if target == State::Interrupted {
            row.interrupted_at = Some(step);
        } else {
            row.cancelled_at = Some(step);
        }
        row.current = target;
        Ok(())
    }

    fn verify(&mut self, actual: &TrackedSnapshot, ids: [FileId; 3]) -> Result<(), HistoryError> {
        let step = self.steps.len();
        if self.observed_ids[..2] != ids[..2] || self.observed_ids[2] == ids[2] {
            return Err(HistoryError::DifferentStorage(step));
        }
        if self.snapshot.tracking.root != actual.tracking.root {
            return Err(HistoryError::DifferentRoot(step));
        }
        if self.snapshot.jobs != actual.jobs || self.snapshot.tracking != actual.tracking {
            let differences = compare_snapshots(&self.snapshot, actual);
            if let Some(first) = differences.changes.first() {
                return Err(HistoryError::DifferentJob {
                    step,
                    job_id: first.job_id,
                    field: first.fields[0],
                });
            }
            // Mesmo um campo futuro sem diagnóstico próprio impede a aceitação.
            return Err(HistoryError::InvalidSnapshot(step));
        }
        self.observed_ids = ids;
        Ok(())
    }
}
