use super::{shared_site, Site};
use biolab_core::queue::scratch::{
    inspect_local, Publication, RecoveryAction, RecoveryPlan, RecoveryStage,
};
use biolab_core::queue::State;
use biolab_core::recovery::AttemptId;

fn id(job_id: u64, attempt: u32) -> AttemptId {
    AttemptId { job_id, attempt }
}

#[test]
fn losing_the_owner_then_abandoning_a_batch_preserves_other_work_and_counters() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store
        .submit(&["first", "second", "waiting", "other"])
        .unwrap();
    store.start(&[(1, b"a"), (2, b"b")]).unwrap();
    let before = store.jobs().to_vec();
    drop(store);
    let pair = site.pair();
    let selection = [id(2, 1), id(1, 1)];
    let plan =
        RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Abandon(&selection)).unwrap();
    assert_eq!(site.pair(), pair);
    assert_eq!(plan.before().running, 2);
    assert_eq!(plan.changes().len(), 2);
    assert_eq!(plan.changes()[0].id, id(1, 1));
    assert_eq!(plan.changes()[0].from, State::Running);
    assert_eq!(plan.changes()[0].to, State::Cancelled);
    let receipt = plan.record().unwrap();
    assert_eq!(receipt.newly_interrupted, 2);
    assert_eq!(receipt.changed, 2);
    assert_eq!(receipt.after.total_attempts, 2);
    assert_eq!(receipt.after.cancelled, 2);
    assert_eq!(receipt.after.queued, 2);
    assert_eq!(receipt.after.publication, Publication::Settled);
    assert_eq!(
        receipt.after,
        inspect_local(&site.path, &site.root).unwrap().summary
    );
    let mut queue = site.open();
    assert_eq!(queue.jobs()[2..], before[2..]);
    assert_eq!(queue.submit(&["second", "waiting"]).unwrap(), [2, 3]);
    assert!(queue.start(&[(1, b"again")]).is_err());
    queue.start(&[(3, b"next")]).unwrap();
}

#[test]
fn refused_or_obsolete_selections_never_interrupt_an_unselected_task() {
    let _capacity = crate::scratch::capacity();
    let site = Site::running();
    let pair = site.pair();
    for selection in [
        vec![],
        vec![id(1, 1), id(1, 1)],
        vec![id(1, 2)],
        vec![id(2, 0)],
        vec![id(1, 1), id(2, 0)],
    ] {
        assert!(
            RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Abandon(&selection))
                .is_err()
        );
        assert_eq!(site.pair(), pair);
    }
    assert!(RecoveryPlan::prepare(
        &site.path,
        &site.root,
        RecoveryAction::CancelWaiting(&[id(2, 0)])
    )
    .is_err());
    assert_eq!(site.pair(), pair);
    let plan = RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Interrupt).unwrap();
    let competing =
        RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Abandon(&[id(1, 1)]))
            .unwrap();
    let saved = plan.record().unwrap();
    assert_eq!(saved.after.interrupted, 1);
    let after = site.pair();
    let refused = competing.record().unwrap_err();
    assert_eq!(refused.stage, RecoveryStage::Reopening);
    assert_eq!(site.pair(), after);
}

#[test]
fn a_shared_queue_can_be_cancelled_but_a_record_never_supplies_a_witness() {
    let _capacity = crate::scratch::capacity();
    let (site, contract, store) = shared_site();
    drop(store);
    let plan = RecoveryPlan::prepare(
        &site.path,
        &site.root,
        RecoveryAction::CancelWaiting(&[id(1, 0)]),
    )
    .unwrap();
    assert!(plan.before().echo && plan.before().shared);
    let saved = plan.record().unwrap();
    assert_eq!(saved.after.cancelled, 1);
    assert_eq!(saved.newly_interrupted, 0);
    let reopened = biolab_core::queue::scratch::echo::EchoQueue::open_shared(
        &site.path, &site.root, &contract,
    )
    .unwrap();
    assert_eq!(reopened.jobs()[0].state, State::Cancelled);
    assert_eq!(reopened.jobs()[1].state, State::Queued);
}
