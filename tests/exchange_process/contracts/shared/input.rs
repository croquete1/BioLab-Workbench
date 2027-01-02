//! A entrada só passa para o supervisor da tentativa observada, uma vez.
use super::{
    close_without_decision, create, id, kill_storage, launch, measure, open, plan, prepare,
    receive, refused, selection, start_owner, Duration, EchoQueue, Instant, Partial, State,
    WatchChannel, EMPTY, SHARED_QUEUE_SLOTS,
};
use biolab_core::exchange::encode_request;
use std::io::{ErrorKind, Write};

fn message(queue: &mut EchoQueue) -> Vec<u8> {
    let mut tasks = queue.start(&[1, 2]).unwrap();
    let frame = encode_request(&queue.issue(&mut tasks[0]).unwrap());
    let mut bytes = u32::try_from(frame.len()).unwrap().to_be_bytes().to_vec();
    bytes.extend(frame);
    bytes
}

fn no_notice(signal: WatchChannel) {
    let error = receive("recusa antes do primeiro byte", move || {
        Ok(signal.read_ready().err())
    });
    assert_eq!(error.unwrap().kind(), ErrorKind::UnexpectedEof);
}

#[test]
fn the_guard_never_releases_input_after_the_original_deadline() {
    let capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(true);
    let mut initial = create(&store);
    let budget = Duration::from_secs(initial.descriptor().requirements.timeout_s);
    let mut supervisor = launch(&store);
    let child = supervisor.0.as_mut().unwrap();
    let (mut guard, channel) = initial.guard_next_delivery(1, child).unwrap();
    let expiry = Instant::now() + budget;
    drop(initial);
    let (mut owner, frame) = start_owner(&capacity, store.queue.parent().unwrap());
    let before = store.pair();
    measure(&store, SHARED_QUEUE_SLOTS, 0);
    std::thread::sleep(expiry.saturating_duration_since(Instant::now()));
    assert!(owner.0.as_mut().unwrap().try_wait().unwrap().is_none());
    assert!(guard.take_input(&channel, &frame).is_err());
    assert!(guard.take_input(&channel, &frame).is_err());
    no_notice(channel);
    measure(&store, SHARED_QUEUE_SLOTS, 0);
    kill_storage(owner.0.as_mut().unwrap(), &store);
    assert!(guard.preview().is_err());
    drop(guard);
    refused(&mut supervisor);
    measure(&store, 0, 0);
    assert_eq!(before, store.pair());
    let mut queue = open(&store);
    assert!(queue.jobs()[..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Interrupted && job.attempts == 1));
    let lost = queue.review(id(1)).unwrap();
    let interrupted = store.pair();
    assert!(queue.retry(&[(&lost, EMPTY)]).is_err());
    assert_eq!(interrupted, store.pair());
}

#[test]
fn missing_input_a_foreign_channel_or_a_different_frame_cannot_be_repaired_by_resending() {
    let _capacity = crate::contracts::disposable::capacity();
    enum Invalid {
        Channel,
        Size,
        Payload,
        Extra,
    }
    for fault in [
        Invalid::Channel,
        Invalid::Size,
        Invalid::Payload,
        Invalid::Extra,
    ] {
        let store = prepare(false);
        let mut queue = create(&store);
        let mut first = launch(&store);
        let mut second = launch(&store);
        let child = first.0.as_mut().unwrap();
        let input = child.stdin.take().unwrap();
        assert!(queue.guard_next_delivery(1, child).is_err());
        assert!(child.stdout.is_some() && child.stderr.is_some());
        child.stdin = Some(input);
        let (mut guard, channel) = queue.guard_next_delivery(1, child).unwrap();
        let (other, foreign) = queue
            .guard_next_delivery(1, second.0.as_mut().unwrap())
            .unwrap();
        let original = message(&mut queue);
        let before = store.pair();
        let mut altered = original.clone();
        let mut selected = &channel;
        match fault {
            Invalid::Channel => selected = &foreign,
            Invalid::Size => altered[3] ^= 1,
            Invalid::Payload => *altered.last_mut().unwrap() ^= 1,
            Invalid::Extra => altered.push(0),
        }
        assert!(guard.take_input(selected, &altered).is_err());
        assert!(guard.take_input(&channel, &original).is_err());
        no_notice(channel);
        drop((guard, other));
        no_notice(foreign);
        refused(&mut first);
        refused(&mut second);
        assert_eq!(before, store.pair());
        measure(&store, 2, 0);
        drop(queue);
        measure(&store, 0, 0);
    }
}

#[test]
fn local_input_needs_the_original_owner_attempt_request_and_publication() {
    let _capacity = crate::contracts::disposable::capacity();
    enum Fault {
        Attempt,
        Message,
        Publication,
    }
    for fault in [Fault::Attempt, Fault::Message, Fault::Publication] {
        let store = prepare(false);
        let mut queue = create(&store);
        let mut attempts = queue.start(&[1, 2]).unwrap();
        let mut supervisor = launch(&store);
        let child = supervisor.0.as_mut().unwrap();
        let input = child.stdin.take().unwrap();
        assert!(queue.issue_delivery(&mut attempts[0], child).is_err());
        assert!(child.stdout.is_some() && child.stderr.is_some());
        child.stdin = Some(input);
        let (request, mut delivery, signal) =
            queue.issue_delivery(&mut attempts[0], child).unwrap();
        let original = queue.delivery_message(&request).unwrap();
        let mut frame = original.clone();
        let mut attempt = &attempts[0];
        match fault {
            Fault::Attempt => attempt = &attempts[1],
            Fault::Message => *frame.last_mut().unwrap() ^= 1,
            Fault::Publication => {
                queue.submit(&["another"]).unwrap();
            }
        }
        let before = store.pair();
        assert!(queue
            .take_delivery_input(attempt, &mut delivery, &signal, &frame)
            .is_err());
        assert!(queue
            .take_delivery_input(&attempts[0], &mut delivery, &signal, &original)
            .is_err());
        assert!(delivery.into_guard().is_err());
        no_notice(signal);
        refused(&mut supervisor);
        assert!(queue.issue(&mut attempts[1]).is_err());
        assert_eq!(store.pair(), before);
        measure(&store, 2, 0);
        drop(queue);
        measure(&store, 0, 0);
        let mut fresh = open(&store);
        let lost = fresh.review(id(1)).unwrap();
        assert!(fresh.retry(&[(&lost, EMPTY)]).is_err());
    }
}

#[test]
fn a_later_publication_cannot_move_a_local_prefix_to_another_decision() {
    let _capacity = crate::contracts::disposable::capacity();
    use biolab_core::queue::scratch::echo::DeliveryChoice;

    let store = prepare(false);
    let mut queue = create(&store);
    let mut attempts = queue.start(&[1]).unwrap();
    let mut supervisor = launch(&store);
    let mut live = super::super::begin(&mut queue, &mut attempts[0], &mut supervisor);
    queue.submit(&["after-prefix"]).unwrap();
    let before = store.pair();
    for choice in [DeliveryChoice::Continue, DeliveryChoice::Cancel] {
        assert!(queue
            .decide_delivery(&attempts[0], &mut live.delivery, &mut live.signal, choice)
            .is_err());
    }
    drop(live);
    refused(&mut supervisor);
    assert_eq!(store.pair(), before);
    measure(&store, 1, 0);
    drop(queue);
    measure(&store, 0, 0);
    let fresh = open(&store);
    assert_eq!(fresh.jobs()[0].state, State::Interrupted);
    assert_eq!(fresh.jobs().last().unwrap().state, State::Queued);
}

#[test]
fn the_exact_request_does_not_replace_the_missing_running_publication() {
    let _capacity = crate::contracts::disposable::capacity();
    let source = prepare(false);
    let frame = message(&mut create(&source));
    measure(&source, 0, 0);
    let store = prepare(false);
    let mut queue = create(&store);
    let mut supervisor = launch(&store);
    let child = supervisor.0.as_mut().unwrap();
    let (mut guard, channel) = queue.guard_next_delivery(1, child).unwrap();
    let before = store.pair();
    assert!(guard.take_input(&channel, &frame).is_err());
    assert_eq!(store.pair(), before);
    let original = message(&mut queue);
    assert_eq!(frame, original);
    assert!(guard.take_input(&channel, &original).is_err());
    no_notice(channel);
    drop(guard);
    refused(&mut supervisor);
    drop(queue);
    measure(&store, 0, 0);
}

#[test]
fn a_new_publication_after_input_cannot_replace_the_one_observed_before_the_first_byte() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let mut supervisor = launch(&store);
    let child = supervisor.0.as_mut().unwrap();
    let (mut guard, signal) = queue.guard_next_delivery(1, child).unwrap();
    let frame = message(&mut queue);
    let mut input = guard.take_input(&signal, &frame).unwrap();
    input.write_all(&frame).unwrap();
    input.flush().unwrap();
    let signal = receive("prefixo original", move || signal.read_ready());
    measure(&store, 2, 1);
    // A tentativa continua running, mas a imagem já é outra publicação válida.
    queue.submit(&["later"]).unwrap();
    drop(queue);
    let before = store.pair();
    let proposed = plan(&store, &selection(2, 1));
    assert!(guard.preview().is_err());
    close_without_decision(
        Partial {
            guard,
            signal,
            input,
        },
        proposed,
    );
    refused(&mut supervisor);
    assert_eq!(store.pair(), before);
    measure(&store, 0, 0);
    let queue = open(&store);
    assert_eq!(queue.jobs()[0].state, State::Interrupted);
    assert_eq!(queue.jobs().last().unwrap().state, State::Queued);
}
