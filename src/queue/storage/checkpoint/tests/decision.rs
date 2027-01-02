mod batch;

use super::{path as checkpoint, run_child, single, Stop, CHILD, STOP};
use crate::queue::scratch::{
    check_recovery_decision, inspect_local, Publication, RecoveryAction, RecoveryMatch,
    RecoveryPlan, RecoveryStage, ScratchQueue,
};
use crate::queue::{QueueError, State};
use crate::recovery::AttemptId;
use crate::workspace::TaskWorkspace;
use std::fs;
use std::path::Path;

const TEST: &str = "queue::storage::checkpoint::tests::decision::a_crash_at_either_write_never_replays_the_decision";
const CANCEL: RecoveryAction<'static> = RecoveryAction::Abandon(&[AttemptId {
    job_id: 1,
    attempt: 1,
}]);

fn running(owner: &TaskWorkspace) -> Vec<u8> {
    let queue = owner.path().join("queue");
    let root = owner.path().join("root");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["started", "other"]).unwrap();
    store.start(&[(1, b"private")]).unwrap();
    drop(store);
    pair(&queue)
}

fn pair(queue: &Path) -> Vec<u8> {
    let mut saved = fs::read(queue).unwrap();
    saved.extend_from_slice(b"===\n");
    saved.extend(fs::read(checkpoint(queue)).unwrap());
    saved
}

fn terminate(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", TEST]));
    let plan = RecoveryPlan::prepare(Path::new("queue"), Path::new("root"), CANCEL).unwrap();
    STOP.set(match point {
        "interrupt-before" => Stop::Before,
        "interrupt-after" => Stop::After,
        "cancel-before" => Stop::SecondBefore,
        "cancel-after" => Stop::SecondAfter,
        _ => panic!("ponto inesperado"),
    });
    if let Err(failure) = plan.record() {
        panic!(
            "falha antes da paragem em {point}: {:?} {:?}",
            failure.stage, failure.cause
        );
    }
    panic!("faltou terminar o processo")
}

#[test]
fn a_crash_at_either_write_never_replays_the_decision() {
    if let Ok(point) = std::env::var(CHILD) {
        terminate(&point);
    }
    for (point, exit, expected_state) in [
        ("interrupt-before", 72, State::Running),
        ("interrupt-after", 73, State::Interrupted),
        ("cancel-before", 72, State::Interrupted),
        ("cancel-after", 73, State::Cancelled),
    ] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-decision").unwrap();
        let initial = running(&owner);
        let queue = owner.path().join("queue");
        let root = owner.path().join("root");
        assert_eq!(run_child(TEST, point, owner.path()), Some(exit));
        let pending = pair(&queue);
        let visible = fs::read(&queue).unwrap();
        let position = if exit == 72 {
            Publication::Before
        } else {
            Publication::After
        };
        let report = inspect_local(&queue, &root).unwrap().summary;
        assert_eq!(report.publication, position);
        assert_eq!(
            report.running,
            usize::from(expected_state == State::Running)
        );
        assert_eq!(
            report.interrupted,
            usize::from(expected_state == State::Interrupted)
        );
        assert_eq!(
            report.cancelled,
            usize::from(expected_state == State::Cancelled)
        );
        assert_eq!((report.queued, report.total_attempts), (1, 1));
        assert!(check_recovery_decision(&queue, &root, &initial, CANCEL)
            .unwrap()
            .is_none());
        let finish = RecoveryPlan::prepare(&queue, &root, RecoveryAction::Settle);
        assert_eq!(pair(&queue), pending);
        if expected_state == State::Running {
            assert!(finish.is_err());
            let receipt = RecoveryPlan::prepare(&queue, &root, RecoveryAction::Interrupt)
                .unwrap()
                .record()
                .unwrap();
            assert_eq!(receipt.newly_interrupted, 1);
        } else {
            let receipt = finish.unwrap().record().unwrap();
            assert_eq!(receipt.changed, 0);
            assert_eq!(fs::read(&queue).unwrap(), visible);
            let proved = check_recovery_decision(&queue, &root, &pending, RecoveryAction::Settle)
                .unwrap()
                .unwrap();
            assert_eq!(proved.outcome, RecoveryMatch::Applied);
        }
        single(&queue);
        let checked = check_recovery_decision(&queue, &root, &initial, CANCEL)
            .unwrap()
            .unwrap();
        if expected_state == State::Cancelled {
            assert_eq!(checked.outcome, RecoveryMatch::Applied);
        } else {
            assert_eq!(checked.outcome, RecoveryMatch::InterruptedOnly);
            let fresh = RecoveryPlan::prepare(&queue, &root, CANCEL).unwrap();
            assert_eq!(fresh.before().interrupted, 1);
            assert_eq!(fresh.record().unwrap().after.cancelled, 1);
        }
        let terminal = pair(&queue);
        assert!(RecoveryPlan::prepare(&queue, &root, CANCEL).is_err());
        assert!(RecoveryPlan::prepare(&queue, &root, RecoveryAction::Settle).is_err());
        let mut final_store = ScratchQueue::open(&queue, &root).unwrap();
        assert_eq!(final_store.submit(&["started", "other"]).unwrap(), [1, 2]);
        assert_eq!(
            (final_store.jobs()[0].state, final_store.jobs()[0].attempts),
            (State::Cancelled, 1)
        );
        assert_eq!(
            (final_store.jobs()[1].state, final_store.jobs()[1].attempts),
            (State::Queued, 0)
        );
        assert!(final_store.start(&[(1, b"again")]).is_err());
        assert_eq!(pair(&queue), terminal);
    }
}

#[test]
fn a_refused_second_rename_reports_the_committed_interruption() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-refusal").unwrap();
    let initial = running(&owner);
    let queue = owner.path().join("queue");
    let root = owner.path().join("root");
    let plan = RecoveryPlan::prepare(&queue, &root, CANCEL).unwrap();
    STOP.set(Stop::SecondRefusal);
    let outcome = plan.record();
    STOP.set(Stop::Never);
    let failure = outcome.unwrap_err();
    assert_eq!(failure.stage, RecoveryStage::Decision);
    assert_eq!(failure.newly_interrupted, 1);
    assert!(matches!(
        failure.cause,
        crate::queue::scratch::ScratchError::Queue(QueueError::Io(_))
    ));
    let pending = pair(&queue);
    let settled = RecoveryPlan::prepare(&queue, &root, RecoveryAction::Settle).unwrap();
    assert_eq!(settled.before().publication, Publication::Before);
    let saved = settled.record().unwrap();
    assert_eq!((saved.after.interrupted, saved.after.cancelled), (1, 0));
    let comparison = check_recovery_decision(&queue, &root, &pending, CANCEL)
        .unwrap()
        .unwrap();
    assert_eq!(comparison.outcome, RecoveryMatch::SettledOnly);
    let comparison = check_recovery_decision(&queue, &root, &initial, CANCEL)
        .unwrap()
        .unwrap();
    assert_eq!(comparison.outcome, RecoveryMatch::InterruptedOnly);
}
