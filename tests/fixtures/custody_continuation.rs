//! A continuação exige a guarda original. Uma recusa real do SO entre duas
//! remoções deixa um resto conhecido, nunca um novo conjunto de saídas.
use super::{with_blocked_unlink, Queue, ReconcileAction, ReconcileRequest, State, TaskWorkspace};
use biolab_core::queue::history::{read_history_file, RecoveryHistory};
use biolab_core::queue::ProcessCleanup::{ConfirmedEmpty, ProcessesRemaining, Unconfirmed};
use biolab_core::recovery::{BatchError, CustodiedAttempt, ReleaseError};
use biolab_core::workspace::{OutputPlan, Quota, RemovalProgress, WorkspaceError, OWNER_MARKER};
use std::fs;
use std::path::PathBuf;

struct Refused {
    root: TaskWorkspace,
    areas: PathBuf,
    path: PathBuf,
    area: PathBuf,
    requests: [ReconcileRequest; 2],
    owners: Vec<CustodiedAttempt>,
}

impl Refused {
    fn new(partial: bool) -> (Self, Queue) {
        Self::with_retention(partial, false)
    }

    fn with_retention(partial: bool, retain: bool) -> (Self, Queue) {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "continuation").unwrap();
        let path = root.path().join("queue");
        let areas = root.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let mut queue = Queue::create_tracked(&path, &areas).unwrap();
        queue
            .submit_batch(&[("a", "fixture"), ("b", "fixture")])
            .unwrap();
        let quota = Quota {
            max_files: 2,
            max_total_bytes: 8,
            max_entries: 5,
        };
        let prefix = queue
            .jobs()
            .iter()
            .map(|j| {
                (
                    j.clone(),
                    OutputPlan::new(&["a/first", "b/second"], quota).unwrap(),
                )
            })
            .collect();
        let mut owners = if retain {
            queue.start_retaining_outputs(&areas, prefix)
        } else {
            queue.start_retaining_custody(&areas, prefix)
        }
        .unwrap();
        for owner in &mut owners {
            owner.write_output(&queue, "b/second", b"old").unwrap();
        }
        if partial {
            let mut writer = owners[1].begin_output(&queue, "a/first", 4).unwrap();
            writer.append(&queue, b"one").unwrap();
        } else {
            owners[1].write_output(&queue, "a/first", b"one").unwrap();
        }
        queue.interrupt(1).unwrap();
        if partial {
            queue.cancel(2).unwrap()
        } else {
            queue.interrupt(2).unwrap()
        }
        let requests = [
            ReconcileRequest {
                id: owners[0].attempt_id(),
                action: ReconcileAction::Retry,
            },
            ReconcileRequest {
                id: owners[1].attempt_id(),
                action: if partial {
                    ReconcileAction::Finish
                } else {
                    ReconcileAction::Retry
                },
            },
        ];
        let report = queue.inspect_areas(&areas).unwrap();
        let area = areas.join(&report.areas[1].name);
        let before = fs::read(&path).unwrap();
        assert!(matches!(
            queue.prepare_after_refusal(&areas, &mut owners, &requests),
            Err(BatchError::NoRefusal)
        ));
        let selection = queue
            .prepare_reconciliation(&areas, &mut owners, &requests)
            .unwrap();
        let trees = requests
            .iter()
            .map(|r| {
                selection
                    .begin_observation(r.id)
                    .unwrap()
                    .complete(ConfirmedEmpty)
            })
            .collect();
        let refusal = with_blocked_unlink(&area.join("a/first"), || {
            selection.record(&mut queue, trees)
        });
        let Err(BatchError::Release(ReleaseError::Workspace(WorkspaceError::Io(error)))) = refusal
        else {
            panic!("falta a recusa da segunda área pelo SO");
        };
        #[cfg(windows)]
        assert!(matches!(error.raw_os_error(), Some(32 | 5)));
        #[cfg(target_os = "linux")]
        assert_eq!(error.raw_os_error(), Some(13));
        assert_eq!(fs::read(&path).unwrap(), before);
        assert!(queue
            .prepare_reconciliation(&areas, &mut owners, &requests)
            .is_err());
        assert!(!areas.join(&report.areas[0].name).try_exists().unwrap());
        assert!(!area.join("b").try_exists().unwrap());
        assert_eq!(fs::read(area.join("a/first")).unwrap(), b"one");
        assert!(area.join(OWNER_MARKER).is_file());
        drop(queue);
        let queue = Queue::open_tracked(&path).unwrap();
        (
            Self {
                root,
                areas,
                path,
                area,
                requests,
                owners,
            },
            queue,
        )
    }
}

#[test]
fn only_unchanged_bytes_survive_a_refused_unlink_and_reopening() {
    for (partial, changed) in [(true, true), (true, false), (false, true), (false, false)] {
        let (mut f, mut queue) = Refused::with_retention(partial, true);
        let remaining = f.area.join("a/first");
        if changed {
            let before = fs::read(&f.path).unwrap();
            for content in [b"two", b"one"] {
                fs::write(&remaining, content).unwrap();
                assert!(queue
                    .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
                    .is_err());
                assert_eq!(fs::read(&f.path).unwrap(), before);
                assert_eq!(fs::read(&remaining).unwrap(), content);
                assert!(!f.area.join("b").try_exists().unwrap());
            }
        } else {
            let batch = queue
                .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
                .unwrap();
            let trees = f
                .requests
                .iter()
                .map(|r| {
                    batch
                        .begin_observation(r.id)
                        .unwrap()
                        .complete(ConfirmedEmpty)
                })
                .collect();
            batch.record(&mut queue, trees).unwrap();
            assert_eq!(fs::read_dir(&f.areas).unwrap().count(), 0);
            assert_eq!(queue.get(1).unwrap().state, State::Queued);
            assert_eq!(
                queue.get(2).unwrap().state,
                if partial {
                    State::Cancelled
                } else {
                    State::Queued
                }
            );
        }
    }
}

#[test]
fn only_original_remainder_and_new_observations_can_complete_a_mixed_batch() {
    for partial in [true, false] {
        let (mut f, mut queue) = Refused::new(partial);
        let before = fs::read(&f.path).unwrap();
        let archive = f.root.path().join("review.tsv");
        for tree in [Unconfirmed, ProcessesRemaining, ConfirmedEmpty] {
            let batch = queue
                .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
                .unwrap()
                .with_history(None, &archive)
                .unwrap();
            assert_eq!(
                batch.continuations().collect::<Vec<_>>(),
                [(
                    f.requests[1].id,
                    RemovalProgress {
                        removed_entries: 2,
                        remaining_entries: 2,
                        remaining_files: 1,
                        remaining_bytes: 3
                    }
                )]
            );
            let left = batch
                .begin_observation(f.requests[0].id)
                .unwrap()
                .complete(ConfirmedEmpty);
            let right = batch
                .begin_observation(f.requests[1].id)
                .unwrap()
                .complete(tree);
            let outcome = batch.record(&mut queue, vec![right, left]);
            if tree == ConfirmedEmpty {
                outcome.unwrap();
            } else {
                assert!(outcome.is_err());
                assert_eq!(fs::read(&f.path).unwrap(), before);
                assert!(!archive.try_exists().unwrap());
                assert_eq!(fs::read(f.area.join("a/first")).unwrap(), b"one");
            }
        }
        assert_eq!(fs::read_dir(&f.areas).unwrap().count(), 0);
        assert_eq!(queue.get(1).unwrap().state, State::Queued);
        assert_eq!(
            queue.get(2).unwrap().state,
            if partial {
                State::Cancelled
            } else {
                State::Queued
            }
        );
        assert_eq!(queue.get(2).unwrap().attempts, 1);
        assert!(queue
            .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
            .is_err());
        drop(queue);
        let bytes = read_history_file(&archive).unwrap();
        let history = RecoveryHistory::parse(&bytes)
            .unwrap()
            .inspect_current(&f.path, &f.areas)
            .unwrap();
        assert_eq!(history.steps().len(), 1);
        assert_eq!(history.pending(), 0);
        assert!(history
            .attempts()
            .iter()
            .all(|row| row.released_at == Some(1)));
    }
}

#[test]
fn each_confirmed_unlink_advances_the_original_inventory_once() {
    let (mut f, mut queue) = Refused::new(false);
    let marker = f.area.join(OWNER_MARKER);
    let before = fs::read(&f.path).unwrap();
    let batch = queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .unwrap();
    let observations = f
        .requests
        .iter()
        .map(|r| {
            batch
                .begin_observation(r.id)
                .unwrap()
                .complete(ConfirmedEmpty)
        })
        .collect();
    let result = with_blocked_unlink(&marker, || batch.record(&mut queue, observations));
    assert!(matches!(
        result,
        Err(BatchError::Release(ReleaseError::Workspace(
            WorkspaceError::Io(_)
        )))
    ));
    assert_eq!(fs::read(&f.path).unwrap(), before);
    assert!(marker.is_file());
    assert!(!f.area.join("a/first").try_exists().unwrap());
    let batch = queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .unwrap();
    let (_, progress) = batch.continuations().next().unwrap();
    assert_eq!(progress.remaining_files, 0);
    assert_eq!(progress.remaining_bytes, 0);
    assert_eq!(progress.removed_entries + progress.remaining_entries, 4);
    // O diretório sem escrita em Linux recusa a remoção de a. Em Windows
    // o handle sem partilha para apagar só impede a remoção do marcador.
    assert_eq!(
        progress.remaining_entries,
        usize::from(cfg!(target_os = "linux"))
    );
    let observations = f
        .requests
        .iter()
        .map(|r| {
            batch
                .begin_observation(r.id)
                .unwrap()
                .complete(ConfirmedEmpty)
        })
        .collect();
    batch.record(&mut queue, observations).unwrap();
    assert!(queue.inspect_areas(&f.areas).unwrap().areas.is_empty());
    assert_eq!(fs::read_dir(&f.areas).unwrap().count(), 0);
}

#[test]
fn late_changes_to_remaining_or_removed_entries_revoke_the_continuation() {
    for change in [
        "reappeared",
        "parent",
        "file",
        "size",
        "marker",
        "extra",
        "hardlink",
        "missing",
    ] {
        let (mut f, mut queue) = Refused::new(false);
        let before = fs::read(&f.path).unwrap();
        let held = f.root.path().join("held");
        let item = f.area.join("a/first");
        let marker = f.area.join(OWNER_MARKER);
        let batch = queue
            .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
            .unwrap();
        let trees = f
            .requests
            .iter()
            .map(|r| {
                batch
                    .begin_observation(r.id)
                    .unwrap()
                    .complete(ConfirmedEmpty)
            })
            .collect();
        match change {
            "reappeared" => {
                fs::create_dir(f.area.join("b")).unwrap();
                fs::write(f.area.join("b/second"), b"new").unwrap();
            }
            "parent" => {
                fs::rename(f.area.join("a"), &held).unwrap();
                fs::create_dir(f.area.join("a")).unwrap();
                fs::rename(held.join("first"), &item).unwrap();
            }
            "file" => {
                fs::rename(&item, &held).unwrap();
                fs::write(&item, b"new").unwrap();
            }
            "size" => fs::write(&item, b"changed").unwrap(),
            "marker" => {
                fs::rename(&marker, &held).unwrap();
                fs::copy(&held, &marker).unwrap();
            }
            "extra" => fs::write(f.area.join("extra"), b"new").unwrap(),
            "hardlink" => fs::hard_link(&item, &held).unwrap(),
            "missing" => fs::rename(&item, &held).unwrap(),
            _ => unreachable!(),
        }
        let visible = fs::read(&item).ok();
        assert!(batch.record(&mut queue, trees).is_err(), "{change}");
        assert_eq!(fs::read(&item).ok(), visible);
        assert!(marker.is_file());
        assert_eq!(fs::read(&f.path).unwrap(), before);
        match change {
            "reappeared" => assert_eq!(fs::read(f.area.join("b/second")).unwrap(), b"new"),
            "extra" => assert_eq!(fs::read(f.area.join("extra")).unwrap(), b"new"),
            "missing" => fs::rename(&held, &item).unwrap(),
            "size" => fs::write(&item, b"one").unwrap(),
            _ => {}
        }
        assert!(queue
            .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
            .is_err());
    }
}

#[test]
fn refusal_can_repeat_but_stale_observations_and_foreign_guards_cannot_settle() {
    let (mut f, mut queue) = Refused::new(false);
    let stale = queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .unwrap();
    let old = stale
        .begin_observation(f.requests[1].id)
        .unwrap()
        .complete(ConfirmedEmpty);
    drop(stale);
    let batch = queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .unwrap();
    let fresh = batch
        .begin_observation(f.requests[0].id)
        .unwrap()
        .complete(ConfirmedEmpty);
    assert!(matches!(
        batch.record(&mut queue, vec![fresh, old]),
        Err(BatchError::ObservationsMismatch)
    ));
    let (mut other, _separate) = Refused::new(false);
    assert!(queue
        .prepare_after_refusal(&f.areas, &mut other.owners, &f.requests)
        .is_err());
    let before = fs::read(&f.path).unwrap();
    for _ in 0..2 {
        let selection = queue
            .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
            .unwrap();
        let trees = f
            .requests
            .iter()
            .map(|r| {
                selection
                    .begin_observation(r.id)
                    .unwrap()
                    .complete(ConfirmedEmpty)
            })
            .collect();
        assert!(with_blocked_unlink(&f.area.join("a/first"), || selection
            .record(&mut queue, trees))
        .is_err());
        assert_eq!(fs::read(&f.path).unwrap(), before);
    }
    let batch = queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .unwrap();
    let trees = f
        .requests
        .iter()
        .map(|r| {
            batch
                .begin_observation(r.id)
                .unwrap()
                .complete(ConfirmedEmpty)
        })
        .collect();
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    assert!(batch.record(&mut queue, trees).is_err());
    assert_eq!(fs::read(&f.path).unwrap(), before);
    let visible = biolab_core::queue::TrackedSnapshot::parse(&fs::read(&f.path).unwrap()).unwrap();
    queue.cancel_reviewed(&visible, &[2]).unwrap();
    assert!(queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .is_err());
    f.requests[1].action = ReconcileAction::Finish;
    let batch = queue
        .prepare_after_refusal(&f.areas, &mut f.owners, &f.requests)
        .unwrap();
    let trees = f
        .requests
        .iter()
        .map(|r| {
            batch
                .begin_observation(r.id)
                .unwrap()
                .complete(ConfirmedEmpty)
        })
        .collect();
    batch.record(&mut queue, trees).unwrap();
    assert_eq!(queue.get(2).unwrap().state, State::Cancelled);
    assert_eq!(fs::read_dir(&f.areas).unwrap().count(), 0);
}
