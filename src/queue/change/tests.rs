use super::*;
use crate::workspace::{OutputPlan, Quota, TaskWorkspace};
use std::fs;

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
