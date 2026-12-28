//! Provas nativas de recusas pelo SO. Exigem Linux sem privilégios
//! de escrita sobre diretórios protegidos ou Windows com partilha de ficheiros.
#![forbid(unsafe_code)]

#[path = "custody_continuation.rs"]
mod continuation;
#[path = "custodian_refusal.rs"]
mod custodian;

use biolab_core::queue::history::{Capture, ComparisonKind, RecoveryHistory};
use biolab_core::queue::{AreaStatus, ProcessCleanup, Queue, State};
use biolab_core::recovery::{CustodyCondition, ReconcileAction, ReconcileRequest, ReleaseError};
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
    with_reduced_permissions(file.parent().unwrap(), 0o222, operation)
}

#[cfg(target_os = "linux")]
fn with_reduced_permissions<T>(path: &Path, denied: u32, operation: impl FnOnce() -> T) -> T {
    use std::os::unix::fs::PermissionsExt;
    // Alterar apenas o objeto criado pela própria fixture. Conservar
    // o descritor para repor as permissões no mesmo objeto, mesmo em pânico.
    struct Restore(fs::File, fs::Permissions);
    impl Drop for Restore {
        fn drop(&mut self) {
            let _ = self.0.set_permissions(self.1.clone());
        }
    }

    let file = fs::File::open(path).unwrap();
    let original = file.metadata().unwrap().permissions();
    let restricted = fs::Permissions::from_mode(original.mode() & !denied);
    let restore = Restore(file, original);
    restore.0.set_permissions(restricted).unwrap();
    let result = operation();
    restore.0.set_permissions(restore.1.clone()).unwrap();
    result
}

#[test]
fn archive_io_refusal_during_review_leaves_queue_and_attempts_intact() {
    use biolab_core::queue::history::{read_history_file, save_capture, HistoryError};
    use biolab_core::queue::{ChangeError, ChangeReview, QueueChange};
    let outer = TaskWorkspace::create(&std::env::temp_dir(), "blocked-history").unwrap();
    let path = outer.path().join("queue");
    let areas = outer.path().join("areas");
    let folder = outer.path().join("private");
    let first = outer.path().join("before.tsv");
    let last = folder.join("after.tsv");
    fs::create_dir(&areas).unwrap();
    fs::create_dir(&folder).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue.submit("a", "fixture").unwrap();
    let plan = OutputPlan::new(
        &["item"],
        Quota {
            max_files: 1,
            max_total_bytes: 3,
            max_entries: 2,
        },
    )
    .unwrap();
    let mut owner = queue
        .start_custodied(&queue.get(1).unwrap().clone(), &areas, plan)
        .unwrap();
    owner.write_output(&queue, "item", b"own").unwrap();
    let item = areas
        .join(&queue.inspect_areas(&areas).unwrap().areas[0].name)
        .join("item");
    let initial = Capture::Begin.from_queue(&queue, &areas).unwrap();
    let before = fs::read(&path).unwrap();
    drop(queue);
    save_capture(&first, initial.as_bytes()).unwrap();
    let prepare = || {
        ChangeReview::prepare(&path, &areas, QueueChange::InterruptRunning)
            .unwrap()
            .with_history(Some(&first), &last)
            .unwrap()
    };
    let review = prepare();
    #[cfg(windows)]
    let refused = {
        use std::os::windows::fs::OpenOptionsExt;
        let _hold = fs::OpenOptions::new()
            .read(true)
            .share_mode(0)
            .open(&first)
            .unwrap();
        review.record()
    };
    #[cfg(target_os = "linux")]
    let refused = with_reduced_permissions(&first, 0o444, || review.record());
    assert!(matches!(
        refused,
        Err(ChangeError::History(HistoryError::InputChanged))
    ));
    assert_eq!(fs::read(&path).unwrap(), before);
    #[cfg(target_os = "linux")]
    {
        let review = prepare();
        assert!(matches!(
            with_reduced_permissions(&folder, 0o222, || review.record()),
            Err(ChangeError::History(HistoryError::FileUnavailable))
        ));
        assert_eq!(fs::read(&path).unwrap(), before);
    }
    assert_eq!(fs::read(&item).unwrap(), b"own");
    assert_eq!(read_history_file(&first).unwrap(), initial.as_bytes());
    assert!(fs::read_dir(&folder).unwrap().next().is_none());
    prepare().record().unwrap();
    let bytes = read_history_file(&last).unwrap();
    let history = RecoveryHistory::parse(&bytes)
        .unwrap()
        .inspect_current(&path, &areas)
        .unwrap();
    assert_eq!(history.steps()[0].interrupted, 1);
    assert_eq!(history.local().unwrap().matching, 1);
    assert_eq!(fs::read(&item).unwrap(), b"own");
    drop(owner);
    outer.finish().unwrap();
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
            let baseline = Capture::Begin.from_queue(&queue, &areas).unwrap();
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
            let history = RecoveryHistory::parse(baseline.as_bytes()).unwrap();
            let inspection = history.inspect_comparison(&path, &areas).unwrap();
            assert_eq!(inspection.comparison.kind, ComparisonKind::Unchanged);
            assert!(inspection.comparison.changes.is_empty());
            assert_eq!(inspection.jobs.len(), 2);
            assert_eq!(inspection.local.attention, blocked);
            assert_eq!(inspection.local.matching, 2 - blocked);
            let mut reopened = Queue::open_tracked(&path).unwrap();
            assert_eq!(fs::read(&path).unwrap(), before);
            let report = reopened.inspect_areas(&areas).unwrap();
            assert_eq!(report.areas.len(), 2);
            assert_eq!(report.pending_terminal, cancelled.len());
            for (index, area) in report.areas.iter().enumerate() {
                let job = &inspection.jobs[index];
                assert_eq!(job.record.job_id, index as u64 + 1);
                assert_eq!(job.area, Some(area.status));
                assert_eq!(job.needs_attention(), index < blocked);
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
            let diagnosis = reopened.inspect_custody(&areas, &owners).unwrap();
            assert_eq!(
                diagnosis.attempts[blocked].condition,
                CustodyCondition::InventoryUnverified
            );
            let other = 1 - blocked;
            let action = if cancelled.contains(&((other + 1) as u64)) {
                ReconcileAction::Finish
            } else {
                ReconcileAction::Retry
            };
            assert_eq!(
                diagnosis.attempts[other].condition,
                CustodyCondition::AwaitingObservation {
                    action,
                    already_removed: other < blocked
                }
            );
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
            println!("tracked retry={retry} terminal={terminal} blocked_index={blocked} os_error={:?} queue_unchanged=true missing={}",error.raw_os_error(),inspection.local.attention);
            if retry && terminal {
                // A guarda cuja remoção falhou fica retida. Só o outro membro
                // pode ser apresentado novamente, após nova observação.
                let id = owners[other].attempt_id();
                let selected = [ReconcileRequest { id, action }];
                let archive = outer.path().join("after.tsv");
                let batch = reopened
                    .prepare_reconciliation(&areas, &mut owners, &selected)
                    .unwrap()
                    .with_history(None, &archive)
                    .unwrap();
                let observation = batch.begin_observation(id).unwrap().complete(empty);
                batch.record(&mut reopened, vec![observation]).unwrap();
                drop(reopened);
                let bytes = biolab_core::queue::history::read_history_file(&archive).unwrap();
                let history = biolab_core::queue::history::RecoveryHistory::parse(&bytes)
                    .unwrap()
                    .inspect_current(&path, &areas)
                    .unwrap();
                assert_eq!(history.steps().len(), 1);
                assert_eq!(history.pending(), 1);
                assert_eq!(history.attempts()[blocked].released_at, None);
                assert_eq!(history.attempts()[other].released_at, Some(1));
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
