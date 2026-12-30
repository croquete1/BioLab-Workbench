//! Diagnóstico de reaberturas divergentes. Só revela o ID local e as
//! categorias afetadas, sem os valores anteriores nem os recebidos.
use super::{recovered_state, Binding, Job, QueueError, TrackedSnapshot};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ChangedField {
    Missing,
    Added,
    Key,
    Adapter,
    State,
    Attempt,
    AreaAdded,
    AreaMissing,
    AreaName,
    Directory,
    Marker,
    MarkerBytes,
}

impl ChangedField {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Missing => "missing",
            Self::Added => "added",
            Self::Key => "key",
            Self::Adapter => "adapter",
            Self::State => "state",
            Self::Attempt => "attempt",
            Self::AreaAdded => "area_added",
            Self::AreaMissing => "area_missing",
            Self::AreaName => "area_name",
            Self::Directory => "directory",
            Self::Marker => "marker",
            Self::MarkerBytes => "marker_bytes",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JobDifference {
    pub job_id: u64,
    pub fields: Vec<ChangedField>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReopeningDifferences {
    pub before_jobs: usize,
    pub after_jobs: usize,
    pub root_changed: bool,
    pub changes: Vec<JobDifference>,
}

impl ReopeningDifferences {
    pub fn is_consistent(&self) -> bool {
        !self.root_changed && self.changes.is_empty()
    }
}

fn fields(
    previous: &Job,
    current: &Job,
    left: Option<&Binding>,
    right: Option<&Binding>,
) -> Vec<ChangedField> {
    use ChangedField::*;
    let mut result = Vec::new();
    if previous.key != current.key {
        result.push(Key);
    }
    if previous.adapter_id != current.adapter_id {
        result.push(Adapter);
    }
    if previous.state != current.state {
        result.push(State);
    }
    // O parser já exige que a tentativa do registo coincida com a da tarefa.
    if previous.attempts != current.attempts {
        result.push(Attempt);
    }
    match (left, right) {
        (None, None) => {}
        (None, Some(_)) => result.push(AreaAdded),
        (Some(_), None) => result.push(AreaMissing),
        (Some(a), Some(b)) => {
            if a.name != b.name {
                result.push(AreaName);
            }
            if a.stamp.directory != b.stamp.directory {
                result.push(Directory);
            }
            if a.stamp.marker != b.stamp.marker {
                result.push(Marker);
            }
            if a.stamp.marker_bytes != b.stamp.marker_bytes {
                result.push(MarkerBytes);
            }
        }
    }
    result
}

/// Valida os dois documentos completos antes de produzir uma lista ordenada.
/// Um ID ausente ou novo não é comparado com a tarefa que ocupa a mesma linha.
pub fn describe_tracked_reopening(bytes: &[u8]) -> Result<ReopeningDifferences, QueueError> {
    let (mut expected, after) = TrackedSnapshot::parse_pair(bytes)?;
    for job in &mut expected.jobs {
        job.state = recovered_state(job.state);
    }
    Ok(compare_snapshots(&expected, &after))
}

pub(super) fn compare_snapshots(
    before: &TrackedSnapshot,
    after: &TrackedSnapshot,
) -> ReopeningDifferences {
    let mut changes = Vec::new();
    let mut remaining = after.jobs.iter().peekable();
    for previous in &before.jobs {
        let job_id = previous.id;
        while let Some(added) = remaining.next_if(|job| job.id < job_id) {
            changes.push(JobDifference {
                job_id: added.id,
                fields: vec![ChangedField::Added],
            });
        }
        let fields = match remaining.next_if(|job| job.id == job_id) {
            None => vec![ChangedField::Missing],
            Some(current) => fields(
                previous,
                current,
                before.tracking.areas.get(&job_id),
                after.tracking.areas.get(&job_id),
            ),
        };
        if !fields.is_empty() {
            changes.push(JobDifference { job_id, fields });
        }
    }
    changes.extend(remaining.map(|job| JobDifference {
        job_id: job.id,
        fields: vec![ChangedField::Added],
    }));
    ReopeningDifferences {
        before_jobs: before.jobs.len(),
        after_jobs: after.jobs.len(),
        root_changed: before.tracking.root != after.tracking.root,
        changes,
    }
}
