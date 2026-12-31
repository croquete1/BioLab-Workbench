//! Conteúdo conservado por todas as filas desta raiz no processo.
//! O registo não prova a utilização física do disco nem sobrevive ao processo.
use super::{directory_id, inventory::FileId, OutputPlan, WorkspaceError};
use crate::recovery::MAX_RETAINED_OUTPUT_BYTES as LIMIT;
use std::collections::BTreeMap;
use std::path::Path;
use std::sync::Mutex;

static ACTIVE: Mutex<BTreeMap<FileId, u64>> = Mutex::new(BTreeMap::new());

#[derive(Debug)]
pub(super) struct Reservation {
    pub(super) root: FileId,
    bytes: u64,
}

impl Drop for Reservation {
    fn drop(&mut self) {
        if self.bytes == 0 {
            return;
        }
        // Não restaurar capacidade num registo envenenado.
        let Ok(mut active) = ACTIVE.lock() else {
            return;
        };
        let Some(total) = active.get_mut(&self.root) else {
            return;
        };
        let Some(left) = total.checked_sub(self.bytes) else {
            return;
        };
        *total = left;
        if left == 0 {
            active.remove(&self.root);
        }
    }
}

pub(crate) fn reserve<'a>(
    root: &Path,
    plans: impl Iterator<Item = &'a mut OutputPlan>,
) -> Result<(), WorkspaceError> {
    let plans: Vec<_> = plans.collect();
    if plans.is_empty() {
        return Ok(());
    }
    let bytes = plans.iter().try_fold(0_u64, |sum, plan| {
        sum.checked_add(plan.quota.max_total_bytes)
            .filter(|&n| n <= LIMIT && plan.retention.is_none())
            .ok_or(WorkspaceError::QuotaExceeded)
    })?;
    let root = directory_id(root)?;
    if bytes != 0 {
        let mut active = ACTIVE
            .lock()
            .map_err(|_| WorkspaceError::WriteUnconfirmed)?;
        let current = active.get(&root).copied().unwrap_or_default();
        let total = current
            .checked_add(bytes)
            .filter(|&n| n <= LIMIT)
            .ok_or(WorkspaceError::QuotaExceeded)?;
        active.insert(root, total);
    }
    // Atribuir sem outra operação falível. Cada parcela acompanha a respetiva
    // guarda, mesmo se a publicação terminar com durabilidade incerta.
    for plan in plans {
        plan.retention = Some(Reservation {
            root,
            bytes: plan.quota.max_total_bytes,
        });
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::workspace::{Quota, TaskWorkspace};

    fn plan(max_total_bytes: u64) -> OutputPlan {
        OutputPlan::new(
            &["data"],
            Quota {
                max_files: 1,
                max_total_bytes,
                max_entries: 2,
            },
        )
        .unwrap()
    }

    #[test]
    fn concurrent_batches_share_one_root_until_each_reservation_is_released() {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "aggregate").unwrap();
        let root = owner.path();
        let id = directory_id(root).unwrap();
        let start = Mutex::new(());
        let mut winners = std::thread::scope(|scope| {
            let release = start.lock().unwrap();
            let callers: Vec<_> = (0..4)
                .map(|_| {
                    scope.spawn(|| {
                        let mut batch = [plan(1), plan(LIMIT - 1)];
                        drop(start.lock().unwrap());
                        match reserve(root, batch.iter_mut()) {
                            Ok(()) => Some(batch),
                            Err(WorkspaceError::QuotaExceeded) => {
                                assert!(batch.iter().all(|plan| plan.retention.is_none()));
                                None
                            }
                            Err(e) => panic!("{e}"),
                        }
                    })
                })
                .collect();
            drop(release);
            callers
                .into_iter()
                .filter_map(|t| t.join().unwrap())
                .collect::<Vec<_>>()
        });
        assert_eq!(winners.len(), 1);
        let [one, rest] = winners.pop().unwrap();
        drop(one);
        let alias = root.join(".");
        let mut denied = [plan(1), plan(1)];
        assert!(matches!(
            reserve(&alias, denied.iter_mut()),
            Err(WorkspaceError::QuotaExceeded)
        ));
        let mut exact = [plan(0), plan(1)];
        reserve(&alias, exact.iter_mut()).unwrap();
        drop(rest);
        drop(exact);
        assert!(!ACTIVE.lock().unwrap().contains_key(&id));
    }
}
