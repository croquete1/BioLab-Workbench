use super::{pair, run_child, seed, single, stop_during, ACTION, CHILD, ITEMS};
use crate::queue::scratch::{
    check_recovery_decision_from_file, inspect_local, Publication, RecoveryAction, RecoveryMatch,
    RecoveryPlan,
};
use crate::workspace::TaskWorkspace;
use std::fs;
use std::path::Path;

const TEST: &str = "queue::storage::checkpoint::tests::decision::batch::capture::loss_after_saving_or_at_each_publication_keeps_one_usable_copy";

fn lose_owner(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", TEST]));
    let saved = RecoveryPlan::prepare(Path::new("queue"), Path::new("root"), ACTION)
        .unwrap()
        .preserve_before(Path::new("before.tsv"))
        .unwrap()
        .save()
        .unwrap();
    if point == "saved" {
        std::process::exit(70);
    }
    stop_during(saved, point)
}

#[test]
fn loss_after_saving_or_at_each_publication_keeps_one_usable_copy() {
    if let Ok(point) = std::env::var(CHILD) {
        lose_owner(&point);
    }
    for (point, exit, expected) in [
        ("saved", 70, RecoveryMatch::Unchanged),
        ("interrupt-before", 72, RecoveryMatch::InterruptedOnly),
        ("interrupt-after", 73, RecoveryMatch::InterruptedOnly),
        ("abandon-before", 72, RecoveryMatch::InterruptedOnly),
        ("abandon-after", 73, RecoveryMatch::AfterAbandon),
        ("waiting-before", 72, RecoveryMatch::AfterAbandon),
        ("waiting-after", 73, RecoveryMatch::Applied),
    ] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-copy").unwrap();
        let initial = seed(owner.path());
        let path = owner.path().join("queue");
        let root = owner.path().join("root");
        let saved = owner.path().join("before.tsv");
        assert_eq!(run_child(TEST, point, owner.path()), Some(exit));
        assert_eq!(fs::read(&saved).unwrap(), initial);
        assert!(fs::read_dir(owner.path()).unwrap().all(|entry| {
            !entry
                .unwrap()
                .file_name()
                .to_string_lossy()
                .starts_with(".biolab-history-")
        }));
        let compare = || check_recovery_decision_from_file(&path, &root, &saved, ACTION).unwrap();
        let current = inspect_local(&path, &root).unwrap().summary;
        if point == "saved" {
            assert_eq!(pair(&path), initial);
            assert_eq!(current.publication, Publication::Settled);
            assert_eq!(compare().unwrap().outcome, expected);
            let fresh = RecoveryPlan::prepare(&path, &root, ACTION).unwrap();
            assert!(fresh.preserve_before(&saved).is_err());
            assert!(
                RecoveryPlan::prepare_remaining_from_file(&path, &root, &saved, ITEMS).is_err()
            );
            assert_eq!(pair(&path), initial);
            continue;
        }
        assert!(compare().is_none());
        let reconcile = if current.running == 0 {
            RecoveryAction::Settle
        } else {
            assert_eq!((point, current.running), ("interrupt-before", 2));
            RecoveryAction::Interrupt
        };
        RecoveryPlan::prepare(&path, &root, reconcile)
            .unwrap()
            .record()
            .unwrap();
        single(&path);
        let checked = compare().unwrap();
        assert_eq!(checked.outcome, expected);
        if expected != RecoveryMatch::Applied {
            let another = owner.path().join("wrong.tsv");
            let from_bytes =
                RecoveryPlan::prepare_remaining(&path, &root, &initial, ITEMS).unwrap();
            assert!(from_bytes.preserve_before(&another).is_err());
            assert!(!another.exists());
            let next =
                RecoveryPlan::prepare_remaining_from_file(&path, &root, &saved, ITEMS).unwrap();
            let pending = checked.remaining().unwrap();
            assert_eq!(next.changes().len(), pending.len());
            assert!(next
                .changes()
                .iter()
                .zip(pending)
                .all(|(item, action)| item.id == action.id()));
            next.record().unwrap();
        }
        let state = compare().unwrap();
        assert_eq!(state.outcome, RecoveryMatch::Applied);
        assert_eq!(
            (
                state.current.interrupted,
                state.current.cancelled,
                state.current.queued
            ),
            (1, 2, 1)
        );
        assert_eq!(state.current.total_attempts, 2);
        let settled = pair(&path);
        assert!(RecoveryPlan::prepare_remaining_from_file(&path, &root, &saved, ITEMS).is_err());
        assert_eq!(pair(&path), settled);
        assert_eq!(fs::read(&saved).unwrap(), initial);
    }
}
