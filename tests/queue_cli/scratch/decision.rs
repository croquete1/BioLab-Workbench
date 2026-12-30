#[path = "decision/batch.rs"]
mod batch;
#[path = "decision/capture.rs"]
mod capture;

use super::{json, publication, rejected, run, TemporaryRoot};
use biolab_core::queue::scratch::{RecoveryAction, RecoveryPlan, ScratchQueue, MAX_SLOTS};
use biolab_core::queue::ProcessCleanup;
use biolab_core::recovery::AttemptId;
use std::fs;
use std::path::PathBuf;
use std::process::Output;

struct Site {
    _owner: TemporaryRoot,
    path: PathBuf,
    root: PathBuf,
}

impl Site {
    fn new(count: usize) -> Self {
        let owner = TemporaryRoot::new();
        let path = owner.0.join("queue");
        let root = owner.0.join("root");
        fs::create_dir(&root).unwrap();
        let mut store = ScratchQueue::create(&path, &root).unwrap();
        let keys = (1..=count)
            .map(|id| format!("private-{id}"))
            .collect::<Vec<_>>();
        store
            .submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())
            .unwrap();
        store.start(&[(1, b"private")]).unwrap();
        Self {
            _owner: owner,
            path,
            root,
        }
    }

    fn call(&self, command: &str, action: &[&str], input: &[u8]) -> Output {
        let mut args = vec![
            command,
            "1",
            self.path.to_str().unwrap(),
            self.root.to_str().unwrap(),
        ];
        args.extend_from_slice(action);
        run(&args, input)
    }
}

const PREVIEW: &str = "preview-scratch-recovery";
const RECORD: &str = "recover-scratch";
const COMPARE: &str = "review-scratch-decision";

#[test]
fn the_cli_reviews_a_lost_receipt_without_accepting_the_report_as_a_decision() {
    let site = Site::new(3);
    let initial = publication(&site.path);
    let selection = ["abandon", "1/1"];
    let preview = json(site.call(PREVIEW, &selection, b""));
    assert!(preview
        .contains(r#""changes":[{"job_id":1,"attempt":1,"from":"running","to":"cancelled"}]"#));
    assert!(preview.contains(r#""writes_performed":false"#));
    assert!(!preview.contains("biolab-workspace-cli"));
    for input in [preview.as_bytes(), b"CANCELAR 1\n", initial.as_bytes()] {
        rejected(site.call(RECORD, &selection, input), 2);
    }
    let compare = || site.call(COMPARE, &selection, initial.as_bytes());
    assert!(json(compare()).contains(r#""decision_match":"unchanged""#));
    assert_eq!(initial, publication(&site.path));
    let ids = [AttemptId {
        job_id: 1,
        attempt: 1,
    }];
    RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Abandon(&ids))
        .unwrap()
        .record()
        .unwrap();
    let saved = publication(&site.path);
    let result = json(compare());
    assert!(result.contains(r#""decision_match":"applied""#));
    assert!(result.contains(r#""processes_confirmed_empty":false"#));
    assert_eq!(publication(&site.path), saved);
    rejected(
        site.call(
            COMPARE,
            &selection,
            initial.replace("private-3", "private-4").as_bytes(),
        ),
        3,
    );
    rejected(site.call(COMPARE, &["interrupt"], initial.as_bytes()), 3);
    rejected(site.call(COMPARE, &selection, preview.as_bytes()), 2);
    assert_eq!(publication(&site.path), saved);
}

#[test]
fn waiting_pages_address_the_initial_and_requeued_versions_without_moving_the_fifo() {
    use biolab_core::workspace::MAX_REPORTED_WORKSPACE_CANDIDATES as PAGE;
    let count = PAGE + 1;
    let site = Site::new(count);
    let first = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    let mut store = ScratchQueue::open(&site.path, &site.root).unwrap();
    let review = store.review(first).unwrap();
    store
        .retry(&[(&review, ProcessCleanup::ConfirmedEmpty)])
        .unwrap();
    drop(store);
    let saved = publication(&site.path);
    let page = json(site.call("inspect-scratch", &["--waiting"], b""));
    assert!(page.contains(r#""waiting":[{"job_id":1,"attempt":1},{"job_id":2,"attempt":0}"#));
    assert!(page.contains(&format!(r#""next_offset":{PAGE},"#)));
    let last = json(site.call("inspect-scratch", &["--waiting", &PAGE.to_string()], b""));
    assert!(last.contains(&format!(
        r#""next_offset":null,"waiting":[{{"job_id":{count},"attempt":0}}]"#
    )));
    for raw in ["-1", "01", &(count + 1).to_string(), "--waiting"] {
        rejected(site.call("inspect-scratch", &["--waiting", raw], b""), 2);
    }
    rejected(site.call(PREVIEW, &["cancel-waiting", "1/0"], b""), 2);
    let last_id = format!("{count}/0");
    let selection = ["cancel-waiting", &last_id, "1/1"];
    let preview = json(site.call(PREVIEW, &selection, b""));
    assert!(preview.contains(r#""changes":[{"job_id":1,"attempt":1"#));
    assert_eq!(publication(&site.path), saved);
    let targets = [
        first,
        AttemptId {
            job_id: count as u64,
            attempt: 0,
        },
    ];
    let receipt = RecoveryPlan::prepare(
        &site.path,
        &site.root,
        RecoveryAction::CancelWaiting(&targets),
    )
    .unwrap()
    .record()
    .unwrap();
    assert_eq!(
        (
            receipt.after.queued,
            receipt.after.cancelled,
            receipt.after.total_attempts
        ),
        (count - 2, 2, 1)
    );
    assert!(json(site.call(COMPARE, &selection, saved.as_bytes()))
        .contains(r#""decision_match":"applied""#));
    let mut store = ScratchQueue::open(&site.path, &site.root).unwrap();
    assert!(store.start(&[(1, b"private")]).is_err());
    store.start(&[(2, b"next")]).unwrap();
}

#[test]
fn no_text_can_request_retry_or_silently_change_a_different_version() {
    let site = Site::new(2);
    let pair = publication(&site.path);
    let mut excess = vec!["abandon"];
    let ids = (1..=MAX_SLOTS + 1)
        .map(|id| format!("{id}/1"))
        .collect::<Vec<_>>();
    excess.extend(ids.iter().map(String::as_str));
    for input in [
        &["retry", "1/1"][..],
        &["retry-watched", "1/1"],
        &["abandon"],
        &["abandon", "1/0"],
        &["abandon", "1/1", "1/1"],
        &["abandon", "1/1", "2/0"],
        &["abandon", "1/2"],
        &["cancel-waiting", "2/0"],
        &["abandon", "1/1001"],
        &["abandon", "1/01"],
        &["abandon", "0/1"],
        &["interrupt", "1/1"],
        &["settle"],
        &excess,
    ] {
        rejected(site.call(PREVIEW, input, b""), 2);
        rejected(site.call(RECORD, input, b"INTERROMPER 1\n"), 2);
        assert_eq!(pair, publication(&site.path));
    }
}
