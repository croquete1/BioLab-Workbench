//! Perda do dono depois da entrega parcial. O controlador conserva o
//! supervisor original. Nenhum resultado é reconstruído a partir da fila.
#[path = "input.rs"]
mod input;

use super::super::{kill_storage, start_owner, AttemptId, FullCapacity, SHARED_QUEUE_SLOTS};
use super::{
    arm_both, begin, create, data, launch, measure, open, prepare, receive, require_wrong_channel,
    succeed, Active, ChildGuard, DeliveryChoice, DeliveryResult, EchoQueue, ProcessCleanup, State,
    Store, WatchChannel, EMPTY, SLOT_BYTES,
};
use biolab_core::queue::scratch::{
    check_recovery_decision,
    echo::{DeliveryGuard, EchoReply, StoppingDelivery},
    RecoveryAction, RecoveryItem, RecoveryMatch, RecoveryPlan, RecoveryStage,
};
use std::io::Write;
use std::process::ChildStdin;
use std::time::{Duration, Instant};

fn id(job_id: u64) -> AttemptId {
    AttemptId { job_id, attempt: 1 }
}

fn selection(count: u64, stopped: u64) -> Vec<RecoveryItem> {
    (1..=count)
        .map(|job| {
            if job == stopped {
                RecoveryItem::Abandon(id(job))
            } else {
                RecoveryItem::Hold(id(job))
            }
        })
        .collect()
}

fn plan(store: &Store, items: &[RecoveryItem]) -> RecoveryPlan {
    RecoveryPlan::prepare(&store.queue, data(store), RecoveryAction::Resolve(items)).unwrap()
}

struct Partial<'a> {
    guard: DeliveryGuard<'a>,
    signal: WatchChannel,
    input: ChildStdin,
}

impl<'a> Partial<'a> {
    fn local(store: &Store, child: &'a mut ChildGuard) -> Self {
        let mut queue = create(store);
        let mut attempts = queue.start(&[1, 2]).unwrap();
        Self::from_active(begin(&mut queue, &mut attempts[0], child))
    }

    fn pair(
        (one, first): (&Store, &'a mut ChildGuard),
        (two, second): (&Store, &'a mut ChildGuard),
    ) -> ([Self; 2], Instant) {
        let (mut a, mut b) = (create(one), create(two));
        let mut x = a.start(&[1, 2]).unwrap();
        let mut y = b.start(&[1, 2]).unwrap();
        let (both, deadline) = arm_both((&mut a, &mut x[0], first), (&mut b, &mut y[0], second));
        (both.map(Self::from_active), deadline)
    }

    fn from_active(active: Active<'a>) -> Self {
        Self {
            guard: active.delivery.into_guard().unwrap(),
            signal: active.signal,
            input: active.input,
        }
    }

    #[track_caller]
    fn send(self, decision: RecoveryPlan, reverse: bool) -> (StoppingDelivery<'a>, DeliveryResult) {
        let (stopping, exit, result) = self.stop(decision, reverse);
        let expected = if reverse { 0 } else { 25 };
        let observed = exit.code();
        assert!(
            observed == Some(expected),
            "saída do supervisor: esperada={expected} observada={observed:?}"
        );
        (stopping, result.unwrap())
    }

    fn stop(
        self,
        decision: RecoveryPlan,
        reverse: bool,
    ) -> (
        StoppingDelivery<'a>,
        std::process::ExitStatus,
        std::io::Result<DeliveryResult>,
    ) {
        let Self {
            guard,
            mut signal,
            mut input,
        } = self;
        assert_eq!(guard.id(), id(1));
        let (mut stop, mut stopping) = guard.stop(decision, &mut signal).unwrap();
        assert_eq!(&stop, b"C\0\0\0\x01");
        assert!(stopping.exit_status().unwrap().is_none());
        if reverse {
            stop[0] = b'G';
        }
        input.write_all(&stop).unwrap();
        drop(input);
        let result = receive("fim da entrega após perda do dono", move || {
            Ok(signal.read_delivery())
        });
        let deadline = Instant::now() + Duration::from_secs(5);
        let exit = loop {
            if let Some(exit) = stopping.exit_status().unwrap() {
                break exit;
            }
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(5));
        };
        (stopping, exit, result)
    }
}

fn lose_storage<'a>(
    capacity: &FullCapacity,
    store: &Store,
    mut initial: EchoQueue,
    supervisor: &'a mut ChildGuard,
) -> (Partial<'a>, RecoveryPlan) {
    let started = Instant::now();
    let child = supervisor.0.as_mut().unwrap();
    let (mut guard, signal) = initial.guard_next_delivery(1, child).unwrap();
    drop(initial);
    let (mut owner, message) = start_owner(capacity, store.queue.parent().unwrap());
    assert!(owner.0.as_mut().unwrap().try_wait().unwrap().is_none());
    let mut input = guard.take_input(&signal, &message).unwrap_or_else(|cause| {
        panic!(
            "entrada inicial recusada após {:?}: {cause}",
            started.elapsed()
        )
    });
    assert!(guard.take_input(&signal, &message).is_err());
    input.write_all(&message).unwrap();
    input.flush().unwrap();
    let signal = receive("primeiro bloco entregue", move || signal.read_ready());
    measure(store, SHARED_QUEUE_SLOTS, 1);
    let items = selection(SHARED_QUEUE_SLOTS as u64, 1);
    assert!(guard.preview().is_err());
    assert!(
        RecoveryPlan::prepare(&store.queue, data(store), RecoveryAction::Resolve(&items)).is_err()
    );
    kill_storage(owner.0.as_mut().unwrap(), store);
    measure(store, 0, 1);
    let before = store.pair();
    let review = guard.preview().unwrap();
    assert_eq!(review.changes(), plan(store, &items).changes());
    assert_eq!(review.before().running, SHARED_QUEUE_SLOTS);
    assert_eq!(before, store.pair());
    (
        Partial {
            guard,
            signal,
            input,
        },
        review,
    )
}

#[test]
fn losing_both_the_storage_owner_and_the_last_witness_during_a_stop_confirms_no_attempt() {
    let capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(true);
    let initial = create(&store);
    let mut observer = super::outside(&store, "lose-stop");
    let (pending, review) = lose_storage(&capacity, &store, initial, &mut observer);
    let before = store.pair();
    let (_stop, exit, result) = pending.stop(review, false);
    assert!(exit.success());
    assert_eq!(
        result.err().unwrap().kind(),
        std::io::ErrorKind::UnexpectedEof
    );
    measure(&store, 0, 0);
    assert_eq!(before, store.pair());
    let mut queue = open(&store);
    assert!(queue.jobs()[..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Interrupted && job.attempts == 1));
    let lost = queue.review(id(1)).unwrap();
    assert!(queue.retry(&[(&lost, EMPTY)]).is_err());
    let last = queue.jobs().last().unwrap().clone();
    assert_eq!((last.state, last.attempts), (State::Queued, 0));
    let mut next = queue.start(&[last.id]).unwrap().pop().unwrap();
    let receipt = succeed(&store, &mut queue, &mut next);
    assert_eq!(receipt.state, State::Succeeded);
    assert_eq!(receipt.id, id(last.id));
    assert_eq!(queue.jobs()[0].state, State::Interrupted);
    drop(queue);
    measure(&store, 0, 0);
}

#[test]
fn the_original_supervisor_stops_after_abrupt_storage_loss_and_preserves_every_sibling() {
    let capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(true);
    let initial = create(&store);
    let mut supervisor = launch(&store);
    let (pending, review) = lose_storage(&capacity, &store, initial, &mut supervisor);
    let items = selection(SHARED_QUEUE_SLOTS as u64, 1);
    let before = store.pair();
    let (stop, result) = pending.send(review, false);
    measure(&store, 0, 0);
    assert_eq!(before, store.pair());
    let (receipt, report) = stop.record(result, EMPTY).unwrap();
    assert_eq!(receipt.confirmed.abandoned, 1);
    assert_eq!(receipt.confirmed.requeued, 0);
    assert_eq!(receipt.newly_interrupted, SHARED_QUEUE_SLOTS);
    assert_eq!(receipt.after.interrupted, SHARED_QUEUE_SLOTS - 1);
    assert_eq!((receipt.after.cancelled, receipt.after.queued), (1, 1));
    assert_eq!(report.rows().len(), 1);
    let row = report.rows()[0];
    assert_eq!(row.id, id(1));
    assert_eq!((row.request_id, row.supervisor_exit), (1, Some(25)));
    assert_eq!(
        (row.state, row.reply),
        (State::Cancelled, EchoReply::NotExpected)
    );
    assert_eq!(row.captured_bytes, None);
    assert!(row.observation.unwrap().as_secs() < report.descriptor().requirements.timeout_s);
    let comparison = check_recovery_decision(
        &store.queue,
        data(&store),
        &before,
        RecoveryAction::Resolve(&items),
    )
    .unwrap()
    .unwrap();
    assert_eq!(comparison.outcome, RecoveryMatch::Applied);
    assert_eq!(comparison.current, receipt.after);
    let mut queue = open(&store);
    assert!(queue.start(&[1]).is_err());
    assert_eq!(queue.jobs()[0].state, State::Cancelled);
    for other in &queue.jobs()[1..SHARED_QUEUE_SLOTS] {
        assert_eq!((other.state, other.attempts), (State::Interrupted, 1));
    }
    let lost = queue.review(id(2)).unwrap();
    assert!(queue.retry(&[(&lost, EMPTY)]).is_err());
    let last = queue.jobs().last().unwrap().clone();
    assert_eq!((last.state, last.attempts), (State::Queued, 0));
    let mut task = queue.start(&[last.id]).unwrap().pop().unwrap();
    let done = succeed(&store, &mut queue, &mut task);
    assert_eq!(
        (done.state, done.captured_bytes),
        (State::Succeeded, Some(SLOT_BYTES as u64))
    );
    drop(queue);
    measure(&store, 0, 0);
}

#[test]
fn loss_before_deciding_uses_the_same_channels_and_cannot_extend_the_cancellation() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut supervisor = launch(&store);
    let pending = Partial::local(&store, &mut supervisor);
    let review = plan(&store, &selection(2, 1));
    let (stop, result) = pending.send(review, false);
    let (receipt, report) = stop.record(result, EMPTY).unwrap();
    assert_eq!(receipt.changed, 2);
    assert_eq!(report.rows()[0].id, id(1));
    assert_eq!(report.rows()[0].supervisor_exit, Some(25));
    assert!(!report.to_json().contains("joint-"));
    let queue = open(&store);
    assert_eq!(queue.jobs()[0].state, State::Cancelled);
    assert_eq!(queue.jobs()[1].state, State::Interrupted);
    assert!(queue.jobs()[2..]
        .iter()
        .all(|job| job.state == State::Queued && job.attempts == 0));
}

#[test]
fn exit_without_the_expected_decision_or_tree_confirmation_never_publishes_any_phase() {
    let _capacity = crate::contracts::disposable::capacity();
    for (reverse, tree) in [
        (true, EMPTY),
        (false, ProcessCleanup::ProcessesRemaining),
        (false, ProcessCleanup::Unconfirmed),
    ] {
        let store = prepare(false);
        let mut supervisor = launch(&store);
        let pending = Partial::local(&store, &mut supervisor);
        let before = store.pair();
        let (stop, result) = pending.send(plan(&store, &selection(2, 1)), reverse);
        assert_eq!(
            stop.record(result, tree).unwrap_err().stage,
            RecoveryStage::Preparation
        );
        assert_eq!(before, store.pair());
        measure(&store, 0, 0);
        let mut reopened = open(&store);
        let review = reopened.review(id(1)).unwrap();
        assert!(reopened.retry(&[(&review, EMPTY)]).is_err());
    }
}

#[test]
fn identical_exit_codes_from_two_live_supervisors_are_not_exchangeable() {
    let _capacity = crate::contracts::disposable::capacity();
    let (a, b) = (prepare(false), prepare(false));
    let (mut first, mut second) = (launch(&a), launch(&b));
    let ([x, y], deadline) = Partial::pair((&a, &mut first), (&b, &mut second));
    let before = (a.pair(), b.pair());
    // Ambos já estão armados. Não condicionar o segundo sinal à saída do primeiro.
    let one = plan(&a, &selection(2, 1));
    let two = plan(&b, &selection(2, 1));
    let ((left, p), (right, q)) = std::thread::scope(|scope| {
        let pending = scope.spawn(|| x.send(one, false));
        let other = y.send(two, false);
        (pending.join().unwrap(), other)
    });
    for failure in [left.record(q, EMPTY), right.record(p, EMPTY)] {
        let observed = failure.map_err(|rejected| {
            assert_eq!(rejected.stage, RecoveryStage::Preparation);
            rejected.cause
        });
        require_wrong_channel(observed, deadline);
    }
    assert_eq!(before, (a.pair(), b.pair()));
    measure(&a, 0, 0);
    measure(&b, 0, 0);
}

#[test]
fn a_live_decision_cannot_be_resent_after_the_owner_disappears() {
    let _capacity = crate::contracts::disposable::capacity();
    for choice in [DeliveryChoice::Continue, DeliveryChoice::Cancel] {
        let store = prepare(false);
        let mut queue = create(&store);
        let mut attempts = queue.start(&[1]).unwrap();
        let mut child = launch(&store);
        let mut active = begin(&mut queue, &mut attempts[0], &mut child);
        let decision = active.choose(&mut queue, &attempts[0], choice);
        let (delivery, _) = active.send(&decision);
        drop(queue);
        let before = store.pair();
        assert!(delivery.into_guard().is_err());
        assert_eq!(before, store.pair());
        measure(&store, 0, 0);
    }
}

#[test]
fn the_tree_can_be_observed_again_without_resending_or_republishing_the_stop() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut child = launch(&store);
    let pending = Partial::local(&store, &mut child);
    let before = store.pair();
    let (stop, result) = pending.send(plan(&store, &selection(2, 1)), false);
    let mut observed = stop.observe_exit(result).unwrap();
    for tree in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert_eq!(
            observed.record(tree).unwrap_err().stage,
            RecoveryStage::Preparation
        );
        assert_eq!(store.pair(), before);
        measure(&store, 0, 0);
    }
    let (_, report) = observed.record(EMPTY).unwrap();
    let row = &report.rows()[0];
    assert_eq!(row.id, id(1));
    assert!(row
        .tree_recheck
        .is_some_and(|time| Some(time) >= row.observation));
    assert!(report.to_json().contains(r#""schema_version":2"#));
    let after = store.pair();
    assert_ne!(before, after);
    assert!(observed.record(EMPTY).is_err());
    assert_eq!(store.pair(), after);
}

#[test]
fn publication_by_a_different_owner_during_exit_never_supplies_a_stop_receipt() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut child = launch(&store);
    let pending = Partial::local(&store, &mut child);
    let (stop, result) = pending.send(plan(&store, &selection(2, 1)), false);
    let mut confirmed = stop.observe_exit(result).unwrap();
    let mut queue = open(&store);
    queue.submit(&["another-owner"]).unwrap();
    let current = store.pair();
    drop(queue);
    assert!(confirmed.record(EMPTY).is_err());
    assert_eq!(store.pair(), current);
    let reopened = open(&store);
    assert_eq!(reopened.jobs()[0].state, State::Interrupted);
    assert_eq!(reopened.jobs().last().unwrap().state, State::Queued);
    assert_eq!(reopened.jobs().last().unwrap().attempts, 0);
}

#[test]
fn unrelated_content_in_the_released_delivery_blocks_the_first_write_and_survives() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut child = launch(&store);
    let pending = Partial::local(&store, &mut child);
    let before = store.pair();
    let (stop, result) = pending.send(plan(&store, &selection(2, 1)), false);
    let mut observed = stop.observe_exit(result).unwrap();
    let path = data(&store).join("delivery").join("keep");
    std::fs::write(&path, b"preserve").unwrap();
    assert_eq!(
        observed.record(EMPTY).unwrap_err().stage,
        RecoveryStage::Preparation
    );
    assert_eq!(std::fs::read(&path).unwrap(), b"preserve");
    assert_eq!(store.pair(), before);
    std::fs::remove_file(&path).unwrap();
    assert!(observed.record(EMPTY).is_err());
    assert_eq!(store.pair(), before);
}

fn close_without_decision(pending: Partial<'_>, review: RecoveryPlan) {
    let Partial {
        guard,
        mut signal,
        input,
    } = pending;
    assert!(guard.stop(review, &mut signal).is_err());
    drop(input);
    drop(signal);
}

fn refused(child: &mut ChildGuard) {
    let child = child.0.as_mut().unwrap();
    let deadline = Instant::now() + Duration::from_secs(15);
    loop {
        if let Some(exit) = child.try_wait().unwrap() {
            assert_eq!(exit.code(), Some(24));
            return;
        }
        assert!(Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(5));
    }
}

#[test]
fn a_proposal_for_another_attempt_or_an_extra_action_never_yields_a_command() {
    let _capacity = crate::contracts::disposable::capacity();
    for items in [
        selection(2, 2),
        vec![RecoveryItem::Abandon(id(1)), RecoveryItem::Abandon(id(2))],
        vec![
            RecoveryItem::Abandon(id(1)),
            RecoveryItem::RetryWatched(id(2)),
        ],
        vec![
            RecoveryItem::Abandon(id(1)),
            RecoveryItem::Hold(id(2)),
            RecoveryItem::CancelWaiting(AttemptId {
                job_id: 3,
                attempt: 0,
            }),
        ],
    ] {
        let store = prepare(false);
        let mut child = launch(&store);
        let pending = Partial::local(&store, &mut child);
        let before = store.pair();
        close_without_decision(pending, plan(&store, &items));
        refused(&mut child);
        assert_eq!(store.pair(), before);
        measure(&store, 0, 0);
    }
}

#[test]
fn a_foreign_review_with_the_same_versions_cannot_control_either_child() {
    let _capacity = crate::contracts::disposable::capacity();
    let (a, b) = (prepare(false), prepare(false));
    let (mut first, mut second) = (launch(&a), launch(&b));
    let ([x, y], deadline) = Partial::pair((&a, &mut first), (&b, &mut second));
    let before = (a.pair(), b.pair());
    let left = plan(&a, &selection(2, 1));
    let right = plan(&b, &selection(2, 1));
    close_without_decision(x, right);
    close_without_decision(y, left);
    assert!(Instant::now() < deadline);
    refused(&mut first);
    refused(&mut second);
    assert_eq!(before, (a.pair(), b.pair()));
    measure(&a, 0, 0);
    measure(&b, 0, 0);
}

#[test]
fn losing_the_queue_after_the_cancel_signal_can_settle_the_original_exit_without_a_second_command()
{
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let mut jobs = queue.start(&[1, 2]).unwrap();
    let mut supervisor = launch(&store);
    let mut active = begin(&mut queue, &mut jobs[0], &mut supervisor);
    let command = active.choose(&mut queue, &jobs[0], DeliveryChoice::Cancel);
    let (delivery, response) = active.send(&command);
    let before = store.pair();
    drop(queue);
    measure(&store, 0, 0);
    let decision = delivery.preview_cancellation().unwrap();
    assert_eq!(decision.changes(), plan(&store, &selection(2, 1)).changes());
    let stop = delivery.recover_cancellation(decision).unwrap();
    assert_eq!(before, store.pair());
    let (receipt, rows) = stop.record(response, EMPTY).unwrap();
    assert_eq!(receipt.confirmed.abandoned, 1);
    assert_eq!(rows.rows()[0].supervisor_exit, Some(25));
    let queue = open(&store);
    assert_eq!(queue.jobs()[0].state, State::Cancelled);
    assert_eq!(queue.jobs()[1].state, State::Interrupted);
}

#[test]
fn confirmation_after_owner_loss_requires_cancel_and_the_exact_publication_at_readiness() {
    let _capacity = crate::contracts::disposable::capacity();
    for choice in [DeliveryChoice::Cancel, DeliveryChoice::Continue] {
        let store = prepare(false);
        let mut queue = create(&store);
        let mut jobs = queue.start(&[1, 2]).unwrap();
        let mut supervisor = launch(&store);
        let mut active = begin(&mut queue, &mut jobs[0], &mut supervisor);
        let command = active.choose(&mut queue, &jobs[0], choice);
        let (delivery, _) = active.send(&command);
        if choice == DeliveryChoice::Cancel {
            // Os IDs, versões e estados do lote ativo permanecem iguais.
            queue.submit(&["different-publication"]).unwrap();
        }
        let current = store.pair();
        drop(queue);
        let review = plan(&store, &selection(2, 1));
        assert!(delivery.preview_cancellation().is_err());
        assert!(delivery.recover_cancellation(review).is_err());
        assert_eq!(current, store.pair());
        measure(&store, 0, 0);
    }
}

#[test]
fn a_new_tree_observation_does_not_extend_the_deadline_of_the_first_decision() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut child = launch(&store);
    let pending = Partial::local(&store, &mut child);
    let before = store.pair();
    let (stop, result) = pending.send(plan(&store, &selection(2, 1)), false);
    let mut observed = stop.observe_exit(result).unwrap();
    assert!(observed.record(ProcessCleanup::Unconfirmed).is_err());
    // O prazo de dez segundos é o do descritor, já a contar antes da entrega.
    std::thread::sleep(Duration::from_secs(10));
    assert_eq!(
        observed.record(EMPTY).unwrap_err().stage,
        RecoveryStage::Preparation
    );
    assert_eq!(store.pair(), before);
    measure(&store, 0, 0);
}

#[test]
fn the_guard_reviews_a_full_queue_without_recreating_ten_thousand_attempts() {
    let _capacity = crate::contracts::disposable::capacity();
    use biolab_core::queue::MAX_JOBS;
    let store = prepare(false);
    let mut queue = create(&store);
    let first = queue.jobs().len() + 1;
    let keys: Vec<_> = (first..=MAX_JOBS)
        .map(|id| format!("pending-{id}"))
        .collect();
    let batch: Vec<_> = keys.iter().map(String::as_str).collect();
    let ids = queue.submit(&batch).unwrap();
    assert_eq!(ids.last().copied(), Some(MAX_JOBS as u64));
    let mut attempts = queue.start(&[1, 2, 3]).unwrap();
    let waiting = queue.jobs()[3..].to_vec();
    let mut child = launch(&store);
    let active = begin(&mut queue, &mut attempts[0], &mut child);
    let guard = active.delivery.into_guard().unwrap();
    drop(queue);
    let decision = guard.preview().unwrap();
    assert_eq!(decision.changes().len(), 3);
    assert_eq!(decision.before().running, 3);
    assert_eq!(decision.before().queued, MAX_JOBS - 3);
    let (stopping, result) = Partial {
        guard,
        signal: active.signal,
        input: active.input,
    }
    .send(decision, false);
    let (receipt, rows) = stopping.record(result, EMPTY).unwrap();
    assert_eq!(receipt.changed, 3);
    assert_eq!(rows.rows().len(), 1);
    let mut reopened = open(&store);
    assert_eq!(reopened.jobs()[0].state, State::Cancelled);
    assert_eq!(reopened.jobs()[1].state, State::Interrupted);
    assert_eq!(reopened.jobs()[2].state, State::Interrupted);
    assert_eq!(&reopened.jobs()[3..], &waiting);
    assert_eq!(reopened.submit(&batch).unwrap(), ids);
    assert!(reopened.submit(&["one-more"]).is_err());
    assert_eq!(&reopened.jobs()[3..], &waiting);
}
