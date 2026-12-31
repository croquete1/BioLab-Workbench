//! A fila desaparece depois do sinal G. A prova externa nunca se torna
//! uma resposta da fila, um segundo comando ou uma testemunha de retoma.
use super::super::outcomes::resources;
use super::super::{data, open, SHARED_QUEUE_SLOTS};
use super::{
    begin, continue_together, create, launch, measure, prepare, require_wrong_channel, succeed,
    ChildGuard, DeliveryChoice, DeliveryResult, EchoDelivery, ProcessCleanup, State, Store, EMPTY,
};
use biolab_core::exchange::Status;
use biolab_core::queue::scratch::{echo::EchoReply, RecoveryAction, RecoveryPlan, RecoveryStage};
use std::fs;

fn continued<'a>(
    store: &Store,
    supervisor: &'a mut ChildGuard,
) -> (EchoDelivery<'a>, DeliveryResult) {
    let mut queue = create(store);
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut active = begin(&mut queue, &mut attempts[1], supervisor);
    let command = active.choose(&mut queue, &attempts[1], DeliveryChoice::Continue);
    let arrived = active.send(&command);
    drop(queue);
    arrived
}

#[test]
fn the_final_echo_survives_as_an_observation_but_never_as_a_capture_or_a_retry() {
    let _capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(true);
    let mut queue = create(&store);
    let ids = (1..=SHARED_QUEUE_SLOTS as u64).collect::<Vec<_>>();
    let mut attempts = queue.start(&ids).unwrap();
    let mut supervisor = launch(&store);
    let mut active = begin(&mut queue, &mut attempts[1], &mut supervisor);
    let command = active.choose(&mut queue, &attempts[1], DeliveryChoice::Continue);
    measure(&store, SHARED_QUEUE_SLOTS, 1);
    let before = store.pair();
    let (delivery, response) = active.send_then(&command, || drop(queue));
    assert!(delivery.preview_cancellation().is_err());
    let mut pending = delivery.observe_after_loss(response).unwrap();
    measure(&store, 0, 0);
    assert_eq!(pending.id(), attempts[1].id());
    assert_eq!(pending.changes().len(), SHARED_QUEUE_SLOTS);
    for (change, attempt) in pending.changes().iter().zip(&attempts) {
        assert_eq!(change.id, attempt.id());
        assert_eq!(
            (change.from, change.to),
            (State::Running, State::Interrupted)
        );
    }
    for tree in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert_eq!(
            pending.record(tree).unwrap_err().stage,
            RecoveryStage::Preparation
        );
        assert_eq!(store.pair(), before);
    }
    let (receipt, rows) = pending.record(EMPTY).unwrap();
    assert_eq!(receipt.newly_interrupted, SHARED_QUEUE_SLOTS);
    assert_eq!(receipt.after.interrupted, SHARED_QUEUE_SLOTS);
    assert_eq!(receipt.after.queued, 1);
    assert_eq!(receipt.after.total_attempts, SHARED_QUEUE_SLOTS as u64);
    assert_eq!(
        (receipt.confirmed.abandoned, receipt.confirmed.requeued),
        (0, 0)
    );
    let after = store.pair();
    assert!(pending.record(EMPTY).is_err());
    assert_eq!(rows.rows().len(), 1);
    let row = rows.rows()[0];
    assert_eq!(row.id, attempts[1].id());
    assert_eq!(
        (row.request_id, row.reply),
        (1001, EchoReply::Valid(Status::Ok))
    );
    assert_eq!(
        (row.state, row.supervisor_exit, row.captured_bytes),
        (State::Interrupted, Some(0), None)
    );
    assert!(row.tree_recheck.unwrap() >= row.observation.unwrap());
    let metadata = rows.to_json();
    assert!(metadata.contains(r#""source":"observed_after_loss""#));
    assert!(!metadata.contains("joint-"));
    let compared = resources(&store, &metadata, "json");
    assert!(
        compared.contains(r#""states":{"cancelled":0,"failed":0,"interrupted":1,"succeeded":0}"#)
    );
    assert!(compared.contains(r#""execution_authorized":false"#));
    let text = resources(&store, &metadata, "text");
    assert!(text.contains("Perda da abertura"));
    assert!(text.contains("2 | 1 | 1001 | interrompida | eco | 0"));
    assert_eq!(after, store.pair());

    let mut reopened = open(&store);
    for attempt in &attempts {
        let review = reopened.review(attempt.id()).unwrap();
        assert!(reopened.retry(&[(&review, EMPTY)]).is_err());
    }
    let next = SHARED_QUEUE_SLOTS as u64 + 1;
    let mut final_attempt = reopened.start(&[next]).unwrap();
    assert_eq!(
        succeed(&store, &mut reopened, &mut final_attempt[0]).state,
        State::Succeeded
    );
    assert!(reopened.jobs()[..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Interrupted && job.attempts == 1));
    assert_eq!(reopened.reserved_bytes(), 0);
    // Encerra também o marcador de exclusão scratch.active em Windows.
    drop(reopened);
    measure(&store, 0, 0);
}

#[test]
fn a_direct_confirmation_after_loss_does_not_invent_a_second_tree_reading() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut supervisor = launch(&store);
    let (delivery, result) = continued(&store, &mut supervisor);
    let mut exit = delivery.observe_after_loss(result).unwrap();
    let (receipt, rows) = exit.record(EMPTY).unwrap();
    assert_eq!(receipt.newly_interrupted, 2);
    assert_eq!(rows.rows()[0].tree_recheck, None);
    let metadata = rows.to_json();
    assert!(metadata.contains(r#""schema_version":2"#));
    let report = resources(&store, &metadata, "json");
    assert!(report.contains(r#""tree_recheck_ns":null"#));
    assert!(report.contains(r#""captured_bytes":null"#));
}

#[test]
fn the_original_response_and_the_unchanged_publication_are_both_required_after_loss() {
    let _capacity = crate::contracts::disposable::capacity();
    enum Conflict {
        Cancelled,
        Changed,
        StillOwned,
    }
    for case in [Conflict::Cancelled, Conflict::Changed, Conflict::StillOwned] {
        let store = prepare(false);
        let mut queue = create(&store);
        let mut attempts = queue.start(&[1, 2]).unwrap();
        let mut child = launch(&store);
        let mut active = begin(&mut queue, &mut attempts[0], &mut child);
        let choice = if matches!(case, Conflict::Cancelled) {
            DeliveryChoice::Cancel
        } else {
            DeliveryChoice::Continue
        };
        let command = active.choose(&mut queue, &attempts[0], choice);
        let (delivery, result) = active.send(&command);
        if matches!(case, Conflict::Changed) {
            queue.submit(&["different"]).unwrap();
        }
        let current = store.pair();
        if !matches!(case, Conflict::StillOwned) {
            drop(queue);
        }
        assert!(delivery.observe_after_loss(result).is_err());
        assert_eq!(store.pair(), current);
    }
}

#[test]
fn identical_messages_on_different_channels_cannot_account_for_an_interruption() {
    let _capacity = crate::contracts::disposable::capacity();
    let one = prepare(false);
    let two = prepare(false);
    let (mut left, mut right) = (create(&one), create(&two));
    let mut first_jobs = left.start(&[1, 2]).unwrap();
    let mut second_jobs = right.start(&[1, 2]).unwrap();
    let mut first = launch(&one);
    let mut second = launch(&two);
    let ([(a, x), (b, y)], deadline) = continue_together(
        (&mut left, &mut first_jobs[1], &mut first),
        (&mut right, &mut second_jobs[1], &mut second),
    );
    drop((left, right));
    measure(&one, 0, 0);
    measure(&two, 0, 0);
    let original = (one.pair(), two.pair());
    require_wrong_channel(a.observe_after_loss(y), deadline);
    require_wrong_channel(b.observe_after_loss(x), deadline);
    assert_eq!(original, (one.pair(), two.pair()));
}

#[test]
fn replacing_a_reviewed_original_by_the_same_bytes_invalidates_the_exit() {
    let _capacity = crate::contracts::disposable::capacity();
    for replace_record in [false, true] {
        let store = prepare(false);
        let mut supervisor = launch(&store);
        let (delivery, response) = continued(&store, &mut supervisor);
        let mut pending = delivery.observe_after_loss(response).unwrap();
        let path = if replace_record {
            store.queue.with_extension("checkpoint.lock")
        } else {
            store.queue.clone()
        };
        let before = store.pair();
        let previous = store.queue.with_extension("retained");
        fs::rename(&path, &previous).unwrap();
        fs::copy(&previous, &path).unwrap();
        assert_eq!(before, store.pair());
        assert_eq!(
            pending.record(EMPTY).unwrap_err().stage,
            RecoveryStage::Preparation
        );
        assert!(pending.record(EMPTY).is_err());
        assert_eq!(before, store.pair());
        assert_eq!(fs::read(previous).unwrap(), fs::read(path).unwrap());
    }
}

#[test]
fn after_loss_a_competing_publication_or_foreign_entry_blocks_the_entire_decision() {
    let _capacity = crate::contracts::disposable::capacity();
    for occupied in [true, false] {
        let store = prepare(false);
        let mut supervisor = launch(&store);
        let (delivery, result) = continued(&store, &mut supervisor);
        let mut pending = delivery.observe_after_loss(result).unwrap();
        let foreign = data(&store).join("delivery").join("preserve");
        if occupied {
            fs::write(&foreign, b"unknown").unwrap();
        } else {
            let competing =
                RecoveryPlan::prepare(&store.queue, data(&store), RecoveryAction::Interrupt)
                    .unwrap();
            assert_eq!(competing.record().unwrap().newly_interrupted, 2);
        }
        let before = store.pair();
        assert_eq!(
            pending.record(EMPTY).unwrap_err().stage,
            RecoveryStage::Preparation
        );
        if occupied {
            assert_eq!(fs::read(&foreign).unwrap(), b"unknown");
            fs::remove_file(foreign).unwrap();
        }
        assert!(pending.record(EMPTY).is_err());
        assert_eq!(before, store.pair());
        measure(&store, 0, 0);
    }
}
