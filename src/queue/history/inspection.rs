//! Uma só abertura para o que mudou na fila e para as áreas observáveis.
//! Os nomes do histórico só servem de chave na enumeração da raiz atual.
use super::{
    comparison::position, AreaStatus, HistoryChange, HistoryComparison, HistoryError,
    LocalObservation, RecoveryHistory, TrackedSnapshot,
};
use crate::queue::RecoveryReport;
use crate::recovery::AttemptId;
use std::collections::BTreeMap;
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PreviousName {
    /// O nome anterior apareceu na enumeração e já não tem associação.
    Unassigned,
    /// O nome consta de outra associação. A pasta pode até estar ausente.
    Reassigned(AttemptId),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InspectedJob {
    /// Campos vazios indicam que a tarefa só figura por ter uma observação local.
    pub record: HistoryChange,
    /// Estado observado para a associação da fila atual.
    pub area: Option<AreaStatus>,
    pub previous_name: Option<PreviousName>,
}

impl InspectedJob {
    pub fn needs_attention(&self) -> bool {
        self.previous_name.is_some()
            || self
                .area
                .is_some_and(|s| s != AreaStatus::MetadataMatchUnverified)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecoveryInspection {
    pub comparison: HistoryComparison,
    pub local: LocalObservation,
    pub reassigned_names: usize,
    /// União de alterações, associações atuais e nomes anteriores a conferir.
    /// Um máximo de duas filas completas, uma linha por ID.
    pub jobs: Vec<InspectedJob>,
}

impl RecoveryHistory {
    /// Compara mesmo que a fila tenha mudado. Não prolonga o histórico e
    /// não equivale à validação estrita de 'inspect_current'.
    pub fn inspect_comparison(
        &self,
        path: &Path,
        root: &Path,
    ) -> Result<RecoveryInspection, HistoryError> {
        self.read_current(path, root, |queue, current, comparison| {
            let report = queue
                .inspect_areas(root)
                .map_err(|_| HistoryError::Unavailable)?;
            Ok(self.combine(current, comparison, report))
        })
    }

    fn combine(
        &self,
        current: &TrackedSnapshot,
        comparison: HistoryComparison,
        report: RecoveryReport,
    ) -> RecoveryInspection {
        let mut local = LocalObservation {
            matching: report.matching_metadata,
            attention: comparison.after_areas - report.matching_metadata,
            unclassified_entries: report.unclassified_entries,
            ..LocalObservation::default()
        };
        let mut reassigned_names = 0;
        let mut rows = BTreeMap::new();
        let entry = |job_id| InspectedJob {
            record: HistoryChange {
                job_id,
                before: position(&self.snapshot, job_id),
                after: position(current, job_id),
                fields: Vec::new(),
            },
            area: None,
            previous_name: None,
        };
        for change in &comparison.changes {
            rows.insert(
                change.job_id,
                InspectedJob {
                    record: change.clone(),
                    area: None,
                    previous_name: None,
                },
            );
        }
        let mut earlier = self
            .original_names
            .iter()
            .zip(&self.attempts)
            .map(|(name, attempt)| (name.as_str(), attempt))
            .collect::<BTreeMap<_, _>>();
        for area in report.areas {
            let assigned = area.attempt.map(|a| AttemptId {
                job_id: a.job_id,
                attempt: a.attempt,
            });
            if let Some(id) = assigned {
                rows.entry(id.job_id)
                    .or_insert_with(|| entry(id.job_id))
                    .area = Some(area.status);
            }
            let Some(old) = earlier.remove(area.name.as_str()) else {
                if assigned.is_none() {
                    local.other_unassigned += 1;
                }
                continue;
            };
            let former = match assigned {
                Some(id)
                    if old.released_at.is_none()
                        && (old.job_id, old.attempt) == (id.job_id, id.attempt) =>
                {
                    continue
                }
                Some(id) => {
                    reassigned_names += 1;
                    PreviousName::Reassigned(id)
                }
                None => {
                    local.former_names_seen += 1;
                    PreviousName::Unassigned
                }
            };
            rows.entry(old.job_id)
                .or_insert_with(|| entry(old.job_id))
                .previous_name = Some(former);
        }
        RecoveryInspection {
            comparison,
            local,
            reassigned_names,
            jobs: rows.into_values().collect(),
        }
    }
}
