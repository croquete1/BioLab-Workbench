use super::{
    contract, finish_recovered_task, receive_end, witnessed_loss, AttemptId, EchoWatch,
    ProcessCleanup, State, Store, WatchChannel, EMPTY,
};
use biolab_core::queue::scratch::{RecoveryAction, RecoveryPlan, RecoveryStage};
use std::process::ChildStdin;

pub(super) const CASE: &str =
    "contracts::disposable::supervised_recovery::resume_once_after_loss_of_the_storage_process";

#[test]
fn resume_once_after_loss_of_the_storage_process() {
    let _capacity = crate::contracts::disposable::capacity();
    witnessed_loss(CASE, true);
}

fn plan(store: &Store, id: AttemptId) -> RecoveryPlan {
    RecoveryPlan::prepare(
        &store.queue,
        &store.root,
        RecoveryAction::RetryWatched(&[id]),
    )
    .unwrap()
}

pub(super) fn recover(
    store: &Store,
    id: AttemptId,
    mut watch: EchoWatch<'_>,
    signal: WatchChannel,
    channel: ChildStdin,
) {
    let contract = contract();
    let before = store.pair();
    let check = plan(store, id);
    assert_eq!(check.before().running, 1);
    assert_eq!(check.changes()[0].to, State::Queued);
    assert_eq!(
        check.record().unwrap_err().stage,
        RecoveryStage::Preparation
    );
    assert!(plan(store, id).resume(&contract, &mut []).is_err());
    assert!(plan(store, id)
        .resume(&contract, &mut [(&mut watch, EMPTY)])
        .is_err());
    assert_eq!(store.pair(), before);

    let (exit, channels) = receive_end(&mut watch, signal, channel, b"C\0\0\0\x01");
    assert!(exit.success());
    watch.finish(channels).unwrap();
    for incomplete in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert!(plan(store, id)
            .resume(&contract, &mut [(&mut watch, incomplete)])
            .is_err());
        assert_eq!(store.pair(), before);
    }
    let other = Store::new();
    let mut unrelated = other.create();
    unrelated.submit(&["started", "queued"]).unwrap();
    unrelated.start(&[1]).unwrap();
    drop(unrelated);
    let unchanged = other.pair();
    assert!(plan(&other, id)
        .resume(&contract, &mut [(&mut watch, EMPTY)])
        .is_err());
    assert_eq!(unchanged, other.pair());

    let stale = plan(store, id);
    let (mut queue, receipt) = plan(store, id)
        .resume(&contract, &mut [(&mut watch, EMPTY)])
        .unwrap();
    assert_eq!((receipt.newly_interrupted, receipt.changed), (1, 1));
    assert_eq!((receipt.after.queued, receipt.after.total_attempts), (2, 1));
    assert_eq!(queue.reserved_bytes(), 0);
    assert_eq!(queue.submit(&["started", "queued"]).unwrap(), [1, 2]);
    assert!(watch.exit_status().is_err());
    assert!(queue.start(&[2]).is_err());
    finish_recovered_task(store, queue);
    let completed = store.pair();
    assert!(stale.resume(&contract, &mut [(&mut watch, EMPTY)]).is_err());
    let mut persisted = store.open();
    assert_eq!(persisted.jobs()[0].state, State::Succeeded);
    assert_eq!(persisted.jobs()[0].attempts, 2);
    assert_eq!(persisted.jobs()[1].state, State::Queued);
    assert_eq!(persisted.jobs()[1].attempts, 0);
    assert!(persisted.start(&[1]).is_err());
    assert_eq!(completed, store.pair());
}
