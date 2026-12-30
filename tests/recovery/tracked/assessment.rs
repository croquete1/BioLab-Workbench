//! Uma lista de guardas em ordem arbitrária, sujeita a perdas e novas tentativas.
use super::{
    plan, AreaStatus, CustodiedAttempt, Fixture, ProcessCleanup, Queue, QueueError, ReleaseError,
    State, EMPTY,
};
use biolab_core::queue::history::{
    read_history_file, save_capture, Capture, HistoryError, RecoveryHistory,
};
use biolab_core::recovery::{
    AttemptId, BatchError,
    CustodyCondition::{self, *},
    ReconcileAction::{self, *},
    ReconcileRequest,
};
use std::fs;

trait SyntheticTrees {
    fn record_fixture(
        self,
        queue: &mut Queue,
        readings: &[(AttemptId, ProcessCleanup)],
    ) -> Result<(), BatchError>;
}

impl SyntheticTrees for biolab_core::recovery::Reconciliation<'_> {
    fn record_fixture(
        self,
        queue: &mut Queue,
        readings: &[(AttemptId, ProcessCleanup)],
    ) -> Result<(), BatchError> {
        let observations = readings
            .iter()
            .map(|&(id, tree)| {
                self.begin_observation(id)
                    .map(|pending| pending.complete(tree))
            })
            .collect::<Result<Vec<_>, _>>()?;
        self.record(queue, observations)
    }
}

fn key(job_id: u64) -> AttemptId {
    AttemptId { job_id, attempt: 1 }
}
fn request(job_id: u64, action: ReconcileAction) -> ReconcileRequest {
    ReconcileRequest {
        id: key(job_id),
        action,
    }
}
fn waiting(action: ReconcileAction, already_removed: bool) -> CustodyCondition {
    AwaitingObservation {
        action,
        already_removed,
    }
}
fn mixed() -> (Fixture, Queue, [CustodiedAttempt; 2]) {
    let (f, mut queue) = Fixture::new();
    let mut owners = f.pair(&mut queue);
    owners.reverse();
    queue.interrupt(1).unwrap();
    queue.fail(2).unwrap();
    (f, queue, owners)
}
fn selection() -> [ReconcileRequest; 2] {
    [request(2, Finish), request(1, Retry)]
}

#[test]
fn inventory_distinguishes_a_missing_guard_partial_write_and_stale_area() {
    let (f, mut queue) = Fixture::new();
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), plan()))
        .collect();
    let mut owners = queue.start_custodied_batch(&f.areas, requests).unwrap();
    assert!(queue
        .inspect_custody(&f.areas, &owners)
        .unwrap()
        .attempts
        .iter()
        .all(|item| item.condition == Running));
    owners[0].write_output(&queue, "out/item", b"one").unwrap();
    let mut incomplete = owners[1].begin_output(&queue, "out/item", 3).unwrap();
    incomplete.append(&queue, b"p").unwrap();
    drop(incomplete);
    drop(owners.pop().unwrap());
    owners.reverse();
    let paths = f.folders();
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let inspect = |queue: &Queue, owners: &[CustodiedAttempt]| {
        queue
            .inspect_custody(&f.areas, owners)
            .unwrap()
            .attempts
            .iter()
            .map(|r| r.condition)
            .collect::<Vec<_>>()
    };
    let before = f.bytes();
    assert_eq!(
        inspect(&queue, &owners),
        [waiting(Retry, false), WriteUnconfirmed, NoGuard]
    );
    let incomplete = [request(1, Retry), request(3, Retry)];
    assert!(matches!(
        queue.prepare_reconciliation(&f.areas, &mut owners, &incomplete),
        Err(BatchError::MissingGuard(id)) if id == key(3)
    ));
    assert!(queue
        .prepare_reconciliation(
            &f.areas,
            &mut owners,
            &[request(1, Retry), request(2, Retry)]
        )
        .is_err());
    assert_eq!(f.bytes(), before);
    queue.cancel_reviewed(&f.snapshot(), &[2, 3]).unwrap();
    fs::write(paths[0].join("unknown"), b"preserve").unwrap();
    assert_eq!(
        inspect(&queue, &owners),
        [InventoryUnverified, waiting(Finish, false), NoGuard]
    );
    let cancelled = f.bytes();
    assert!(queue
        .prepare_reconciliation(&f.areas, &mut owners, &selection())
        .is_err());
    assert_eq!(f.bytes(), cancelled);
    queue
        .prepare_reconciliation(&f.areas, &mut owners, &[request(2, Finish)])
        .unwrap()
        .record_fixture(&mut queue, &[(key(2), EMPTY)])
        .unwrap();
    assert_eq!(inspect(&queue, &owners), [InventoryUnverified, NoGuard]);
    assert_eq!(fs::read(paths[0].join("unknown")).unwrap(), b"preserve");
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    assert!(!paths[1].try_exists().unwrap());
    assert!(paths[2].is_dir());
}

#[test]
fn matching_keys_do_not_substitute_foreign_expired_or_missing_guards() {
    let (f, mut queue, mut owners) = mixed();
    let (_other, _other_queue, mut unrelated) = mixed();
    let before = f.bytes();
    for invalid in [
        vec![],
        vec![request(1, Retry), request(1, Retry)],
        vec![request(2, Retry)],
        vec![request(1, Finish)],
        vec![request(1, Retry), request(1, Finish)],
        vec![request(3, Retry)],
    ] {
        assert!(queue
            .prepare_reconciliation(&f.areas, &mut owners, &invalid)
            .is_err());
    }
    assert!(matches!(
        queue.inspect_custody(&f.areas, &unrelated),
        Err(ReleaseError::DifferentJob)
    ));
    assert!(queue
        .prepare_reconciliation(&f.areas, &mut unrelated, &selection())
        .is_err());
    assert!(queue
        .prepare_reconciliation(&f.areas, &mut [], &selection())
        .is_err());
    assert_eq!(f.bytes(), before);
    queue
        .prepare_reconciliation(&f.areas, &mut owners, &selection())
        .unwrap()
        .record_fixture(&mut queue, &[(key(1), EMPTY), (key(2), EMPTY)])
        .unwrap();
    let first = queue.get(1).unwrap().clone();
    let mut next = queue.start_custodied(&first, &f.areas, plan()).unwrap();
    next.write_output(&queue, "out/item", b"new").unwrap();
    queue.interrupt(1).unwrap();
    let current = next.attempt_id();
    assert_eq!(
        current,
        AttemptId {
            job_id: 1,
            attempt: 2
        }
    );
    assert_eq!(
        queue.inspect_custody(&f.areas, &owners).unwrap().attempts[0].condition,
        NoGuard
    );
    let before = f.bytes();
    let mut all = [owners.into_iter().nth(1).unwrap(), next];
    assert!(queue
        .prepare_reconciliation(&f.areas, &mut all, &[request(1, Retry)])
        .is_err());
    let select = [ReconcileRequest {
        id: current,
        action: Retry,
    }];
    assert!(matches!(
        queue
            .prepare_reconciliation(&f.areas, &mut all, &select)
            .unwrap()
            .record_fixture(&mut queue, &[(key(1), EMPTY)]),
        Err(BatchError::ObservationsMismatch)
    ));
    assert_eq!(f.bytes(), before);
    assert_eq!(fs::read(f.folders()[0].join("out/item")).unwrap(), b"new");
    queue
        .prepare_reconciliation(&f.areas, &mut all, &select)
        .unwrap()
        .record_fixture(&mut queue, &[(current, EMPTY)])
        .unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
    assert_eq!(queue.get(1).unwrap().attempts, 2);
}

#[test]
fn every_selected_tree_must_be_accounted_for_once_before_the_first_removal() {
    let (f, mut queue, mut owners) = mixed();
    let before = f.bytes();
    let output = f.path.with_extension("after.tsv");
    let paths = f.folders();
    let a = (key(1), EMPTY);
    let b = (key(2), EMPTY);
    for invalid in [
        vec![],
        vec![a],
        vec![a, b, a],
        vec![a, a],
        vec![b, b],
        vec![a, (key(3), EMPTY)],
        vec![a, (key(2), ProcessCleanup::ProcessesRemaining)],
        vec![(key(1), ProcessCleanup::Unconfirmed), b],
    ] {
        let batch = queue
            .prepare_reconciliation(&f.areas, &mut owners, &selection())
            .unwrap()
            .with_history(None, &output)
            .unwrap();
        assert_eq!(
            batch.requests().collect::<Vec<_>>(),
            [request(1, Retry), request(2, Finish)]
        );
        assert!(batch.record_fixture(&mut queue, &invalid).is_err());
        assert_eq!(f.bytes(), before);
        assert!(!output.try_exists().unwrap());
        assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
        assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
    }
    assert_eq!(queue.get(2).unwrap().state, State::Failed);
}

#[test]
fn the_batch_derives_a_complete_history_from_guards_and_preserves_a_replaced_destination() {
    let (f, mut queue, mut owners) = mixed();
    let before = f.bytes();
    let start = f.path.with_extension("before.tsv");
    let last = f.path.with_extension("after.tsv");
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    save_capture(&start, initial.as_bytes()).unwrap();
    let batch = queue
        .prepare_reconciliation(&f.areas, &mut owners, &selection())
        .unwrap()
        .with_history(Some(&start), &last)
        .unwrap();
    drop(batch);
    assert_eq!(f.bytes(), before);
    assert!(!last.try_exists().unwrap());
    let readings = [(key(2), EMPTY), (key(1), EMPTY)];
    let batch = queue
        .prepare_reconciliation(&f.areas, &mut owners, &selection())
        .unwrap()
        .with_history(Some(&start), &last)
        .unwrap();
    fs::write(&last, b"foreign").unwrap();
    assert!(matches!(
        batch.record_fixture(&mut queue, &readings),
        Err(BatchError::History(HistoryError::DestinationChanged))
    ));
    assert_eq!(fs::read(&last).unwrap(), b"foreign");
    assert_eq!(f.bytes(), before);
    let valid = f.path.with_extension("recorded.tsv");
    queue
        .prepare_reconciliation(&f.areas, &mut owners, &selection())
        .unwrap()
        .with_history(Some(&start), &valid)
        .unwrap()
        .record_fixture(&mut queue, &readings)
        .unwrap();
    let archive = read_history_file(&valid).unwrap();
    assert_eq!(read_history_file(&start).unwrap(), initial.as_bytes());
    assert_eq!(
        archive,
        Capture::After {
            previous: initial.as_bytes(),
            decision: "reconcile\tretry/1/1\tfinish/2/1"
        }
        .from_queue(&queue, &f.areas)
        .unwrap()
        .as_bytes()
    );
    assert_eq!(fs::read(&last).unwrap(), b"foreign");
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
    assert_eq!(queue.get(2).unwrap().state, State::Failed);
    assert_eq!(queue.get(3).unwrap().state, State::Queued);
    drop(queue);
    let report = RecoveryHistory::parse(&archive)
        .unwrap()
        .inspect_current(&f.path, &f.areas)
        .unwrap();
    assert_eq!(report.steps()[0].requeued, 1);
    assert_eq!(report.steps()[0].terminal_released, 1);
    assert_eq!(report.pending(), 0);
}

#[test]
fn reappearing_entries_and_changes_during_observation_revoke_the_whole_selection() {
    for replace in [true, false] {
        let (f, mut queue, mut owners) = mixed();
        let paths = f.folders();
        let before = f.bytes();
        let receipt = queue
            .release_custodied(owners[1].recovery(&queue).unwrap(), EMPTY)
            .unwrap();
        let report = queue.inspect_custody(&f.areas, &owners).unwrap();
        assert_eq!(report.attempts[0].area, AreaStatus::AreaNotSeen);
        assert_eq!(report.attempts[0].condition, waiting(Retry, true));
        let out = f.path.with_extension("after.tsv");
        let batch = queue
            .prepare_reconciliation(&f.areas, &mut owners, &selection())
            .unwrap()
            .with_history(None, &out)
            .unwrap();
        let index = if replace {
            fs::create_dir(&paths[0]).unwrap();
            0
        } else {
            1
        };
        let item = paths[index].join("foreign");
        fs::write(&item, b"other").unwrap();
        assert!(batch
            .record_fixture(&mut queue, &[(key(2), EMPTY), (key(1), EMPTY)])
            .is_err());
        assert_eq!(f.bytes(), before);
        assert!(!out.try_exists().unwrap());
        assert_eq!(fs::read(&item).unwrap(), b"other");
        assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
        assert_eq!(
            queue.inspect_custody(&f.areas, &owners).unwrap().attempts[index].condition,
            InventoryUnverified
        );
        assert!(fs::read_dir(f.path.parent().unwrap()).unwrap().all(|v| !v
            .unwrap()
            .file_name()
            .to_string_lossy()
            .starts_with(".biolab-history-")));
        drop(receipt);
    }
}

#[test]
fn matching_attempt_numbers_never_admit_observations_from_another_queue_or_selection() {
    let (a, queue_a, mut owners_a) = mixed();
    let (b, mut queue_b, mut owners_b) = mixed();
    let path = b.path.with_extension("archive.tsv");
    let before_a = a.bytes();
    let before_b = b.bytes();
    let foreign = queue_a
        .prepare_reconciliation(&a.areas, &mut owners_a, &selection())
        .unwrap();
    let first = foreign.begin_observation(key(1)).unwrap();
    assert_eq!(first.attempt_id(), key(1));
    let delayed = std::thread::spawn(move || first.complete(EMPTY));
    let obsolete = {
        let former = queue_b
            .prepare_reconciliation(&b.areas, &mut owners_b, &selection())
            .unwrap();
        former.begin_observation(key(1)).unwrap()
    };
    for wrong in [delayed.join().unwrap(), obsolete.complete(EMPTY)] {
        let current = queue_b
            .prepare_reconciliation(&b.areas, &mut owners_b, &selection())
            .unwrap()
            .with_history(None, &path)
            .unwrap();
        let other = current.begin_observation(key(2)).unwrap().complete(EMPTY);
        assert!(matches!(
            current.record(&mut queue_b, vec![other, wrong]),
            Err(BatchError::ObservationsMismatch)
        ));
        assert_eq!(a.bytes(), before_a);
        assert_eq!(b.bytes(), before_b);
        assert!(!path.try_exists().unwrap());
        for fixture in [&a, &b] {
            let folders = fixture.folders();
            assert_eq!(fs::read(folders[0].join("out/item")).unwrap(), b"one");
            assert_eq!(fs::read(folders[1].join("out/item")).unwrap(), b"two");
        }
    }
    drop(foreign);
    let valid = queue_b
        .prepare_reconciliation(&b.areas, &mut owners_b, &selection())
        .unwrap();
    let start = valid.begin_observation(key(1)).unwrap();
    let end = valid.begin_observation(key(2)).unwrap();
    let first = std::thread::spawn(move || start.complete(EMPTY));
    let second = end.complete(EMPTY);
    valid
        .record(&mut queue_b, vec![second, first.join().unwrap()])
        .unwrap();
    assert_eq!(a.bytes(), before_a);
    assert_eq!(b.snapshot().binding_count(), 0);
}

#[test]
fn closing_or_editing_the_queue_while_waiting_invalidates_every_selected_observation() {
    use biolab_core::queue::RecoveryError;
    for change in ["reopen", "cancel", "other"] {
        let (f, mut queue, mut owners) = mixed();
        let folders = f.folders();
        let output = f.path.with_extension("after.tsv");
        let batch = queue
            .prepare_reconciliation(&f.areas, &mut owners, &selection())
            .unwrap()
            .with_history(None, &output)
            .unwrap();
        match change {
            "reopen" => {
                drop(queue);
                queue = Queue::open_tracked(&f.path).unwrap();
            }
            "cancel" => queue.cancel_reviewed(&f.snapshot(), &[1]).unwrap(),
            _ => {
                queue.submit("independent", "fixture").unwrap();
            }
        }
        let visible = f.bytes();
        let result = batch.record_fixture(&mut queue, &[(key(1), EMPTY), (key(2), EMPTY)]);
        if change == "reopen" {
            assert!(matches!(
                result,
                Err(BatchError::Release(ReleaseError::Observation(
                    RecoveryError::DifferentOpening
                )))
            ));
        } else {
            assert!(matches!(
                result,
                Err(BatchError::Release(ReleaseError::Observation(
                    RecoveryError::Queue(QueueError::DocumentChanged)
                )))
            ));
        }
        assert_eq!(visible, f.bytes());
        assert_eq!(fs::read(folders[0].join("out/item")).unwrap(), b"one");
        assert_eq!(fs::read(folders[1].join("out/item")).unwrap(), b"two");
        assert!(!output.try_exists().unwrap());
        let action = if change == "cancel" { Finish } else { Retry };
        queue
            .prepare_reconciliation(
                &f.areas,
                &mut owners,
                &[request(1, action), request(2, Finish)],
            )
            .unwrap()
            .with_history(None, &output)
            .unwrap()
            .record_fixture(&mut queue, &[(key(2), EMPTY), (key(1), EMPTY)])
            .unwrap();
        assert_eq!(
            queue.get(1).unwrap().state,
            if change == "cancel" {
                State::Cancelled
            } else {
                State::Queued
            }
        );
        if change == "other" {
            assert_eq!(queue.get(4).unwrap().key, "independent");
        }
        assert_eq!(
            RecoveryHistory::parse(&read_history_file(&output).unwrap())
                .unwrap()
                .pending(),
            0
        );
    }
}

#[test]
fn exhausted_attempt_and_changed_job_are_not_presented_as_waiting_for_observation() {
    let (f, queue) = Fixture::new();
    drop(queue);
    let text = String::from_utf8(f.bytes())
        .unwrap()
        .replacen("queued\t0\n", "queued\t999\n", 1);
    fs::write(&f.path, text).unwrap();
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let mut owners = f.pair(&mut queue);
    queue.interrupt_batch(&[1, 2]).unwrap();
    let before = f.bytes();
    assert_eq!(
        queue.inspect_custody(&f.areas, &owners).unwrap().attempts[0].condition,
        AttemptsExhausted
    );
    let id = owners[0].attempt_id();
    assert_eq!(id.attempt, 1000);
    assert!(matches!(
        queue.prepare_reconciliation(
            &f.areas,
            &mut owners,
            &[ReconcileRequest { id, action: Retry }]
        ),
        Err(BatchError::Release(ReleaseError::Queue(
            QueueError::TooManyAttempts
        )))
    ));
    drop(queue);
    let changed = String::from_utf8(before.clone())
        .unwrap()
        .replace("2\tb\tfixture", "2\tdifferent\tfixture");
    assert_ne!(changed.as_bytes(), before);
    fs::write(&f.path, changed).unwrap();
    let queue = Queue::open_tracked(&f.path).unwrap();
    assert_eq!(
        queue.inspect_custody(&f.areas, &owners).unwrap().attempts[1].condition,
        InconsistentGuard
    );
    drop(queue);
    fs::write(&f.path, before).unwrap();
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    queue.cancel_reviewed(&f.snapshot(), &[1]).unwrap();
    queue
        .prepare_reconciliation(
            &f.areas,
            &mut owners,
            &[ReconcileRequest { id, action: Finish }],
        )
        .unwrap()
        .record_fixture(&mut queue, &[(id, EMPTY)])
        .unwrap();
    assert_eq!(f.snapshot().binding_count(), 1);
    assert_eq!(queue.get(1).unwrap().state, State::Cancelled);
}
