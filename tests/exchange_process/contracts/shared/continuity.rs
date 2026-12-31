//! A testemunha de um processo não pode dar continuidade a outra fila.
#[path = "continuity/capture.rs"]
mod capture;
use super::{
    contract, create, data, measure, open, prepare, receive_end, shared_witness, AttemptId, Store,
    EMPTY,
};
use biolab_core::queue::scratch::echo::EchoWatch;
use biolab_core::queue::scratch::{RecoveryAction, RecoveryItem, RecoveryPlan, RecoveryStage};
use biolab_core::queue::State;
use std::fs;

fn id(job_id: u64) -> AttemptId {
    AttemptId { job_id, attempt: 1 }
}

fn actions() -> [RecoveryItem; 3] {
    [
        RecoveryItem::CancelWaiting(AttemptId {
            job_id: 3,
            attempt: 0,
        }),
        RecoveryItem::RetryWatched(id(1)),
        RecoveryItem::Abandon(id(2)),
    ]
}

fn plan(store: &Store) -> RecoveryPlan {
    RecoveryPlan::prepare(
        &store.queue,
        data(store),
        RecoveryAction::Resolve(&actions()),
    )
    .unwrap()
}

fn lost_owner(run: impl FnOnce(&Store, &mut EchoWatch<'_>)) {
    lost_after(|_| {}, run);
}

fn lost_after(
    advance: impl FnOnce(&mut super::EchoQueue),
    run: impl FnOnce(&Store, &mut EchoWatch<'_>),
) {
    let store = prepare(false);
    let mut queue = create(&store);
    let mut observer = shared_witness(&data(&store).join("delivery"));
    let child = observer.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = queue.watch_next(1, child).unwrap();
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut signal = super::super::send_request(&mut queue, &mut attempts[0], &mut input, signal);
    watch.ready(&mut signal).unwrap();
    measure(&store, 2, 1);
    advance(&mut queue);
    drop(queue);
    let (status, channels) = receive_end(&mut watch, signal, input, b"C\0\0\0\x01");
    assert!(status.success());
    watch.finish(channels).unwrap();
    measure(&store, 0, 0);
    run(&store, &mut watch);
    measure(&store, 0, 0);
}

#[test]
fn a_real_submission_after_readiness_survives_the_interruption_and_resume() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_after(
        |queue| {
            assert_eq!(queue.submit(&["tail", "joint-32"]).unwrap(), [33, 32]);
        },
        |store, watch| {
            let (mut queue, receipt) = plan(store)
                .resume(&contract(), &mut [(watch, EMPTY)])
                .unwrap();
            assert_eq!(receipt.confirmed.requeued, 1);
            let last = queue.jobs().last().unwrap();
            assert_eq!(
                (last.id, last.key.as_str(), last.state),
                (33, "tail", State::Queued)
            );
            assert_eq!(queue.submit(&["tail"]).unwrap(), [33]);
            assert_eq!(queue.jobs().len(), 33);
        },
    );
}

#[test]
fn a_competing_delivery_lease_blocks_reopening_before_the_first_write() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_owner(|store, watch| {
        let path = data(store).join("delivery");
        #[cfg(target_os = "linux")]
        let lease = {
            let folder = fs::File::open(&path).unwrap();
            folder.try_lock().unwrap();
            assert_eq!(fs::read_dir(&path).unwrap().count(), 0);
            folder
        };
        #[cfg(windows)]
        let lease = {
            use std::os::windows::fs::OpenOptionsExt;
            fs::OpenOptions::new()
                .create_new(true)
                .write(true)
                .share_mode(0)
                .open(path.join("scratch.active"))
                .unwrap()
        };
        rejected_without_writing(store, watch);
        drop(lease);
        #[cfg(windows)]
        fs::remove_file(path.join("scratch.active")).unwrap();
        let (_, receipt) = plan(store)
            .resume(&contract(), &mut [(watch, EMPTY)])
            .unwrap();
        assert_eq!(receipt.newly_interrupted, 2);
    });
}

fn replace_sibling(store: &Store, original: &str, replacement: &str) {
    assert_eq!(original.len(), replacement.len());
    for path in [
        store.queue.clone(),
        store.queue.with_extension("checkpoint.lock"),
    ] {
        let bytes = fs::read_to_string(&path).unwrap();
        let other = bytes.replace(original, replacement);
        assert_ne!(other, bytes);
        fs::write(&path, other).unwrap();
    }
}

fn rejected_without_writing(store: &Store, watch: &mut EchoWatch<'_>) {
    let before = store.pair();
    let result = plan(store).resume(&contract(), &mut [(watch, EMPTY)]);
    assert!(result.is_err(), "retoma aceite sobre outra publicação");
    assert!(before == store.pair(), "a recusa já gravou interrupções");
    assert_eq!(result.err().unwrap().stage, RecoveryStage::Preparation);
}

#[test]
fn a_residual_delivery_blocks_even_the_first_interruption_of_the_watched_batch() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_owner(|store, watch| {
        let entry = data(store).join("delivery").join("occupied");
        fs::write(&entry, b"preserve").unwrap();
        rejected_without_writing(store, watch);
        assert_eq!(fs::read(&entry).unwrap(), b"preserve");
        fs::remove_file(entry).unwrap();
        let (queue, receipt) = plan(store)
            .resume(&contract(), &mut [(watch, EMPTY)])
            .unwrap();
        assert_eq!(receipt.newly_interrupted, 2);
        assert_eq!(receipt.confirmed.requeued, 1);
        assert_eq!(queue.jobs()[0].state, State::Queued);
    });
}

#[test]
fn a_consistent_pair_with_a_replaced_waiting_key_cannot_use_an_old_native_exit() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_owner(|store, watch| {
        replace_sibling(store, "joint-32", "other-32");
        rejected_without_writing(store, watch);
    });
}

#[test]
fn reopening_before_retry_still_requires_the_siblings_observed_at_readiness() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_owner(|store, watch| {
        drop(open(store));
        replace_sibling(store, "joint-32", "other-32");
        let mut queue = open(store);
        let review = queue.review(id(1)).unwrap();
        let before = store.pair();
        assert!(queue.retry_watched(&mut [(&review, watch, EMPTY)]).is_err());
        assert_eq!(queue.jobs()[0].state, State::Interrupted);
        assert!(before == store.pair());
    });
}
