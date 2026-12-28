//! Uma fotografia anterior pode ser válida isoladamente. Verificar também
//! a continuidade do registo original antes de emitir outro pedido.
use super::{
    observe, record_fixture_batch, run, spec, FixtureContracts, Queue, Site, State, EMPTY,
};
use biolab_core::recovery::CustodiedAttempt;
use std::fs;

fn one() -> (Site, Queue, FixtureContracts, CustodiedAttempt) {
    let (site, mut queue, mut contracts) = Site::new();
    contracts
        .submit(&mut queue, &[spec("key", b"alpha")])
        .unwrap();
    let attempt = contracts
        .start(&mut queue, &site.areas, &[1])
        .unwrap()
        .pop()
        .unwrap();
    queue.interrupt(1).unwrap();
    (site, queue, contracts, attempt.into_custody())
}

fn queued_snapshot(site: &Site) -> String {
    let text = String::from_utf8(site.bytes()).unwrap();
    let header = text.lines().next().unwrap();
    let (prefix, _) = header.rsplit_once('\t').unwrap();
    format!("{prefix}\t0\nbiolab-queue\t1\n1\tkey\tfixture-adapter\tqueued\t1\n---\n")
}

#[test]
fn older_snapshot_cannot_reassign_an_already_reserved_request_range() {
    let (site, mut queue, mut contracts) = Site::new();
    let previous = site.bytes();
    contracts
        .submit(&mut queue, &[spec("original", b"data")])
        .unwrap();
    let current = site.bytes();
    drop(queue);
    fs::write(&site.path, &previous).unwrap();
    let mut rolled_back = Queue::open_tracked(&site.path).unwrap();
    assert!(contracts
        .submit(&mut rolled_back, &[spec("new", b"different")])
        .is_err());
    assert_eq!(site.bytes(), previous);
    drop(rolled_back);
    fs::write(&site.path, &current).unwrap();
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(
        contracts
            .submit(&mut queue, &[spec("original", b"data")])
            .unwrap(),
        [1]
    );
    assert_eq!(
        contracts
            .submit(&mut queue, &[spec("new", b"different")])
            .unwrap(),
        [2]
    );
}

#[test]
fn a_queued_row_alone_cannot_replace_the_guard_or_the_publication_of_a_retry() {
    for removed in [false, true] {
        let (site, queue, mut contracts, mut original) = one();
        let replacement = queued_snapshot(&site);
        let before = site.bytes();
        if removed {
            let pending = original.recovery(&queue).unwrap();
            let receipt = queue.release_custodied(pending, EMPTY).unwrap();
            // Não houve uma recolocação na fila.
            drop(receipt);
        }
        let count = usize::from(!removed);
        drop(queue);
        fs::write(&site.path, &replacement).unwrap();
        let mut rolled_back = Queue::open_tracked(&site.path).unwrap();
        assert!(contracts
            .start(&mut rolled_back, &site.areas, &[1])
            .is_err());
        assert_eq!(site.bytes(), replacement.as_bytes());
        assert_eq!(fs::read_dir(&site.areas).unwrap().count(), count);
        drop(rolled_back);
        // O documento original ainda permite recuperar com a guarda original.
        fs::write(&site.path, &before).unwrap();
        let mut queue = Queue::open_tracked(&site.path).unwrap();
        let pending = original.recovery(&queue).unwrap();
        queue.recover_custodied(vec![(pending, EMPTY)]).unwrap();
        let retry = contracts.start(&mut queue, &site.areas, &[1]).unwrap();
        assert_eq!(retry[0].request(&queue).unwrap().request_id, 2);
        queue.cancel(1).unwrap();
        site.clean(&mut queue, retry);
    }
}

#[test]
fn a_previous_working_copy_cannot_turn_a_recorded_terminal_result_into_a_retry() {
    let (site, mut queue, mut contracts) = Site::new();
    let entry = spec("key", b"answer");
    contracts.submit(&mut queue, &[entry]).unwrap();
    let mut original = contracts
        .start(&mut queue, &site.areas, &[1])
        .unwrap()
        .pop()
        .unwrap();
    let running = site.bytes();
    let result = run(&original, &queue, "attempt-echo");
    let observation = observe(&queue, &mut original, &result);
    record_fixture_batch(&mut queue, vec![observation]).unwrap();
    let confirmed = site.bytes();
    drop(queue);
    fs::write(&site.path, &running).unwrap();
    let mut restored = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(restored.get(1).unwrap().state, State::Interrupted);
    let at_review = site.bytes();
    let mut guard = original.into_custody();
    assert!(guard.recovery(&restored).is_err());
    assert!(contracts.submit(&mut restored, &[entry]).is_err());
    assert_eq!(site.bytes(), at_review);
    assert_eq!(fs::read(&site.echoes()[0]).unwrap(), b"answer");
    drop(restored);
    fs::write(&site.path, &confirmed).unwrap();
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let pending = guard.terminal(&queue).unwrap();
    queue.finish_custodied(vec![(pending, EMPTY)]).unwrap();
    assert!(site.echoes().is_empty());
}

#[test]
fn a_reappearing_area_revokes_the_published_retry_even_after_disappearing_again() {
    let (site, mut queue, mut contracts, mut original) = one();
    let report = queue.inspect_areas(&site.areas).unwrap();
    let old = site.areas.join(&report.areas[0].name);
    let pending = original.recovery(&queue).unwrap();
    let released = queue.release_custodied(pending, EMPTY).unwrap();
    queue.requeue_released(&[&released]).unwrap();
    let before = site.bytes();
    fs::create_dir(&old).unwrap();
    assert!(contracts.start(&mut queue, &site.areas, &[1]).is_err());
    fs::remove_dir(&old).unwrap();
    assert!(contracts.start(&mut queue, &site.areas, &[1]).is_err());
    assert_eq!(site.bytes(), before);
    assert_eq!(fs::read_dir(&site.areas).unwrap().count(), 0);
}

#[test]
fn finishing_a_released_area_never_turns_its_old_receipt_into_a_retry() {
    let (site, mut queue, mut contracts, mut original) = one();
    let before = site.bytes();
    let pending = original.recovery(&queue).unwrap();
    let _not_committed = queue.release_custodied(pending, EMPTY).unwrap();
    let snapshot = super::TrackedSnapshot::parse(&before).unwrap();
    queue.cancel_reviewed(&snapshot, &[1]).unwrap();
    let terminal = original.terminal(&queue).unwrap();
    queue.finish_custodied(vec![(terminal, EMPTY)]).unwrap();
    assert!(site.echoes().is_empty());
    drop(queue);
    fs::write(&site.path, &before).unwrap();
    let mut previous = Queue::open_tracked(&site.path).unwrap();
    assert!(original.recovery(&previous).is_err());
    assert!(contracts
        .submit(&mut previous, &[spec("key", b"alpha")])
        .is_err());
    assert_eq!(site.bytes(), before);
}

#[test]
fn a_published_receipt_survives_reopening_but_never_authorises_a_third_attempt() {
    let (site, mut queue, mut contracts, mut original) = one();
    let pending = original.recovery(&queue).unwrap();
    let receipt = queue.release_custodied(pending, EMPTY).unwrap();
    queue.requeue_released(&[&receipt]).unwrap();
    drop(receipt);
    drop(original);
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let second = contracts.start(&mut queue, &site.areas, &[1]).unwrap();
    assert_eq!(second[0].request(&queue).unwrap().request_id, 2);
    let fabricated = queued_snapshot(&site).replace("\tqueued\t1\n", "\tqueued\t2\n");
    drop(second);
    drop(queue);
    fs::write(&site.path, &fabricated).unwrap();
    let mut restored = Queue::open_tracked(&site.path).unwrap();
    assert!(contracts.start(&mut restored, &site.areas, &[1]).is_err());
    assert_eq!(fs::read_dir(&site.areas).unwrap().count(), 1);
    assert_eq!(site.bytes(), fabricated.as_bytes());
}

#[test]
fn retry_and_cancel_does_not_restore_the_cancelled_binding_of_the_previous_attempt() {
    let (site, mut queue, mut contracts, mut original) = one();
    let interrupted = site.bytes();
    let snapshot = super::TrackedSnapshot::parse(&interrupted).unwrap();
    queue.cancel_reviewed(&snapshot, &[1]).unwrap();
    let cancelled_pending = site.bytes();
    // Guardar a cópia enquanto a área ainda existe. Após a libertação
    // confirmada, o documento corrente pode reutilizar o número da área.
    let pending_path = site.path.with_extension("pending");
    let retried_path = site.path.with_extension("retried");
    fs::write(&pending_path, &cancelled_pending).unwrap();
    drop(queue);
    fs::write(&site.path, &interrupted).unwrap();
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let pending = original.recovery(&queue).unwrap();
    queue.recover_custodied(vec![(pending, EMPTY)]).unwrap();
    queue.cancel(1).unwrap();
    let cancelled_after_retry = site.bytes();
    assert_ne!(cancelled_after_retry, cancelled_pending);
    drop(queue);
    fs::rename(&site.path, &retried_path).unwrap();
    fs::rename(&pending_path, &site.path).unwrap();
    let mut stale = Queue::open_tracked(&site.path).unwrap();
    assert!(original.terminal(&stale).is_err());
    let entry = spec("key", b"alpha");
    assert!(contracts.submit(&mut stale, &[entry]).is_err());
    assert_eq!(site.bytes(), cancelled_pending);
    drop(stale);
    fs::rename(&site.path, &pending_path).unwrap();
    fs::rename(&retried_path, &site.path).unwrap();
    let mut current = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(contracts.submit(&mut current, &[entry]).unwrap(), [1]);
    assert!(contracts.start(&mut current, &site.areas, &[1]).is_err());
    assert_eq!(site.bytes(), cancelled_after_retry);
}

#[test]
fn finishing_a_recorded_result_rejects_the_pre_cleanup_copy_of_that_result() {
    let (site, mut queue, mut contracts) = Site::new();
    let entry = spec("key", b"alpha");
    contracts.submit(&mut queue, &[entry]).unwrap();
    let mut attempt = contracts
        .start(&mut queue, &site.areas, &[1])
        .unwrap()
        .pop()
        .unwrap();
    let result = run(&attempt, &queue, "attempt-echo");
    let observation = observe(&queue, &mut attempt, &result);
    record_fixture_batch(&mut queue, vec![observation]).unwrap();
    let pending = site.bytes();
    let mut original = attempt.into_custody();
    let terminal = original.terminal(&queue).unwrap();
    queue.finish_custodied(vec![(terminal, EMPTY)]).unwrap();
    let finished = site.bytes();
    drop(queue);
    fs::write(&site.path, &pending).unwrap();
    let mut stale = Queue::open_tracked(&site.path).unwrap();
    assert!(original.terminal(&stale).is_err());
    assert!(contracts.submit(&mut stale, &[entry]).is_err());
    assert_eq!(site.bytes(), pending);
    drop(stale);
    fs::write(&site.path, &finished).unwrap();
    let mut current = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(contracts.submit(&mut current, &[entry]).unwrap(), [1]);
    assert!(original.terminal(&current).is_err());
    assert!(site.echoes().is_empty());
}
