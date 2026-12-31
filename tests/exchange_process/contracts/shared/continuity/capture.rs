//! O par guardado sobrevive ao recibo, mas não devolve uma prova de processo.
use super::super::commands::{core, run};
use super::{
    actions, contract, data, fs, id, lost_owner, plan, RecoveryAction, RecoveryItem, RecoveryPlan,
    RecoveryStage, State, Store, EMPTY,
};
use biolab_core::queue::ProcessCleanup;
use std::path::Path;

const ITEMS: [&str; 4] = [
    "resolve",
    "cancel-waiting/3/0",
    "retry-watched/1/1",
    "abandon/2/1",
];

fn compare(store: &Store, copy: &Path, expected: &str, pending: bool) {
    let before = store.pair();
    let raw = fs::read(copy).unwrap();
    let mut previous = None;
    for from_file in [true, false] {
        let mut command = core();
        command
            .args(["review-scratch-decision", "1"])
            .arg(&store.queue)
            .arg(data(store));
        if from_file {
            command.arg("--input").arg(copy);
        }
        let result = run(command.args(ITEMS), if from_file { &[] } else { &raw });
        assert!(result.status.success(), "estado {}", result.status);
        let report = String::from_utf8(result.stdout).unwrap();
        assert!(report.contains(&format!(r#""decision_match":"{expected}""#)));
        assert!(report.contains(r#""writes_performed":false,"processes_confirmed_empty":false"#));
        assert_eq!(
            report.contains(r#""requires_original_witness":true"#),
            pending
        );
        assert_eq!(
            report.contains(r#"{"action":"retry-watched","job_id":1,"attempt":1}"#),
            pending
        );
        assert!(!report.contains("joint-"));
        if let Some(first) = previous {
            assert_eq!(first, report);
        }
        previous = Some(report);
    }
    assert_eq!(before, store.pair());
    assert_eq!(raw, fs::read(copy).unwrap());
}

#[test]
fn the_original_exit_is_required_both_for_the_copy_and_to_resume_the_remaining_step() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_owner(|store, watch| {
        let copy = store.queue.with_extension("before.tsv");
        let before = store.pair();
        let capture = || plan(store).preserve_for_resume(&copy).unwrap();
        assert!(plan(store).preserve_before(&copy).is_err());
        assert!(capture().save(&mut []).is_err());
        for tree in [
            ProcessCleanup::Unconfirmed,
            ProcessCleanup::ProcessesRemaining,
        ] {
            assert!(capture().save(&mut [(watch, tree)]).is_err());
        }
        assert!(!copy.exists());
        let initial = capture().save(&mut [(watch, EMPTY)]).unwrap();
        assert_eq!(
            initial.record().unwrap_err().stage,
            RecoveryStage::Preparation
        );
        assert_eq!(before, store.pair());
        assert_eq!(before, fs::read(&copy).unwrap());
        compare(store, &copy, "unchanged", true);

        // Reproduzir a perda do recibo após as duas decisões administrativas.
        let mut partial = actions();
        partial[1] = RecoveryItem::Hold(id(1));
        let admin = || {
            RecoveryPlan::prepare(&store.queue, data(store), RecoveryAction::Resolve(&partial))
                .unwrap()
        };
        assert!(admin().preserve_for_resume(&copy).is_err());
        let receipt = admin().record().unwrap();
        assert_eq!(receipt.confirmed.abandoned, 1);
        assert_eq!(receipt.confirmed.cancelled_waiting, 1);
        compare(store, &copy, "after_cancel_waiting", true);
        let remaining = || {
            RecoveryPlan::prepare_remaining_from_file(&store.queue, data(store), &copy, &actions())
        };
        let middle = store.pair();
        assert!(remaining()
            .unwrap()
            .preserve_for_resume(&store.queue.with_extension("new.tsv"))
            .is_err());
        assert!(remaining().unwrap().record().is_err());
        assert!(remaining().unwrap().resume(&contract(), &mut []).is_err());
        assert_eq!(middle, store.pair());
        let (queue, receipt) = remaining()
            .unwrap()
            .resume(&contract(), &mut [(watch, EMPTY)])
            .unwrap();
        assert_eq!(receipt.changed, 1);
        assert_eq!(receipt.newly_interrupted, 0);
        assert_eq!(receipt.confirmed.requeued, 1);
        assert_eq!(
            receipt.confirmed.abandoned + receipt.confirmed.cancelled_waiting,
            0
        );
        assert_eq!(queue.jobs()[0].state, State::Queued);
        assert_eq!(queue.jobs()[0].attempts, 1);
        assert_eq!(queue.jobs()[1].state, State::Cancelled);
        assert_eq!(queue.jobs()[2].state, State::Cancelled);
        drop(queue);
        compare(store, &copy, "applied", false);
        assert!(remaining().is_err());
        assert_eq!(before, fs::read(&copy).unwrap());
    });
}

#[test]
fn neither_text_nor_a_substituted_copy_can_authorize_the_first_write() {
    let _capacity = crate::contracts::disposable::capacity();
    lost_owner(|store, watch| {
        let copy = store.queue.with_extension("before.tsv");
        let before = store.pair();
        let saved = plan(store)
            .preserve_for_resume(&copy)
            .unwrap()
            .save(&mut [(watch, EMPTY)])
            .unwrap();
        for action in ["preview-scratch-recovery", "recover-scratch"] {
            for later in [true, false] {
                let mut command = core();
                command
                    .args([action, "1"])
                    .arg(&store.queue)
                    .arg(data(store));
                if later {
                    command.arg("resolve-after").arg(&copy).args(&ITEMS[1..]);
                } else {
                    command.args(ITEMS);
                }
                let refused = run(&mut command, b"");
                assert_eq!(refused.status.code(), Some(2));
                assert!(refused.stdout.is_empty());
            }
        }
        let other = store.queue.with_extension("other.tsv");
        fs::rename(&copy, &other).unwrap();
        fs::write(&copy, &before).unwrap();
        let failed = saved
            .resume(&contract(), &mut [(watch, EMPTY)])
            .err()
            .unwrap();
        assert_eq!(failed.stage, RecoveryStage::Preparation);
        assert_eq!(before, store.pair());
        for path in [copy, other] {
            assert_eq!(before, fs::read(path).unwrap());
        }
    });
}
