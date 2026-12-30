//! Leitura local das áreas referidas pela fila. A comparação é passiva e
//! a única origem de nomes para o sistema de ficheiros é a enumeração local.

use super::tracked::Tracking;
use super::{Job, Queue, State, TrackedSnapshot};
use crate::workspace::inventory::{scan_root, RootScan};
use crate::workspace::{WorkspaceError, WorkspaceMarkerStatus};
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AreaStatus {
    MetadataMatchUnverified,
    MetadataChanged,
    AreaNotSeen,
    MarkerMissing,
    UnsafeOrChanged,
    Unobservable,
    Unassigned,
}

impl AreaStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::MetadataMatchUnverified => "metadata_match_unverified",
            Self::MetadataChanged => "metadata_changed",
            Self::AreaNotSeen => "area_not_seen",
            Self::MarkerMissing => "marker_missing",
            Self::UnsafeOrChanged => "unsafe_or_changed",
            Self::Unobservable => "unobservable",
            Self::Unassigned => "unassigned",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AttemptInfo {
    pub job_id: u64,
    pub attempt: u32,
    pub state: State,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AreaReview {
    pub name: String,
    pub attempt: Option<AttemptInfo>,
    pub status: AreaStatus,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecoveryReport {
    pub job_count: usize,
    pub running: usize,
    pub interrupted: usize,
    pub pending_terminal: usize,
    pub matching_metadata: usize,
    pub unassigned: usize,
    pub unclassified_entries: usize,
    /// Primeiro as tentativas por ID, depois as restantes entradas por nome.
    pub areas: Vec<AreaReview>,
}

pub(super) fn describe_scan(
    jobs: &[Job],
    tracking: &Tracking,
    mut scan: RootScan,
) -> RecoveryReport {
    let mut result = RecoveryReport {
        job_count: jobs.len(),
        running: 0,
        interrupted: 0,
        pending_terminal: 0,
        matching_metadata: 0,
        unassigned: 0,
        unclassified_entries: scan.unclassified_entries,
        areas: Vec::with_capacity(tracking.areas.len()),
    };
    for job in jobs {
        let Some(binding) = tracking.areas.get(&job.id) else {
            continue;
        };
        match job.state {
            State::Running => result.running += 1,
            State::Interrupted => result.interrupted += 1,
            _ => result.pending_terminal += 1,
        }
        let status = match scan.candidates.remove(&binding.name) {
            None => AreaStatus::AreaNotSeen,
            Some(Ok(stamp)) if stamp == binding.stamp => {
                result.matching_metadata += 1;
                AreaStatus::MetadataMatchUnverified
            }
            Some(Ok(_)) => AreaStatus::MetadataChanged,
            Some(Err(WorkspaceMarkerStatus::Missing)) => AreaStatus::MarkerMissing,
            Some(Err(WorkspaceMarkerStatus::UnsafeOrChanged)) => AreaStatus::UnsafeOrChanged,
            Some(Err(_)) => AreaStatus::Unobservable,
        };
        result.areas.push(AreaReview {
            name: binding.name.clone(),
            attempt: Some(AttemptInfo {
                job_id: job.id,
                attempt: job.attempts,
                state: job.state,
            }),
            status,
        });
    }
    result.unassigned = scan.candidates.len();
    result
        .areas
        .extend(scan.candidates.into_keys().map(|name| AreaReview {
            name,
            attempt: None,
            status: AreaStatus::Unassigned,
        }));
    result
}

impl TrackedSnapshot {
    /// Conferir a fotografia completa, sem abrir a fila, ler saídas ou confirmar a sua origem.
    pub fn inspect_areas(&self, root: &Path) -> Result<RecoveryReport, WorkspaceError> {
        let scan = scan_root(root, Some(self.tracking.root))?;
        Ok(describe_scan(&self.jobs, &self.tracking, scan))
    }
}

impl Queue {
    /// Conferir a abertura atual. Uma fila legada nunca infere uma associação por nome.
    pub fn inspect_areas(&self, root: &Path) -> Result<RecoveryReport, WorkspaceError> {
        let tracking = self.tracking().ok_or(WorkspaceError::InvalidRoot)?;
        self.check_document()
            .map_err(|_| WorkspaceError::IdentityChanged)?;
        let scan = scan_root(root, Some(tracking.root))?;
        Ok(describe_scan(&self.jobs, tracking, scan))
    }
}
