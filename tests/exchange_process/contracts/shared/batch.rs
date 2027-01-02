//! Uma testemunha de saída não cobre as outras 30 reservas perdidas.
use super::{
    contract, create, data, kill_storage, live, measure, open, prepare, receive, receive_end,
    shared_witness, start_owner, AttemptId, Store, EMPTY, SHARED_QUEUE_SLOTS, SLOT_BYTES,
};
use biolab_core::queue::scratch::{
    check_recovery_decision, DecisionCounts, RecoveryAction, RecoveryItem, RecoveryMatch,
    RecoveryPlan, RecoveryStage,
};
use biolab_core::queue::{ProcessCleanup, State};
use std::io::Write;

fn active(job_id: u64) -> AttemptId {
    AttemptId { job_id, attempt: 1 }
}

fn choices() -> Vec<RecoveryItem> {
    let mut items = vec![
        RecoveryItem::CancelWaiting(AttemptId {
            job_id: SHARED_QUEUE_SLOTS as u64 + 1,
            attempt: 0,
        }),
        RecoveryItem::Abandon(active(2)),
    ];
    items.extend(
        (3..=SHARED_QUEUE_SLOTS as u64)
            .rev()
            .map(|id| RecoveryItem::Hold(active(id))),
    );
    items.push(RecoveryItem::RetryWatched(active(1)));
    items
}

fn plan(store: &Store, items: &[RecoveryItem]) -> RecoveryPlan {
    RecoveryPlan::prepare(&store.queue, data(store), RecoveryAction::Resolve(items)).unwrap()
}

#[test]
fn one_live_witness_settles_only_its_attempt_after_losing_all_shared_reservations() {
    let capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(true);
    let mut initial = create(&store);
    let other = initial.submit(&["unrelated"]).unwrap()[0];
    let mut witness = shared_witness(&data(&store).join("delivery"));
    let child = witness.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = initial.watch_next(1, child).unwrap();
    drop(initial);
    let (mut owner, message) = start_owner(&capacity, store.queue.parent().unwrap());
    input.write_all(&message).unwrap();
    input.flush().unwrap();
    let mut signal = receive("entrega partilhada", move || signal.read_ready());
    watch.ready(&mut signal).unwrap();
    measure(&store, SHARED_QUEUE_SLOTS, 1);
    kill_storage(owner.0.as_mut().unwrap(), &store);
    measure(&store, 0, 1);
    let before = store.pair();
    let selection = choices();
    let held = plan(&store, &selection);
    assert_eq!(held.before().running, SHARED_QUEUE_SLOTS);
    assert_eq!(held.retries().collect::<Vec<_>>(), [active(1)]);
    assert_eq!(held.record().unwrap_err().stage, RecoveryStage::Preparation);
    assert!(plan(&store, &selection)
        .resume(&contract(), &mut [(&mut watch, EMPTY)])
        .is_err());
    assert_eq!(before, store.pair());
    let (status, channels) = receive_end(&mut watch, signal, input, b"C\0\0\0\x01");
    assert!(status.success());
    watch.finish(channels).unwrap();
    measure(&store, 0, 0);
    // Existir uma prova válida para 1/1 não dá cobertura nem a 2/1 nem ao lote.
    let mut wrong = selection.clone();
    *wrong.last_mut().unwrap() = RecoveryItem::Hold(active(1));
    wrong[1] = RecoveryItem::RetryWatched(active(2));
    assert!(plan(&store, &wrong)
        .resume(&contract(), &mut [(&mut watch, EMPTY)])
        .is_err());
    for tree in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert!(plan(&store, &selection)
            .resume(&contract(), &mut [(&mut watch, tree)])
            .is_err());
    }
    assert!(plan(&store, &selection)
        .resume(&contract(), &mut [])
        .is_err());
    assert_eq!(before, store.pair());
    let stale = plan(&store, &selection);
    let copy = store.queue.with_extension("before.tsv");
    let capture = plan(&store, &selection).preserve_for_resume(&copy).unwrap();
    assert_eq!(capture.plan().before().running, SHARED_QUEUE_SLOTS);
    assert!(!copy.exists());
    let saved = capture.save(&mut [(&mut watch, EMPTY)]).unwrap();
    assert_eq!(std::fs::read(&copy).unwrap(), before);
    assert_eq!(before, store.pair());
    let (queue, receipt) = saved
        .resume(&contract(), &mut [(&mut watch, EMPTY)])
        .unwrap();
    let decisions = DecisionCounts {
        abandoned: 1,
        cancelled_waiting: 1,
        requeued: 1,
    };
    assert_eq!(receipt.confirmed, decisions);
    assert_eq!(receipt.newly_interrupted, SHARED_QUEUE_SLOTS);
    assert_eq!(receipt.changed, SHARED_QUEUE_SLOTS + 1);
    assert_eq!(receipt.after.interrupted, SHARED_QUEUE_SLOTS - 2);
    assert_eq!((receipt.after.queued, receipt.after.cancelled), (2, 2));
    assert_eq!(queue.reserved_bytes(), 0);
    assert_eq!(queue.jobs()[1].state, State::Cancelled);
    assert_eq!(queue.jobs()[SHARED_QUEUE_SLOTS].attempts, 0);
    assert_eq!(queue.jobs()[SHARED_QUEUE_SLOTS].state, State::Cancelled);
    let sibling = queue.jobs().last().unwrap().clone();
    assert_eq!(
        (sibling.id, sibling.state, sibling.attempts),
        (other, State::Queued, 0)
    );
    drop(queue);
    let checked = check_recovery_decision(
        &store.queue,
        data(&store),
        &before,
        RecoveryAction::Resolve(&selection),
    )
    .unwrap()
    .unwrap();
    assert_eq!(checked.outcome, RecoveryMatch::Applied);
    assert_eq!(checked.current, receipt.after);
    assert_eq!(std::fs::read(&copy).unwrap(), before);
    let settled = store.pair();
    assert!(stale
        .resume(&contract(), &mut [(&mut watch, EMPTY)])
        .is_err());
    assert_eq!(settled, store.pair());

    let mut queue = open(&store);
    assert!(queue.start(&[other]).is_err());
    let mut attempt = queue.start(&[1]).unwrap().pop().unwrap();
    assert_eq!(attempt.id().attempt, 2);
    let result = live::succeed(&store, &mut queue, &mut attempt);
    assert_eq!(result.state, State::Succeeded);
    assert_eq!(result.captured_bytes, Some(SLOT_BYTES as u64));
    let report = queue.delivery_report(&[&attempt]).unwrap();
    let row = report.rows().first().unwrap();
    assert_eq!(row.id, attempt.id());
    assert_eq!((row.request_id, row.supervisor_exit), (2, Some(0)));
    assert_eq!(row.captured_bytes, result.captured_bytes);
    assert_eq!(queue.jobs().last(), Some(&sibling));
    drop(queue);
    measure(&store, 0, 0);
    let reopened = open(&store);
    assert_eq!(reopened.jobs()[0].state, State::Succeeded);
    assert_eq!(reopened.jobs()[0].attempts, 2);
    assert!(reopened.jobs()[2..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Interrupted && job.attempts == 1));
    assert_eq!(reopened.jobs().last(), Some(&sibling));
}

#[test]
fn shared_retry_requires_the_original_parent_even_when_both_subdirectories_move_together() {
    let _capacity = crate::contracts::disposable::capacity();
    use std::fs;
    let store = prepare(false);
    let mut queue = create(&store);
    let root = data(&store);
    let mut witness = shared_witness(&root.join("delivery"));
    let child = witness.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = queue.watch_next(1, child).unwrap();
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut signal = super::super::send_request(&mut queue, &mut attempts[0], &mut input, signal);
    watch.ready(&mut signal).unwrap();
    drop(queue);
    let (status, channels) = receive_end(&mut watch, signal, input, b"C\0\0\0\x01");
    assert!(status.success());
    watch.finish(channels).unwrap();
    let before = store.pair();
    let selection = [
        RecoveryItem::Abandon(active(2)),
        RecoveryItem::RetryWatched(active(1)),
    ];
    let other = store.queue.with_extension("other");
    fs::create_dir(&other).unwrap();
    for dir in ["slots", "delivery"] {
        fs::rename(root.join(dir), other.join(dir)).unwrap();
    }
    let different =
        RecoveryPlan::prepare(&store.queue, &other, RecoveryAction::Resolve(&selection)).unwrap();
    let failure = different
        .resume(&contract(), &mut [(&mut watch, EMPTY)])
        .err()
        .unwrap();
    assert_eq!(
        store.pair(),
        before,
        "a origem divergente não pode gravar a interrupção"
    );
    assert_eq!(failure.stage, RecoveryStage::Preparation);
    for dir in ["slots", "delivery"] {
        fs::rename(other.join(dir), root.join(dir)).unwrap();
    }
    let prefix = [
        RecoveryItem::Hold(active(1)),
        RecoveryItem::Abandon(active(2)),
    ];
    let first = plan(&store, &prefix).record().unwrap();
    assert_eq!(first.confirmed.abandoned, 1);
    let pending =
        || RecoveryPlan::prepare_remaining(&store.queue, root, &before, &selection).unwrap();
    assert!(pending().record().is_err());
    let (queue, receipt) = pending()
        .resume(&contract(), &mut [(&mut watch, EMPTY)])
        .unwrap();
    assert_eq!(receipt.confirmed.requeued, 1);
    assert_eq!(receipt.confirmed.abandoned, 0);
    assert_eq!(queue.jobs()[0].state, State::Queued);
    assert_eq!(queue.jobs()[1].state, State::Cancelled);
    drop(queue);
    let checked = check_recovery_decision(
        &store.queue,
        root,
        &before,
        RecoveryAction::Resolve(&selection),
    )
    .unwrap()
    .unwrap();
    assert_eq!(checked.outcome, RecoveryMatch::Applied);
}

#[test]
fn cancelled_waiting_prefix_keeps_only_the_watched_retry_for_a_new_review() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let _active = queue.start(&[1, 2, 3]).unwrap();
    drop(queue);
    let before = store.pair();
    let waiting = RecoveryItem::CancelWaiting(AttemptId {
        job_id: 4,
        attempt: 0,
    });
    let selection = [
        RecoveryItem::Hold(active(3)),
        waiting,
        RecoveryItem::RetryWatched(active(1)),
        RecoveryItem::Abandon(active(2)),
    ];
    assert_eq!(
        plan(&store, &selection).record().unwrap_err().stage,
        RecoveryStage::Preparation
    );
    assert_eq!(store.pair(), before);
    let mut prefix = selection;
    prefix[2] = RecoveryItem::Hold(active(1));
    let receipt = plan(&store, &prefix).record().unwrap();
    let settled = store.pair();
    let report = check_recovery_decision(
        &store.queue,
        data(&store),
        &before,
        RecoveryAction::Resolve(&selection),
    )
    .unwrap()
    .unwrap();
    assert_eq!(report.outcome, RecoveryMatch::AfterCancelWaiting);
    assert_eq!(report.current, receipt.after);
    let pending = report.remaining().unwrap();
    assert_eq!(pending, &[RecoveryItem::RetryWatched(active(1))]);
    assert_eq!(
        plan(&store, pending).record().unwrap_err().stage,
        RecoveryStage::Preparation
    );
    assert_eq!(store.pair(), settled);
}
