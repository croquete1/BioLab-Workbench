use super::{json, publication, rejected, Site, COMPARE, PREVIEW, RECORD};
use biolab_core::queue::scratch::{RecoveryItem, RecoveryPlan, ScratchQueue, MAX_SLOTS};
use biolab_core::recovery::AttemptId;

const SELECTION: &[&str] = &["resolve", "cancel-waiting/2/0", "abandon/1/1"];

#[test]
fn the_operator_can_identify_remaining_work_without_disclosing_keys_or_replaying_a_phase() {
    let site = Site::new(3);
    let initial = publication(&site.path);
    let check = || json(site.call(COMPARE, SELECTION, initial.as_bytes()));
    let preview = json(site.call(PREVIEW, SELECTION, b""));
    assert!(preview.contains(r#""batch":true,"interrupt":1,"abandon":1,"cancel_waiting":1"#));
    assert!(!preview.contains("private-"));
    let unchanged = check();
    assert!(unchanged.contains(r#""decision_match":"unchanged""#));
    assert!(unchanged.contains(r#""remaining":[{"action":"abandon","job_id":1,"attempt":1},{"action":"cancel-waiting","job_id":2,"attempt":0}]"#));
    rejected(
        site.call(
            RECORD,
            SELECTION,
            b"INTERROMPER 1\nDESISTIR 1\nCANCELAR EM ESPERA 1\n",
        ),
        2,
    );
    assert_eq!(initial, publication(&site.path));
    let interrupted = ScratchQueue::open(&site.path, &site.root).unwrap();
    drop(interrupted);
    assert!(check().contains(r#""decision_match":"interrupted_only""#));
    let first = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    RecoveryPlan::prepare_remaining(
        &site.path,
        &site.root,
        initial.as_bytes(),
        &[RecoveryItem::Abandon(first)],
    )
    .unwrap()
    .record()
    .unwrap();
    let partial = publication(&site.path);
    let report = check();
    assert!(report.contains(r#""decision_match":"after_abandon""#));
    assert!(report.contains(r#""remaining":[{"action":"cancel-waiting","job_id":2,"attempt":0}]"#));
    assert!(report.contains(r#""processes_confirmed_empty":false"#));
    assert!(!report.contains("private-"));
    rejected(site.call(PREVIEW, SELECTION, b""), 2);
    assert_eq!(partial, publication(&site.path));
    let second = AttemptId {
        job_id: 2,
        attempt: 0,
    };
    RecoveryPlan::prepare_remaining(
        &site.path,
        &site.root,
        initial.as_bytes(),
        &[
            RecoveryItem::Abandon(first),
            RecoveryItem::CancelWaiting(second),
        ],
    )
    .unwrap()
    .record()
    .unwrap();
    let done = check();
    assert!(done.contains(r#""decision_match":"applied""#));
    assert!(done.contains(r#""remaining":[]"#));
    assert!(!done.contains("private-"));
}

#[test]
fn a_continuation_requires_partial_progress_and_rejects_divergence_without_writing() {
    let site = Site::new(3);
    let initial = publication(&site.path);
    let source = site.path.with_extension("comparison.tsv");
    std::fs::write(&source, &initial).unwrap();
    let args = [
        "resolve-after",
        source.to_str().unwrap(),
        "abandon/1/1",
        "cancel-waiting/2/0",
    ];
    rejected(site.call(PREVIEW, &args, b""), 2);
    let mut store = ScratchQueue::open(&site.path, &site.root).unwrap();
    drop(store);
    let partial = publication(&site.path);
    let report = json(site.call(PREVIEW, &args, b""));
    assert!(report.contains(r#""batch":true,"interrupt":0,"abandon":1,"cancel_waiting":1"#));
    assert!(!report.contains("comparison.tsv") && !report.contains("private-"));
    rejected(site.call(COMPARE, &args, initial.as_bytes()), 2);
    rejected(
        site.call(RECORD, &args, b"DESISTIR 1\nCANCELAR EM ESPERA 1\n"),
        2,
    );
    for substitute in [
        b"".as_slice(),
        &initial.as_bytes()[1..],
        report.as_bytes(),
        partial.as_bytes(),
    ] {
        std::fs::write(&source, substitute).unwrap();
        rejected(site.call(PREVIEW, &args, b""), 2);
        assert_eq!(publication(&site.path), partial);
    }
    std::fs::write(&source, &initial).unwrap();
    store = ScratchQueue::open(&site.path, &site.root).unwrap();
    store.submit(&["unrelated"]).unwrap();
    drop(store);
    let newer = publication(&site.path);
    rejected(site.call(PREVIEW, &args, b""), 2);
    assert_eq!(newer, publication(&site.path));
    assert_eq!(std::fs::read(&source).unwrap(), initial.as_bytes());
}

#[test]
fn out_of_order_or_partial_cancellations_never_match_a_confirmed_prefix() {
    for cancel in [2, 3] {
        let site = Site::new(3);
        let initial = publication(&site.path);
        let mut store = ScratchQueue::open(&site.path, &site.root).unwrap();
        store
            .cancel_waiting(&[AttemptId {
                job_id: cancel,
                attempt: 0,
            }])
            .unwrap();
        drop(store);
        let before = publication(&site.path);
        rejected(site.call(COMPARE, SELECTION, initial.as_bytes()), 3);
        let both = [
            "resolve",
            "hold/1/1",
            "cancel-waiting/2/0",
            "cancel-waiting/3/0",
        ];
        rejected(site.call(COMPARE, &both, initial.as_bytes()), 3);
        assert_eq!(before, publication(&site.path));
    }
}

#[test]
fn a_mixed_batch_cannot_smuggle_a_retry_or_omit_a_running_job() {
    let site = Site::new(MAX_SLOTS + 1);
    let before = publication(&site.path);
    let mut excess = vec!["resolve", "hold/1/1"];
    let later = (2..=MAX_SLOTS + 1)
        .map(|id| format!("cancel-waiting/{id}/0"))
        .collect::<Vec<_>>();
    excess.extend(later.iter().map(String::as_str));
    for args in [
        &["resolve"][..],
        &["resolve", "hold/1/1", "retry/2/0"],
        &["resolve", "hold/1/1", "retry-watched/2/1"],
        &["resolve", "hold/1/1", "abandon/1/1"],
        &["resolve", "hold/1/1", "abandon/1/2"],
        &["resolve", "abandon/1/1", "cancel-waiting/2/00"],
        &["resolve", "cancel-waiting/2/0"],
        &["resolve", "cancel-waiting/1/1"],
        &["resolve", "hold/1/0"],
        &["resolve", "hold/1/1/0"],
        &["resolve", "hold/1/1", "hold/2/0"],
        &["resolve", "abandon/1/2"],
        &["resolve", "abandon/1/1", "cancel-waiting/2/1"],
        &excess,
    ] {
        rejected(site.call(PREVIEW, args, b""), 2);
        rejected(site.call(RECORD, args, b""), 2);
        assert_eq!(publication(&site.path), before);
    }
}
