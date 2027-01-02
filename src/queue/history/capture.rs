//! Leitura com o bloqueio existente. Nunca cria ficheiros, recupera a fila
//! ou interpreta uma seleção do histórico como pedido de alteração.
use super::protocol::{Decision, BOUNDARY, PREFIX, STORAGE};
use super::{
    AreaObservation, FileId, HistoryError, LocalObservation, RecoveryHistory, MAX_HISTORY_BYTES,
    MAX_HISTORY_STEPS,
};
use crate::queue::{serialize, sync_parent, AreaStatus, OpenMode, Queue, TrackedSnapshot};
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::path::Path;

/// O documento completo inclui chaves e identidades locais. Guardar apenas
/// num destino privado. Os relatórios não precisam de expor estes campos.
pub enum Capture<'a> {
    Begin,
    After {
        previous: &'a [u8],
        decision: &'a str,
    },
}

pub(super) struct Prepared<'a> {
    previous: &'a str,
    decision: &'a str,
    expected: Option<RecoveryHistory>,
}

pub(super) fn preview(path: &Path) -> Result<Queue, HistoryError> {
    Queue::open_storage(path, sync_parent, OpenMode::Preview).map_err(|_| HistoryError::Unavailable)
}

pub(super) fn identity(queue: &Queue) -> Result<[FileId; 3], HistoryError> {
    queue
        .storage_origin()
        .map(|origin| origin.observed_ids())
        .map_err(|_| HistoryError::Unavailable)
}

impl<'a> Capture<'a> {
    pub(super) fn prepare(self) -> Result<Prepared<'a>, HistoryError> {
        match self {
            Self::Begin => Ok(Prepared {
                previous: "",
                decision: "",
                expected: None,
            }),
            Self::After { previous, decision } => {
                let (mut history, body) = RecoveryHistory::decode(previous)?;
                let step = history.steps.len() + 1;
                if step > MAX_HISTORY_STEPS || decision.len() > MAX_HISTORY_BYTES {
                    return Err(HistoryError::TooLarge);
                }
                history.apply(Decision::parse(decision, step)?)?;
                Ok(Prepared {
                    previous: body,
                    decision,
                    expected: Some(history),
                })
            }
        }
    }

    /// Para o detentor de uma abertura já existente, inclusive com tarefas em curso.
    pub fn from_queue(self, queue: &Queue, root: &Path) -> Result<String, HistoryError> {
        self.prepare()?.capture(queue, root)
    }

    /// Confere todas as capturas anteriores antes de consultar a fila.
    pub fn from_path(self, path: &Path, root: &Path) -> Result<String, HistoryError> {
        let prepared = self.prepare()?;
        prepared.capture(&preview(path)?, root)
    }
}

impl Prepared<'_> {
    pub(super) fn capture(mut self, queue: &Queue, root: &Path) -> Result<String, HistoryError> {
        queue
            .check_root(root)
            .map_err(|_| HistoryError::Unavailable)?;
        queue
            .check_document()
            .map_err(|_| HistoryError::Unavailable)?;
        let ids = identity(queue)?;
        let current =
            TrackedSnapshot::from_open_queue(queue).map_err(|_| HistoryError::Unavailable)?;
        let mut count = 0;
        if let Some(history) = &mut self.expected {
            history.verify(&current, ids)?;
            count = history.steps.len();
        }
        let output = self.encode(&current, ids, count)?;
        queue
            .check_root(root)
            .map_err(|_| HistoryError::Unavailable)?;
        queue
            .check_document()
            .map_err(|_| HistoryError::Unavailable)?;
        Ok(output)
    }

    pub(super) fn check_capacity(&self) -> Result<usize, HistoryError> {
        let expected = self.expected.as_ref().ok_or(HistoryError::Format)?;
        let mut ids = expected.observed_ids;
        // A identidade do documento novo só existe depois da substituição.
        // Reservar o maior comprimento possível no mesmo volume.
        ids[2].1 = u64::MAX;
        self.encode(&expected.snapshot, ids, expected.steps.len())
            .map(|encoded| encoded.len())
    }

    pub(super) fn encode(
        &self,
        current: &TrackedSnapshot,
        ids: [FileId; 3],
        count: usize,
    ) -> Result<String, HistoryError> {
        let document = current
            .tracking
            .encode(&serialize(current.jobs()))
            .map_err(|_| HistoryError::Unavailable)?;
        let [parent, lock, file] = ids;
        let mut output = format!("{PREFIX}{count}\n");
        let storage = format!(
            "{STORAGE}{}\t{}\t{}\t{}\t{}\t{}\n",
            parent.0, parent.1, lock.0, lock.1, file.0, file.1
        );
        let mut length = output.len() + self.previous.len() + storage.len() + document.len();
        if count > 0 {
            length += BOUNDARY.len() + self.decision.len() + 1;
        }
        if length > MAX_HISTORY_BYTES {
            return Err(HistoryError::TooLarge);
        }
        output.reserve_exact(length - output.len());
        output.push_str(self.previous);
        if count > 0 {
            writeln!(output, "{BOUNDARY}{}", self.decision).expect("texto em memória");
        }
        output.push_str(&storage);
        output.push_str(&document);
        Ok(output)
    }
}

impl RecoveryHistory {
    /// Uma única observação da raiz, sob o bloqueio da fila. Um nome antigo
    /// observado outra vez não estabelece a identidade do objeto atual.
    pub fn inspect_current(self, path: &Path, root: &Path) -> Result<Self, HistoryError> {
        let queue = preview(path)?;
        self.inspect_locked(&queue, || {
            queue
                .inspect_areas(root)
                .map_err(|_| HistoryError::Unavailable)
        })
    }

    pub(super) fn inspect_locked(
        mut self,
        queue: &Queue,
        inspect: impl FnOnce() -> Result<crate::queue::RecoveryReport, HistoryError>,
    ) -> Result<Self, HistoryError> {
        if identity(queue)? != self.observed_ids
            || queue.jobs() != self.snapshot.jobs()
            || queue.tracking() != Some(&self.snapshot.tracking)
        {
            return Err(HistoryError::CurrentChanged);
        }
        let report = inspect()?;
        queue
            .check_document()
            .map_err(|_| HistoryError::CurrentChanged)?;
        let mut remaining = report
            .areas
            .iter()
            .map(|area| (area.name.as_str(), area.status))
            .collect::<BTreeMap<_, _>>();
        let mut local = LocalObservation {
            unclassified_entries: report.unclassified_entries,
            ..LocalObservation::default()
        };
        for (row, name) in self.attempts.iter_mut().zip(&self.original_names) {
            let status = remaining.remove(name.as_str());
            row.observation = Some(match (row.released_at, status) {
                (Some(_), None) => AreaObservation::FormerNameNotSeen,
                (Some(_), Some(AreaStatus::Unassigned)) => {
                    local.former_names_seen += 1;
                    AreaObservation::FormerNameSeen
                }
                (None, Some(value)) if value != AreaStatus::Unassigned => {
                    if value == AreaStatus::MetadataMatchUnverified {
                        local.matching += 1;
                    } else {
                        local.attention += 1;
                    }
                    AreaObservation::Pending(value)
                }
                _ => return Err(HistoryError::CurrentChanged),
            });
        }
        local.other_unassigned = remaining.len();
        self.local = Some(local);
        Ok(self)
    }
}
