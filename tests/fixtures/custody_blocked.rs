//! Prova adicional de falha de remoção pelo SO. Exige Linux sem privilégios
//! de escrita sobre diretórios protegidos ou Windows com partilha de ficheiros.
#![forbid(unsafe_code)]

use biolab_core::queue::{AreaStatus, ProcessCleanup, Queue, State};
use biolab_core::recovery::ReleaseError;
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, WorkspaceError, OWNER_MARKER};
use std::fs;
use std::path::Path;

#[cfg(windows)]
fn with_blocked_unlink<T>(file: &Path, operation: impl FnOnce() -> T) -> T {
    use std::os::windows::fs::OpenOptionsExt;
    const FILE_SHARE_READ: u32 = 1;
    let handle = fs::OpenOptions::new()
        .read(true)
        .share_mode(FILE_SHARE_READ)
        .open(file)
        .unwrap();
    let result = operation();
    drop(handle);
    result
}

#[cfg(target_os = "linux")]
fn with_blocked_unlink<T>(file: &Path, operation: impl FnOnce() -> T) -> T {
    use std::os::unix::fs::PermissionsExt;
    // Alterar apenas o diretório criado pela própria fixture. Conservar
    // o descritor para repor as permissões no mesmo objeto, mesmo em pânico.
    struct Restore(fs::File, fs::Permissions);
    impl Drop for Restore {
        fn drop(&mut self) {
            let _ = self.0.set_permissions(self.1.clone());
        }
    }

    let dir = fs::File::open(file.parent().unwrap()).unwrap();
    let original = dir.metadata().unwrap().permissions();
    let restricted = fs::Permissions::from_mode(original.mode() & !0o222);
    let restore = Restore(dir, original);
    restore.0.set_permissions(restricted).unwrap();
    let result = operation();
    restore.0.set_permissions(restore.1.clone()).unwrap();
    result
}

#[test]
fn operating_system_refusal_never_publishes_a_prefix() {
    for blocked in [0, 1] {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "blocked-removal").unwrap();
        let base = root.path().to_owned();
        let path = base.join("queue.tsv");
        let mut queue = Queue::open(&path).unwrap();
        queue
            .submit_batch(&[("a", "fixture"), ("b", "fixture")])
            .unwrap();
        let mut prepare = |id| {
            let directory = base.join(format!("case-{id}"));
            fs::create_dir(&directory).unwrap();
            let job = queue.get(id).unwrap().clone();
            let quota = Quota {
                max_files: 1,
                max_total_bytes: 3,
                max_entries: 3,
            };
            let plan = OutputPlan::new(&["out/item"], quota).unwrap();
            let mut owner = queue.start_custodied(&job, &directory, plan).unwrap();
            owner.write_output(&queue, "out/item", b"own").unwrap();
            let area = fs::read_dir(directory)
                .unwrap()
                .next()
                .unwrap()
                .unwrap()
                .path();
            (owner, area)
        };
        let (mut first, a) = prepare(1);
        let (mut second, b) = prepare(2);
        let areas = [a, b];
        queue.interrupt_batch(&[1, 2]).unwrap();
        let before = fs::read(&path).unwrap();
        let file = areas[blocked].join("out/item");
        // Sem processo produtor nesta prova. As duas árvores estão vazias.
        let empty = ProcessCleanup::ConfirmedEmpty;
        let batch = vec![
            (first.recovery(&queue).unwrap(), empty),
            (second.recovery(&queue).unwrap(), empty),
        ];
        let result = with_blocked_unlink(&file, || queue.recover_custodied(batch));
        let error = refusal(result);
        assert_eq!(fs::read(&path).unwrap(), before);
        for (index, area) in areas.iter().enumerate() {
            if index < blocked {
                assert!(!area.try_exists().unwrap());
            } else {
                assert!(area.join(OWNER_MARKER).is_file());
                assert_eq!(fs::read(area.join("out/item")).unwrap(), b"own");
            }
        }
        drop(queue);
        let mut reopened = Queue::open(&path).unwrap();
        assert_eq!(reopened.start_next().unwrap(), None);
        assert!(reopened
            .jobs()
            .iter()
            .all(|job| job.state == State::Interrupted && job.attempts == 1));
        let mut owners = [first, second];
        assert!(owners[blocked].recovery(&reopened).is_err());
        assert!(owners[blocked].finish(empty).is_err());
        assert_eq!(fs::read(&file).unwrap(), b"own");
        assert_eq!(fs::read(&path).unwrap(), before);
        println!(
            "blocked_index={blocked} os_error={:?} queue_unchanged=true",
            error.raw_os_error()
        );
        drop(owners);
        drop(reopened);
        // O dono exterior descarta apenas a sua própria fixture sintética.
        root.finish().unwrap();
        assert!(!base.try_exists().unwrap());
    }
}

fn refusal(result: Result<(), ReleaseError>) -> std::io::Error {
    let Err(ReleaseError::Workspace(WorkspaceError::Io(error))) = result else {
        panic!("era obrigatória a recusa da remoção pelo SO");
    };
    #[cfg(windows)]
    assert!(matches!(error.raw_os_error(), Some(5 | 32)));
    #[cfg(target_os = "linux")]
    assert_eq!(error.kind(), std::io::ErrorKind::PermissionDenied);
    error
}

#[test]
fn tracked_terminal_and_interrupted_areas_remain_attributable_after_os_refusal() {
    for (retry, terminal) in [(true, false), (false, true), (true, true)] {
        for blocked in [0, 1] {
            let outer = TaskWorkspace::create(&std::env::temp_dir(), "blocked-tracked").unwrap();
            let path = outer.path().join("queue");
            let areas = outer.path().join("areas");
            fs::create_dir(&areas).unwrap();
            let mut queue = Queue::create_tracked(&path, &areas).unwrap();
            queue
                .submit_batch(&[("a", "fixture"), ("b", "fixture")])
                .unwrap();
            let quota = Quota {
                max_files: 1,
                max_total_bytes: 3,
                max_entries: 3,
            };
            let requests = queue
                .jobs()
                .iter()
                .map(|job| (job.clone(), OutputPlan::new(&["out/item"], quota).unwrap()))
                .collect();
            let mut owners = queue.start_custodied_batch(&areas, requests).unwrap();
            for owner in &mut owners {
                owner.write_output(&queue, "out/item", b"own").unwrap();
            }
            let cancelled: &[u64] = match (retry, terminal) {
                (true, true) => &[2],
                (false, true) => &[1, 2],
                _ => &[],
            };
            queue.cancel_batch(cancelled).unwrap();
            if retry {
                queue
                    .interrupt_batch(if terminal { &[1] } else { &[1, 2] })
                    .unwrap();
            }
            let before = fs::read(&path).unwrap();
            let original = queue.inspect_areas(&areas).unwrap();
            let file = areas.join(&original.areas[blocked].name).join("out/item");
            let empty = ProcessCleanup::ConfirmedEmpty;
            let [left, right] = owners.as_mut_slice() else {
                panic!("exigem-se duas guardas")
            };
            let result = with_blocked_unlink(&file, || {
                if retry && terminal {
                    queue.reconcile_custodied(
                        vec![(left.recovery(&queue)?, empty)],
                        vec![(right.terminal(&queue)?, empty)],
                    )
                } else if terminal {
                    queue.finish_custodied(vec![
                        (left.terminal(&queue)?, empty),
                        (right.terminal(&queue)?, empty),
                    ])
                } else {
                    let batch = vec![
                        (left.recovery(&queue)?, empty),
                        (right.recovery(&queue)?, empty),
                    ];
                    queue.recover_custodied(batch)
                }
            });
            let error = refusal(result);
            drop(queue);
            let mut reopened = Queue::open_tracked(&path).unwrap();
            assert_eq!(fs::read(&path).unwrap(), before);
            let report = reopened.inspect_areas(&areas).unwrap();
            assert_eq!(report.areas.len(), 2);
            assert_eq!(report.pending_terminal, cancelled.len());
            for (index, area) in report.areas.iter().enumerate() {
                assert_eq!(area.name, original.areas[index].name);
                assert_eq!(area.attempt, original.areas[index].attempt);
                if index < blocked {
                    assert_eq!(area.status, AreaStatus::AreaNotSeen);
                } else {
                    assert_eq!(area.status, AreaStatus::MetadataMatchUnverified);
                    assert_eq!(
                        fs::read(areas.join(&area.name).join("out/item")).unwrap(),
                        b"own"
                    );
                }
            }
            let failed = &mut owners[blocked];
            if cancelled.contains(&((blocked + 1) as u64)) {
                assert!(reopened
                    .finish_custodied(vec![(failed.terminal(&reopened).unwrap(), empty)])
                    .is_err());
            } else {
                assert!(failed.recovery(&reopened).is_err());
            }
            assert_eq!(fs::read(&file).unwrap(), b"own");
            assert_eq!(fs::read(&path).unwrap(), before);
            println!("tracked retry={retry} terminal={terminal} blocked_index={blocked} os_error={:?} queue_unchanged=true",error.raw_os_error());
            if retry && terminal {
                // A guarda cuja remoção falhou fica retida. Só o outro membro
                // pode ser apresentado novamente, após nova observação.
                if blocked == 0 {
                    reopened
                        .finish_custodied(vec![(owners[1].terminal(&reopened).unwrap(), empty)])
                        .unwrap();
                } else {
                    reopened
                        .recover_custodied(vec![(owners[0].recovery(&reopened).unwrap(), empty)])
                        .unwrap();
                }
                drop(reopened);
                reopened = Queue::open_tracked(&path).unwrap();
                let after = reopened.inspect_areas(&areas).unwrap();
                assert_eq!(after.areas, [original.areas[blocked].clone()]);
                assert_eq!(fs::read(&file).unwrap(), b"own");
                assert_eq!(
                    reopened.get(1).unwrap().state,
                    if blocked == 0 {
                        State::Interrupted
                    } else {
                        State::Queued
                    }
                );
                assert_eq!(reopened.get(2).unwrap().state, State::Cancelled);
            }
            drop(owners);
            drop(reopened);
            outer.finish().unwrap();
        }
    }
}
