//! Conferência administrativa após perda de custódia. A referência vem
//! do operador, nunca é inferida da última captura. Não lê saídas nem
//! cria um recibo de limpeza ou de libertação.
use super::{capture::preview, chain, files::Input, ChainRelation, HistoryError, RecoveryHistory};
use crate::queue::{State, MAX_ATTEMPTS, MAX_JOBS, MAX_JOB_ID};
use crate::workspace::inventory::{review_root, FileId, ReviewScan};
use std::collections::BTreeMap;
use std::path::Path;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RecoveryHold {
    pub previous_steps: usize,
    pub new_steps: usize,
    pub newly_interrupted: usize,
    pub newly_cancelled: usize,
    pub interrupted: usize,
    pub pending_terminal: usize,
    pub retained_bindings: usize,
}

use HistoryError::{HoldConflict, InvalidHold, Unavailable};

/// Conferir duas capturas locais contra a mesma fila bloqueada. A primeira
/// tem de ser uma referência conservada à parte antes das decisões em
/// causa. Uma lista vazia espera apenas a interrupção das tarefas em curso.
pub fn check_recovery_hold(
    reference: &Path,
    evidence: &Path,
    path: &Path,
    root: &Path,
    expected_cancellations: &[(u64, u32)],
) -> Result<RecoveryHold, HistoryError> {
    if expected_cancellations.len() > MAX_JOBS {
        return Err(InvalidHold);
    }
    let mut expected = BTreeMap::new();
    for &(id, attempt) in expected_cancellations {
        if !(1..=MAX_JOB_ID).contains(&id)
            || !(1..=MAX_ATTEMPTS).contains(&attempt)
            || expected.insert(id, attempt).is_some()
        {
            return Err(InvalidHold);
        }
    }

    let queue = preview(path)?;
    queue.check_root(root).map_err(|_| Unavailable)?;
    let tracking = queue.tracking().ok_or(Unavailable)?;
    let id = tracking.root;
    let before = Input::outside(reference, id)?;
    let after = Input::outside(evidence, id)?;
    let (previous, prefix) = RecoveryHistory::decode(&before.bytes)?;
    let (history, body) = RecoveryHistory::decode(&after.bytes)?;
    if chain::relation(prefix, body).0 != ChainRelation::Extended
        || previous.pending() == 0
        || previous.snapshot.tracking != history.snapshot.tracking
    {
        return Err(HoldConflict);
    }
    let hold = history.associations_since(previous.steps.len(), &expected)?;
    let root = std::path::absolute(root).map_err(|_| Unavailable)?;
    queue
        .check_document()
        .map_err(|_| HistoryError::CurrentChanged)?;
    let scan = review_root(&root, id).map_err(|_| Unavailable)?;
    let observed = history.inspect_locked(&queue, || {
        Ok(crate::queue::review::describe_scan(
            queue.jobs(),
            tracking,
            scan.inventory.clone(),
        ))
    })?;
    let local = observed.local().ok_or(Unavailable)?;
    if local.matching != hold.retained_bindings
        || local.attention != 0
        || local.former_names_seen != 0
        || local.other_unassigned != 0
        || local.unclassified_entries != 0
    {
        return Err(HistoryError::UnresolvedAreas);
    }
    confirm_inventory(&root, id, &scan, || {
        before.verify(id)?;
        after.verify(id)?;
        Ok(())
    })?;
    queue.check_root(&root).map_err(|_| Unavailable)?;
    queue
        .check_document()
        .map_err(|_| HistoryError::CurrentChanged)?;
    Ok(hold)
}

// Conservar as referências apenas depois de excluir entradas alheias.
// As leituras das duas capturas podem demorar. Uma alteração observada
// nesse intervalo invalida o relatório, mesmo com as mesmas contagens.
fn confirm_inventory(
    root: &Path,
    id: FileId,
    first: &ReviewScan,
    verify_inputs: impl FnOnce() -> Result<(), HistoryError>,
) -> Result<(), HistoryError> {
    let _references = first.retain(root, id).map_err(|_| Unavailable)?;
    verify_inputs()?;
    if review_root(root, id).map_err(|_| Unavailable)? != *first {
        return Err(HistoryError::UnresolvedAreas);
    }
    Ok(())
}

#[test]
fn a_replaced_area_during_archive_verification_invalidates_the_hold() {
    use crate::workspace::{directory_id, TaskWorkspace, OWNER_MARKER};
    use std::fs;

    let session = TaskWorkspace::create(&std::env::temp_dir(), "hold").unwrap();
    let root = session.path().join("areas");
    fs::create_dir(&root).unwrap();
    let id = directory_id(&root).unwrap();
    let original = TaskWorkspace::create(&root, "attempt").unwrap();
    let area = original.path();
    let parked = session.path().join("saved");
    let first = review_root(&root, id).unwrap();
    assert_eq!(first.inventory.candidates.len(), 1);
    confirm_inventory(&root, id, &first, || Ok(())).unwrap();
    assert_eq!(
        confirm_inventory(&root, id, &first, || Err(HistoryError::InputChanged)),
        Err(HistoryError::InputChanged)
    );
    let result = confirm_inventory(&root, id, &first, || {
        fs::rename(area, &parked).unwrap();
        fs::create_dir(area).unwrap();
        fs::copy(parked.join(OWNER_MARKER), area.join(OWNER_MARKER)).unwrap();
        Ok(())
    });
    assert_eq!(result, Err(HistoryError::UnresolvedAreas));
    assert_eq!(
        fs::read(area.join(OWNER_MARKER)).unwrap(),
        fs::read(parked.join(OWNER_MARKER)).unwrap()
    );
    fs::remove_file(area.join(OWNER_MARKER)).unwrap();
    fs::remove_dir(area).unwrap();
    fs::rename(parked, area).unwrap();
    original.finish().unwrap();
    session.finish().unwrap();
}

impl RecoveryHistory {
    fn associations_since(
        &self,
        start: usize,
        expected: &BTreeMap<u64, u32>,
    ) -> Result<RecoveryHold, HistoryError> {
        let steps = self.steps.get(start..).ok_or(HoldConflict)?;
        if steps.is_empty()
            || steps
                .iter()
                .any(|s| s.requeued != 0 || s.terminal_released != 0)
        {
            return Err(HoldConflict);
        }
        let mut interrupted = 0;
        let mut pending_terminal = 0;
        let mut cancelled = 0;
        for row in &self.attempts {
            if row.released_at.is_some() {
                continue;
            }
            if row.cancelled_at.is_some_and(|step| step > start) {
                if expected.get(&row.job_id) != Some(&row.attempt) {
                    return Err(HoldConflict);
                }
                cancelled += 1;
            }
            match row.current {
                State::Interrupted => interrupted += 1,
                state if state.is_terminal() => pending_terminal += 1,
                _ => return Err(HoldConflict),
            }
        }
        if cancelled != expected.len() || interrupted + pending_terminal != self.pending() {
            return Err(HoldConflict);
        }
        Ok(RecoveryHold {
            previous_steps: start,
            new_steps: steps.len(),
            newly_interrupted: steps.iter().map(|step| step.interrupted).sum(),
            newly_cancelled: cancelled,
            interrupted,
            pending_terminal,
            retained_bindings: self.pending(),
        })
    }
}
