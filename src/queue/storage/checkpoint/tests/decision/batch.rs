//! Interrupção, desistência e cancelamento em espera são publicações distintas.
mod capture;

use super::{checkpoint, pair, run_child, single, Stop, CHILD, STOP};
use crate::queue::scratch::{
    check_recovery_decision, inspect_local, DecisionCounts, DecisionStep, Publication,
    RecoveryAction, RecoveryItem, RecoveryMatch, RecoveryPlan, RecoveryStage, ScratchQueue,
};
use crate::recovery::AttemptId;
use crate::workspace::TaskWorkspace;
use std::fs;
use std::path::Path;

const TEST: &str = "queue::storage::checkpoint::tests::decision::batch::crash_before_or_after_each_phase_only_exposes_a_valid_prefix";
const WAITING: AttemptId = AttemptId {
    job_id: 3,
    attempt: 0,
};
const ABANDON: AttemptId = AttemptId {
    job_id: 2,
    attempt: 1,
};
const HOLD: AttemptId = AttemptId {
    job_id: 1,
    attempt: 1,
};
const ITEMS: &[RecoveryItem] = &[
    RecoveryItem::CancelWaiting(WAITING),
    RecoveryItem::Abandon(ABANDON),
    RecoveryItem::Hold(HOLD),
];
const ACTION: RecoveryAction<'static> = RecoveryAction::Resolve(ITEMS);

fn seed(base: &Path) -> Vec<u8> {
    let path = base.join("queue");
    let root = base.join("root");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&path, &root).unwrap();
    store
        .submit(&["first", "second", "waiting", "other"])
        .unwrap();
    store.start(&[(1, b"a"), (2, b"b")]).unwrap();
    drop(store);
    pair(&path)
}

fn crash(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", TEST]));
    let plan = RecoveryPlan::prepare(Path::new("queue"), Path::new("root"), ACTION).unwrap();
    stop_during(plan, point)
}

fn stop_during(plan: RecoveryPlan, point: &str) -> ! {
    STOP.set(match point {
        "interrupt-before" => Stop::Before,
        "interrupt-after" => Stop::After,
        "abandon-before" => Stop::SecondBefore,
        "abandon-after" => Stop::SecondAfter,
        "waiting-before" => Stop::ThirdBefore,
        "waiting-after" => Stop::ThirdAfter,
        _ => panic!("ponto inesperado"),
    });
    let _ = plan.record();
    panic!("faltou a queda durante o lote")
}

#[test]
fn crash_before_or_after_each_phase_only_exposes_a_valid_prefix() {
    if let Ok(point) = std::env::var(CHILD) {
        crash(&point);
    }
    for (point, exit, expected) in [
        ("interrupt-before", 72, RecoveryMatch::InterruptedOnly),
        ("interrupt-after", 73, RecoveryMatch::InterruptedOnly),
        ("abandon-before", 72, RecoveryMatch::InterruptedOnly),
        ("abandon-after", 73, RecoveryMatch::AfterAbandon),
        ("waiting-before", 72, RecoveryMatch::AfterAbandon),
        ("waiting-after", 73, RecoveryMatch::Applied),
    ] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-batch").unwrap();
        let initial = seed(owner.path());
        let path = owner.path().join("queue");
        let root = owner.path().join("root");
        assert_eq!(run_child(TEST, point, owner.path()), Some(exit));
        let current = inspect_local(&path, &root).unwrap().summary;
        assert_eq!(
            current.publication,
            if exit == 72 {
                Publication::Before
            } else {
                Publication::After
            }
        );
        assert!(check_recovery_decision(&path, &root, &initial, ACTION)
            .unwrap()
            .is_none());
        let reconcile = if current.running == 0 {
            RecoveryAction::Settle
        } else {
            // O operador confirma explicitamente a interrupção ainda em falta.
            assert_eq!(point, "interrupt-before");
            assert_eq!(current.running, 2);
            RecoveryAction::Interrupt
        };
        RecoveryPlan::prepare(&path, &root, reconcile)
            .unwrap()
            .record()
            .unwrap();
        single(&path);
        let visible = pair(&path);
        let checked = check_recovery_decision(&path, &root, &initial, ACTION)
            .unwrap()
            .unwrap();
        assert_eq!(checked.outcome, expected);
        assert_eq!(checked.current.total_attempts, 2);
        // Não reabrir com a mesma seleção que exigia tarefas em curso.
        assert!(RecoveryPlan::prepare(&path, &root, ACTION).is_err());
        assert_eq!(pair(&path), visible);
        if expected != RecoveryMatch::Applied {
            let remaining = checked.remaining().unwrap();
            assert_eq!(
                remaining.len(),
                if expected == RecoveryMatch::AfterAbandon {
                    1
                } else {
                    2
                }
            );
            let continuation =
                RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS).unwrap();
            assert_eq!(continuation.changes().len(), remaining.len());
            continuation.record().unwrap();
        }
        let state = check_recovery_decision(&path, &root, &initial, ACTION)
            .unwrap()
            .unwrap();
        assert_eq!(state.outcome, RecoveryMatch::Applied);
        assert!(RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS).is_err());
        assert_eq!(
            (
                state.current.queued,
                state.current.cancelled,
                state.current.interrupted
            ),
            (1, 2, 1)
        );
        assert_eq!(state.current.total_attempts, 2);
    }
}

#[test]
fn failed_third_write_reports_confirmed_phases_and_preserves_the_remaining_version() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-batch").unwrap();
    let initial = seed(owner.path());
    let path = owner.path().join("queue");
    let root = owner.path().join("root");
    let plan = RecoveryPlan::prepare(&path, &root, ACTION).unwrap();
    STOP.set(Stop::ThirdRefusal);
    let result = plan.record();
    STOP.set(Stop::Never);
    let error = result.unwrap_err();
    assert_eq!(error.stage, RecoveryStage::Decision);
    assert_eq!(error.writing, Some(DecisionStep::CancelWaiting));
    assert_eq!(error.newly_interrupted, 2);
    assert_eq!(
        error.confirmed,
        DecisionCounts {
            abandoned: 1,
            ..DecisionCounts::default()
        }
    );
    let pending = inspect_local(&path, &root).unwrap().summary;
    assert_eq!(pending.publication, Publication::Before);
    assert_eq!(
        (pending.interrupted, pending.cancelled, pending.queued),
        (1, 1, 2)
    );
    assert_eq!(pending.total_attempts, 2);
    let intent = fs::read(checkpoint(&path)).unwrap();
    assert!(check_recovery_decision(&path, &root, &initial, ACTION)
        .unwrap()
        .is_none());
    assert_eq!(fs::read(checkpoint(&path)).unwrap(), intent);
    RecoveryPlan::prepare(&path, &root, RecoveryAction::Settle)
        .unwrap()
        .record()
        .unwrap();
    let check = check_recovery_decision(&path, &root, &initial, ACTION)
        .unwrap()
        .unwrap();
    assert_eq!(check.outcome, RecoveryMatch::AfterAbandon);
    let after = RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS)
        .unwrap()
        .record()
        .unwrap();
    assert_eq!(after.newly_interrupted, 0);
    assert_eq!(after.confirmed.cancelled_waiting, 1);
    assert_eq!(after.after.cancelled, 2);
    let final_state = check_recovery_decision(&path, &root, &initial, ACTION)
        .unwrap()
        .unwrap();
    assert_eq!(final_state.outcome, RecoveryMatch::Applied);
}

#[test]
fn a_recycled_baseline_is_not_proof_of_replacement_and_a_stale_continuation_never_applies() {
    use crate::queue::storage::checked_path;
    use crate::queue::storage::checkpoint::{encode, Image};
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-continuation").unwrap();
    let initial = seed(owner.path());
    let path = owner.path().join("queue");
    let root = owner.path().join("root");
    let first = fs::read(&path).unwrap();
    assert!(RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS).is_err());
    RecoveryPlan::prepare(&path, &root, RecoveryAction::Interrupt)
        .unwrap()
        .record()
        .unwrap();
    let partial = pair(&path);
    // A fotografia anterior com a identidade atual não comprova a
    // substituição necessária para alterar as tarefas.
    let marker = encode(
        Image {
            file: checked_path(&path).unwrap(),
            data: &first,
        },
        None,
    )
    .unwrap();
    let mut ambiguous = first;
    ambiguous.extend_from_slice(b"===\n");
    ambiguous.extend_from_slice(marker.as_bytes());
    assert!(crate::queue::scratch::check_publication(&ambiguous)
        .unwrap()
        .is_some());
    assert!(check_recovery_decision(&path, &root, &ambiguous, ACTION)
        .unwrap()
        .is_none());
    assert!(RecoveryPlan::prepare_remaining(&path, &root, &ambiguous, ITEMS).is_err());
    assert_eq!(pair(&path), partial);
    let stale = RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS).unwrap();
    assert_eq!(stale.planned().abandoned, 1);
    let mut queue = ScratchQueue::open(&path, &root).unwrap();
    queue.submit(&["fifth"]).unwrap();
    drop(queue);
    let other = pair(&path);
    assert!(stale.record().is_err());
    assert!(RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS).is_err());
    assert_eq!(pair(&path), other);
}
