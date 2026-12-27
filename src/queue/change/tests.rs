use super::*;
use crate::workspace::{OutputPlan, Quota, TaskWorkspace};
use std::fs;

#[test]
fn late_archive_collision_preserves_the_visible_decision_and_recovers_without_replay() {
    use crate::queue::history::{read_history_file, save_capture, Capture, RecoveryHistory};
    fn occupied(path: &Path) -> std::io::Result<()> {
        fs::File::create_new(path.with_extension("occupied.tsv"))?.write_all(b"prior work")
    }
    use std::io::Write as _;
    let root = TaskWorkspace::create(&std::env::temp_dir(), "archive-collision").unwrap();
    let path = root.path().join("queue");
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue.submit("a", "x").unwrap();
    let plan = OutputPlan::new(
        &[],
        Quota {
            max_total_bytes: 0,
            max_files: 0,
            max_entries: 1,
        },
    )
    .unwrap();
    let job = queue.get(1).unwrap().clone();
    let _guard = queue.start_custodied(&job, &areas, plan).unwrap();
    let initial = Capture::Begin.from_queue(&queue, &areas).unwrap();
    drop(queue);
    let first = path.with_extension("first.tsv");
    let occupied_path = path.with_extension("occupied.tsv");
    let retry = path.with_extension("recovered.tsv");
    save_capture(&first, initial.as_bytes()).unwrap();
    let review = ChangeReview::prepare(&path, &areas, QueueChange::InterruptRunning)
        .unwrap()
        .with_history(Some(&first), &occupied_path)
        .unwrap();
    assert!(matches!(
        review.record_with_sync(occupied),
        Err(ChangeError::PublishedWithoutHistory(
            HistoryError::DestinationChanged
        ))
    ));
    assert_eq!(fs::read(&occupied_path).unwrap(), b"prior work");
    let bytes = fs::read(&path).unwrap();
    assert_eq!(
        TrackedSnapshot::parse(&bytes).unwrap().jobs()[0].state,
        State::Interrupted
    );
    assert!(ChangeReview::prepare(&path, &areas, QueueChange::InterruptRunning).is_err());
    let recovered = Capture::After {
        previous: &read_history_file(&first).unwrap(),
        decision: "interrupt",
    }
    .from_path(&path, &areas)
    .unwrap();
    save_capture(&retry, recovered.as_bytes()).unwrap();
    let history = RecoveryHistory::parse(&read_history_file(&retry).unwrap()).unwrap();
    assert_eq!(history.steps().len(), 1);
    assert_eq!(history.steps()[0].interrupted, 1);
    assert_eq!(fs::read(&path).unwrap(), bytes);
    assert_eq!(fs::read(&first).unwrap(), initial.as_bytes());
    assert!(fs::read_dir(root.path()).unwrap().all(|entry| !entry
        .unwrap()
        .file_name()
        .to_string_lossy()
        .starts_with(".biolab-history-")));
}

#[test]
fn operator_publication_reports_sync_failure_and_never_undoes_the_visible_change() {
    fn refuse(_: &Path) -> std::io::Result<()> {
        Err(std::io::Error::other("sync"))
    }
    let root = TaskWorkspace::create(&std::env::temp_dir(), "sync-review").unwrap();
    let path = root.path().join("queue");
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue.submit("a", "fixture").unwrap();
    let plan = OutputPlan::new(
        &[],
        Quota {
            max_total_bytes: 0,
            max_files: 0,
            max_entries: 1,
        },
    )
    .unwrap();
    let job = queue.get(1).unwrap().clone();
    let _guard = queue.start_custodied(&job, &areas, plan).unwrap();
    drop(queue);
    for (action, state) in [
        (QueueChange::InterruptRunning, State::Interrupted),
        (QueueChange::CancelInterrupted(&[(1, 1)]), State::Cancelled),
    ] {
        let pending = ChangeReview::prepare(&path, &areas, action).unwrap();
        assert!(matches!(
            pending.record_with_sync(refuse),
            Err(ChangeError::PublishedUnconfirmed(
                QueueError::DurabilityUncertain(_)
            ))
        ));
        let bytes = fs::read(&path).unwrap();
        let snapshot = TrackedSnapshot::parse(&bytes).unwrap();
        assert_eq!(snapshot.jobs()[0].state, state);
        assert_eq!(snapshot.binding_count(), 1);
        assert_eq!(snapshot.inspect_areas(&areas).unwrap().matching_metadata, 1);
        assert!(ChangeReview::prepare(&path, &areas, action).is_err());
        assert_eq!(fs::read(&path).unwrap(), bytes);
    }
}
