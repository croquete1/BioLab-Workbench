//! Diferenças entre as duas últimas fotografias, sem pressupor uma
//! reabertura ou aplicar ao disco uma transição sugerida pelos dados.
use super::{
    capture, Action, ChangedField, Decision, FileId, HistoryError, RecoveryHistory, State,
};
use crate::queue::{diff::compare_snapshots, Queue, TrackedSnapshot};
use std::collections::BTreeMap;
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ComparisonKind {
    Unchanged,
    SameContentsNewIdentity,
    SameIdentityNewContents,
    CompatibleInterruption,
    CompatibleCancellation,
    CompatibleReconciliation,
    OtherChanges,
}

impl ComparisonKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Unchanged => "unchanged",
            Self::SameContentsNewIdentity => "same_contents_new_identity",
            Self::SameIdentityNewContents => "same_identity_new_contents",
            Self::CompatibleInterruption => "compatible_interruption",
            Self::CompatibleCancellation => "compatible_cancellation",
            Self::CompatibleReconciliation => "compatible_reconciliation",
            Self::OtherChanges => "other_changes",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct JobPosition {
    pub state: State,
    pub attempt: u32,
}

pub(super) fn position(snapshot: &TrackedSnapshot, id: u64) -> Option<JobPosition> {
    let jobs = snapshot.jobs();
    let index = jobs.binary_search_by_key(&id, |job| job.id).ok()?;
    Some(JobPosition {
        state: jobs[index].state,
        attempt: jobs[index].attempts,
    })
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HistoryChange {
    pub job_id: u64,
    pub before: Option<JobPosition>,
    pub after: Option<JobPosition>,
    pub fields: Vec<ChangedField>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HistoryComparison {
    pub compared_with_current: bool,
    pub kind: ComparisonKind,
    pub before_jobs: usize,
    pub after_jobs: usize,
    pub before_areas: usize,
    pub after_areas: usize,
    pub document_identity_changed: bool,
    pub changes: Vec<HistoryChange>,
}

// A primeira divergência limita as hipóteses. Só a projeção integral da
// mesma regra usada pelo verificador pode aceitar uma delas.
fn hypothesis(changes: &[HistoryChange]) -> Option<(Decision, ComparisonKind)> {
    use ComparisonKind::*;
    let first = changes.first()?;
    match (first.before?.state, first.after?.state) {
        (State::Running, State::Interrupted) => Some((Decision::Interrupt, CompatibleInterruption)),
        (State::Interrupted, State::Cancelled) => {
            let ids = changes
                .iter()
                .map(|row| Some((row.job_id, row.before?.attempt)))
                .collect::<Option<Vec<_>>>()?;
            Some((Decision::Cancel(ids), CompatibleCancellation))
        }
        _ => {
            let mut selected = BTreeMap::new();
            for row in changes {
                let action = match row.after?.state {
                    State::Queued => Action::Retry,
                    state if state.is_terminal() => Action::Finish,
                    _ => return None,
                };
                selected.insert(row.job_id, (row.before?.attempt, action));
            }
            Some((Decision::Reconcile(selected), CompatibleReconciliation))
        }
    }
}

impl RecoveryHistory {
    /// Comparar apenas as fotografias finais. Uma forma compatível não
    /// comprova uma origem comum, a ordem, a causa ou a execução de um passo.
    pub fn compare_last(&self, other: &Self) -> Result<HistoryComparison, HistoryError> {
        self.compare_snapshot(&other.snapshot, other.observed_ids, false)
    }

    /// Comparação sem interrupção implícita e sem ler os ficheiros das áreas.
    pub fn compare_current(
        &self,
        path: &Path,
        root: &Path,
    ) -> Result<HistoryComparison, HistoryError> {
        self.read_current(path, root, |_, _, comparison| Ok(comparison))
    }

    pub(super) fn read_current<T>(
        &self,
        path: &Path,
        root: &Path,
        read: impl FnOnce(&Queue, &TrackedSnapshot, HistoryComparison) -> Result<T, HistoryError>,
    ) -> Result<T, HistoryError> {
        let queue = capture::preview(path)?;
        queue
            .check_root(root)
            .map_err(|_| HistoryError::DifferentContext)?;
        let ids = capture::identity(&queue)?;
        let current =
            TrackedSnapshot::from_open_queue(&queue).map_err(|_| HistoryError::Unavailable)?;
        let comparison = self.compare_snapshot(&current, ids, true)?;
        let result = read(&queue, &current, comparison)?;
        queue
            .check_document()
            .map_err(|_| HistoryError::CurrentChanged)?;
        queue
            .check_root(root)
            .map_err(|_| HistoryError::DifferentContext)?;
        Ok(result)
    }

    fn compare_snapshot(
        &self,
        current: &TrackedSnapshot,
        ids: [FileId; 3],
        compared_with_current: bool,
    ) -> Result<HistoryComparison, HistoryError> {
        if self.observed_ids[..2] != ids[..2]
            || self.snapshot.tracking.root != current.tracking.root
        {
            return Err(HistoryError::DifferentContext);
        }
        let diff = compare_snapshots(&self.snapshot, current);
        let changes = diff
            .changes
            .into_iter()
            .map(|row| HistoryChange {
                job_id: row.job_id,
                before: position(&self.snapshot, row.job_id),
                after: position(current, row.job_id),
                fields: row.fields,
            })
            .collect::<Vec<_>>();
        let document_identity_changed = self.observed_ids[2] != ids[2];
        let equal =
            self.snapshot.jobs == current.jobs && self.snapshot.tracking == current.tracking;
        let kind = match (document_identity_changed, equal) {
            (false, true) => ComparisonKind::Unchanged,
            (true, true) => ComparisonKind::SameContentsNewIdentity,
            (false, false) => ComparisonKind::SameIdentityNewContents,
            (true, false) => self
                .compatible_step(&changes, current, ids)
                .unwrap_or(ComparisonKind::OtherChanges),
        };
        Ok(HistoryComparison {
            compared_with_current,
            kind,
            before_jobs: diff.before_jobs,
            after_jobs: diff.after_jobs,
            before_areas: self.pending(),
            after_areas: current.binding_count(),
            document_identity_changed,
            changes,
        })
    }

    fn compatible_step(
        &self,
        changes: &[HistoryChange],
        current: &TrackedSnapshot,
        ids: [FileId; 3],
    ) -> Option<ComparisonKind> {
        let (decision, kind) = hypothesis(changes)?;
        let mut projection = Self::initial(self.snapshot.clone(), self.observed_ids);
        projection.apply(decision).ok()?;
        projection.verify(current, ids).ok()?;
        Some(kind)
    }
}
