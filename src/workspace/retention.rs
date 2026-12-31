//! Um processo por raiz para saídas retidas. O orçamento é partilhado pelas filas locais.
//! O registo não prova a utilização física do disco nem sobrevive ao processo.
use super::{directory_id, inventory::FileId, OutputPlan, WorkspaceError};
use crate::recovery::MAX_RETAINED_OUTPUT_BYTES as LIMIT;
use std::collections::BTreeMap;
use std::path::Path;
use std::sync::Mutex;

mod lease;

struct Budget {
    _lease: lease::Lease,
    bytes: u64,
    holders: usize,
    blocked: bool,
}

static ACTIVE: Mutex<BTreeMap<FileId, Budget>> = Mutex::new(BTreeMap::new());

#[derive(Debug)]
pub(super) struct Reservation {
    pub(super) root: FileId,
    bytes: u64,
    pub(super) writing: bool,
}

impl Drop for Reservation {
    fn drop(&mut self) {
        // Não restaurar capacidade num registo envenenado.
        let Ok(mut active) = ACTIVE.lock() else {
            return;
        };
        let Some(total) = active.get_mut(&self.root) else {
            return;
        };
        let Some(left) = total.bytes.checked_sub(self.bytes) else {
            return;
        };
        total.blocked |= self.writing;
        total.bytes = left;
        total.holders -= 1;
        if total.holders == 0 {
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
    let path = root;
    let root = directory_id(path)?;
    {
        let mut active = ACTIVE
            .lock()
            .map_err(|_| WorkspaceError::WriteUnconfirmed)?;
        if let Some(budget) = active.get_mut(&root) {
            if budget.blocked {
                return Err(WorkspaceError::WriteUnconfirmed);
            }
            let count = budget
                .holders
                .checked_add(plans.len())
                .ok_or(WorkspaceError::QuotaExceeded)?;
            budget.bytes = budget
                .bytes
                .checked_add(bytes)
                .filter(|&n| n <= LIMIT)
                .ok_or(WorkspaceError::QuotaExceeded)?;
            budget.holders = count;
        } else {
            let lease = lease::Lease::acquire(path, root)?;
            active.insert(
                root,
                Budget {
                    _lease: lease,
                    bytes,
                    holders: plans.len(),
                    blocked: false,
                },
            );
        }
    }
    // Atribuir sem outra operação falível. Cada parcela acompanha a respetiva
    // guarda, mesmo se a publicação terminar com durabilidade incerta.
    for plan in plans {
        plan.retention = Some(Reservation {
            root,
            bytes: plan.quota.max_total_bytes,
            writing: false,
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

    #[test]
    fn another_process_cannot_reserve_the_root_until_the_last_owner_leaves() {
        use std::process::{self, Command, Stdio};
        use std::time::{Duration, Instant};
        const CHILD: &str = "BIOLAB_TEST_RETENTION_CHILD";
        const CASE: &str = "workspace::retention::tests::another_process_cannot_reserve_the_root_until_the_last_owner_leaves";
        if std::env::var_os(CHILD).is_some() {
            assert!(std::env::args().skip(1).eq(["--exact", CASE]));
            let mut plans = [plan(1)];
            let result = reserve(Path::new("areas"), plans.iter_mut());
            // Sair sem Drop. O SO deve libertar o descritor.
            process::exit(match result {
                Ok(()) => 74,
                Err(WorkspaceError::QuotaExceeded) => 75,
                Err(WorkspaceError::WriteUnconfirmed) => 76,
                Err(e) => panic!("{e}"),
            });
        }
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "process-budget").unwrap();
        let path = owner.path().join("areas");
        std::fs::create_dir(&path).unwrap();
        let probe = || {
            let mut command = Command::new(std::env::current_exe().unwrap());
            command.env_clear();
            #[cfg(windows)]
            for key in ["SystemRoot", "WINDIR"] {
                if let Some(value) = std::env::var_os(key) {
                    command.env(key, value);
                }
            }
            let mut child = command
                .args(["--exact", CASE])
                .current_dir(owner.path())
                .env(CHILD, "1")
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .spawn()
                .unwrap();
            let deadline = Instant::now() + Duration::from_secs(15);
            loop {
                match child.try_wait() {
                    Ok(Some(status)) => break status.code(),
                    Ok(None) if Instant::now() < deadline => {
                        std::thread::sleep(Duration::from_millis(10))
                    }
                    _ => {
                        let _ = child.kill();
                        let _ = child.wait();
                        panic!("sem confirmação de saída do segundo processo")
                    }
                }
            }
        };
        assert_eq!(probe(), Some(74));
        let mut batch = [plan(1), plan(1)];
        reserve(&path, batch.iter_mut()).unwrap();
        let [mut first, last] = batch;
        let mut work = TaskWorkspace::unpublished(&path).unwrap();
        let mut custody = crate::workspace::Custody::new(&work, &mut first).unwrap();
        work.defer_cleanup();
        custody
            .begin(&work, &first, "data", 1)
            .unwrap()
            .append(b"x")
            .unwrap()
            .complete()
            .unwrap();
        assert_eq!(probe(), Some(75));
        assert_eq!(std::fs::read(work.path().join("data")).unwrap(), b"x");
        custody.finish(&mut work, &first).unwrap();
        drop(first);
        assert_eq!(probe(), Some(75));
        drop(last);
        assert_eq!(probe(), Some(74));
        let mut next = [plan(LIMIT)];
        reserve(&path, next.iter_mut()).unwrap();
        drop(next);
        // A ausência do dono anterior não prova que o espaço foi recuperado.
        let old = path.join("attempt-1-2-3");
        std::fs::create_dir(&old).unwrap();
        let data = old.join("data");
        std::fs::write(&data, b"preserve").unwrap();
        assert_eq!(probe(), Some(76));
        assert_eq!(std::fs::read(&data).unwrap(), b"preserve");
        std::fs::remove_file(data).unwrap();
        std::fs::remove_dir(old).unwrap();
        assert_eq!(probe(), Some(74));
        assert_eq!(std::fs::read_dir(&path).unwrap().count(), 0);
        std::fs::remove_dir(path).unwrap();
    }
}
