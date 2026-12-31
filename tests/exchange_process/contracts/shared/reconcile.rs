//! A saída nativa e o fim dos canais não provam que a árvore está vazia.
use super::super::super::send_request;
use super::super::outcomes::resources;
use super::super::{data, open, receive_end, shared_witness, SHARED_QUEUE_SLOTS, SLOT_BYTES};
use super::Reply;
use super::{
    begin, create, launch, measure, prepare, DeliveryChoice, EchoAttempt, EchoQueue,
    ProcessCleanup, State, Store, EMPTY,
};
use biolab_core::exchange::Status;
use std::fs;

fn uncertain(
    store: &Store,
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
    choice: DeliveryChoice,
    tree: ProcessCleanup,
) {
    let mut child = launch(store);
    let mut active = begin(queue, attempt, &mut child);
    let command = active.choose(queue, attempt, choice);
    let before = store.pair();
    let (delivery, result) = active.send(&command);
    assert!(queue
        .complete_delivery(attempt, tree, delivery, result)
        .is_err());
    assert_eq!(store.pair(), before);
    assert!(queue.issue(attempt).is_err());
    assert!(queue.delivery_report(&[attempt]).is_err());
    assert!(
        queue.check_cancellation(attempt).is_err(),
        "a saída já foi observada, pedir nova paragem é uma segunda decisão"
    );
}

#[test]
fn the_terminated_supervisor_never_accepts_a_second_decision_even_during_cleanup() {
    let _capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(true);
    let mut queue = create(&store);
    let ids = (1..=SHARED_QUEUE_SLOTS as u64).collect::<Vec<_>>();
    let mut attempts = queue.start(&ids).unwrap();
    uncertain(
        &store,
        &mut queue,
        &mut attempts[0],
        DeliveryChoice::Continue,
        ProcessCleanup::Unconfirmed,
    );
    measure(&store, SHARED_QUEUE_SLOTS, 0);
    assert!(queue.jobs()[..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Running));
    assert!(queue.issue(&mut attempts[1]).is_err());
    assert!(queue
        .complete(&mut attempts[0], EMPTY, super::Completion::LaunchFailed)
        .is_err());
    let before = store.pair();
    assert!(attempts[0].awaiting_tree());
    for tree in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert!(queue.reconcile_delivery(&mut attempts[0], tree).is_err());
    }
    assert!(queue.reconcile_delivery(&mut attempts[1], EMPTY).is_err());
    assert_eq!(before, store.pair());
    let receipt = queue.reconcile_delivery(&mut attempts[0], EMPTY).unwrap();
    assert_eq!(receipt.state, State::Interrupted);
    assert_eq!(receipt.reply, Reply::Valid(Status::Ok));
    assert_eq!(receipt.captured_bytes, None);
    assert!(!attempts[0].awaiting_tree());
    measure(&store, SHARED_QUEUE_SLOTS - 1, 0);
    let loss = queue.review(attempts[0].id()).unwrap();
    assert!(queue.retry(&[(&loss, EMPTY)]).is_err());
    assert!(queue.reconcile_delivery(&mut attempts[0], EMPTY).is_err());
    let sibling = super::succeed(&store, &mut queue, &mut attempts[1]);
    assert_eq!(sibling.state, State::Succeeded);
    assert_eq!(sibling.captured_bytes, Some(SLOT_BYTES as u64));
    let report = queue
        .delivery_report(&[&attempts[0], &attempts[1]])
        .unwrap();
    let row = report.rows()[0];
    assert_eq!(
        (row.state, row.supervisor_exit, row.captured_bytes),
        (State::Interrupted, Some(0), None)
    );
    assert!(row.tree_recheck.unwrap() >= row.observation.unwrap());
    assert_eq!(report.rows()[1].tree_recheck, None);
    let before = store.pair();
    let json = report.to_json();
    assert!(json.contains(r#""schema_version":2"#));
    let compared = resources(&store, &json, "json");
    assert!(
        compared.contains(r#""states":{"cancelled":0,"failed":0,"interrupted":1,"succeeded":1}"#)
    );
    assert!(compared.contains(r#""tree_recheck_ns":null"#));
    assert!(compared.contains(r#""execution_authorized":false"#));
    let text = resources(&store, &json, "text");
    assert!(text.contains("1 | 1 | 1 | interrompida | eco | 0"));
    assert!(text.contains("2 | 1 | 1001 | concluída | eco | 0"));
    assert_eq!(before, store.pair());
    assert!(queue.jobs()[2..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Running));
    measure(&store, SHARED_QUEUE_SLOTS - 2, 0);
    drop(queue);
    measure(&store, 0, 0);
    let mut queue = open(&store);
    let loss = queue.review(attempts[0].id()).unwrap();
    assert!(queue.retry(&[(&loss, EMPTY)]).is_err());
    assert!(queue.reconcile_delivery(&mut attempts[0], EMPTY).is_err());
    assert_eq!(queue.jobs()[1].state, State::Succeeded);
}

#[test]
fn the_same_exit_number_does_not_transfer_cancellation_to_another_owner_or_attempt() {
    let _capacity = crate::contracts::disposable::capacity();
    let a = prepare(false);
    let b = prepare(false);
    let mut first = create(&a);
    let mut second = create(&b);
    let mut one = first.start(&[1, 2]).unwrap();
    let mut other = second.start(&[1]).unwrap().pop().unwrap();
    for (store, queue, attempt) in [(&a, &mut first, &mut one[0]), (&b, &mut second, &mut other)] {
        uncertain(
            store,
            queue,
            attempt,
            DeliveryChoice::Cancel,
            ProcessCleanup::ProcessesRemaining,
        );
    }
    let before = (a.pair(), b.pair());
    assert!(first.reconcile_delivery(&mut other, EMPTY).is_err());
    assert!(second.reconcile_delivery(&mut one[0], EMPTY).is_err());
    assert!(first.reconcile_delivery(&mut one[1], EMPTY).is_err());
    assert_eq!(before, (a.pair(), b.pair()));
    drop(second);
    let mut second = open(&b);
    assert!(second.reconcile_delivery(&mut other, EMPTY).is_err());
    assert_eq!(second.jobs()[0].state, State::Interrupted);
    assert!(one[0].awaiting_tree());
    let receipt = first.reconcile_delivery(&mut one[0], EMPTY).unwrap();
    assert_eq!(receipt.state, State::Cancelled);
    assert_eq!(receipt.reply, Reply::NotExpected);
    assert_eq!(receipt.captured_bytes, None);
    let confirmed = a.pair();
    assert!(first.reconcile_delivery(&mut one[0], EMPTY).is_err());
    assert_eq!(confirmed, a.pair());
    assert_eq!(
        super::succeed(&a, &mut first, &mut one[1]).state,
        State::Succeeded
    );
    let report = first.delivery_report(&[&one[0], &one[1]]).unwrap();
    let row = report.rows()[0];
    assert_eq!(row.supervisor_exit, Some(25));
    assert!(row.tree_recheck.unwrap() >= row.observation.unwrap());
    let text = resources(&a, &report.to_json(), "text");
    assert!(text.contains("1 | 1 | 1 | cancelada | sem resposta prevista | 25"));
    assert_eq!(first.reserved_bytes(), 0);
    drop(first);
    measure(&a, 0, 0);
}

#[test]
fn losing_exclusion_after_exit_does_not_reopen_the_publication_or_spend_the_other_slot() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let mut attempts = queue.start(&[1, 2]).unwrap();
    uncertain(
        &store,
        &mut queue,
        &mut attempts[0],
        DeliveryChoice::Cancel,
        ProcessCleanup::Unconfirmed,
    );
    let original = store.pair();
    let extra = data(&store).join("delivery").join("occupied");
    fs::write(&extra, b"preserve").unwrap();
    assert!(queue.reconcile_delivery(&mut attempts[0], EMPTY).is_err());
    assert_eq!(fs::read(&extra).unwrap(), b"preserve");
    fs::remove_file(extra).unwrap();
    assert!(!attempts[0].awaiting_tree());
    assert!(queue.reconcile_delivery(&mut attempts[0], EMPTY).is_err());
    assert!(queue.issue(&mut attempts[1]).is_err());
    assert_eq!(store.pair(), original);
    measure(&store, 2, 0);
    drop(queue);
    measure(&store, 0, 0);
    let queue = open(&store);
    assert!(queue.jobs()[..2]
        .iter()
        .all(|job| job.state == State::Interrupted));
}

#[test]
fn an_exit_witness_without_a_reply_may_end_the_interruption_but_cannot_supply_a_retry() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let mut witness = shared_witness(&data(&store).join("delivery"));
    let child = witness.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = queue.watch_next(1, child).unwrap();
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut signal = send_request(&mut queue, &mut attempts[0], &mut input, signal);
    watch.ready(&mut signal).unwrap();
    let (status, channels) = receive_end(&mut watch, signal, input, b"C\0\0\0\x01");
    assert!(status.success());
    watch.finish(channels).unwrap();
    let before = store.pair();
    assert!(queue
        .interrupt_watched(&mut attempts[0], ProcessCleanup::Unconfirmed, &mut watch)
        .is_err());
    assert!(queue
        .interrupt_watched(&mut attempts[0], EMPTY, &mut watch)
        .is_err());
    assert_eq!(before, store.pair());
    assert!(attempts[0].awaiting_tree());
    let receipt = queue.reconcile_delivery(&mut attempts[0], EMPTY).unwrap();
    assert_eq!(receipt.state, State::Interrupted);
    assert_eq!(receipt.reply, Reply::NotExpected);
    assert!(queue.delivery_report(&[&attempts[0]]).is_err());
    let loss = queue.review(attempts[0].id()).unwrap();
    assert!(queue.retry(&[(&loss, EMPTY)]).is_err());
    assert!(queue
        .retry_watched(&mut [(&loss, &mut watch, EMPTY)])
        .is_err());
    assert_eq!(
        super::succeed(&store, &mut queue, &mut attempts[1]).state,
        State::Succeeded
    );
    assert_eq!(queue.reserved_bytes(), 0);
    drop(queue);
    measure(&store, 0, 0);
}

#[test]
fn a_new_tree_reading_cannot_extend_the_original_delivery_deadline() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let mut first = queue.start(&[1]).unwrap().pop().unwrap();
    uncertain(
        &store,
        &mut queue,
        &mut first,
        DeliveryChoice::Cancel,
        ProcessCleanup::Unconfirmed,
    );
    assert!(first.awaiting_tree());
    let original = store.pair();
    std::thread::sleep(std::time::Duration::from_secs(
        queue.descriptor().requirements.timeout_s,
    ));
    assert!(queue.reconcile_delivery(&mut first, EMPTY).is_err());
    assert!(!first.awaiting_tree());
    assert_eq!(original, store.pair());
    assert!(queue.delivery_report(&[&first]).is_err());
    drop(queue);
    measure(&store, 0, 0);
}
