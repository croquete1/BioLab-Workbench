use super::{shared_site, AttemptId, Site, State};
use biolab_core::queue::scratch::{RecoveryAction, RecoveryItem, RecoveryPlan, MAX_SLOTS};
use std::fs;
use RecoveryItem::{Abandon, CancelWaiting, Hold};

fn id(job_id: u64, attempt: u32) -> AttemptId {
    AttemptId { job_id, attempt }
}

fn plan(site: &Site, items: &[RecoveryItem]) -> RecoveryPlan {
    RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Resolve(items)).unwrap()
}

#[test]
fn replacing_a_reviewed_directory_blocks_all_phases_including_the_interruption() {
    let _capacity = crate::scratch::capacity();
    for name in ["slots", "delivery"] {
        let (site, _, mut queue) = shared_site();
        let _attempt = queue.start(&[1]).unwrap();
        drop(queue);
        let before = site.pair();
        let decision = [Abandon(id(1, 1)), CancelWaiting(id(2, 0))];
        let reviewed = plan(&site, &decision);
        let path = site.root.join(name);
        #[cfg(windows)]
        fs::rename(&path, site.path.with_extension("prior")).unwrap();
        #[cfg(target_os = "linux")]
        let previous = {
            use std::os::unix::fs::MetadataExt;
            let number = fs::metadata(&path).unwrap().ino();
            fs::remove_dir(&path).unwrap();
            number
        };
        fs::create_dir(&path).unwrap();
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::MetadataExt;
            assert_ne!(fs::metadata(&path).unwrap().ino(), previous);
        }
        let failed = reviewed.record().unwrap_err();
        assert_eq!(failed.newly_interrupted, 0);
        assert_eq!(site.pair(), before);
        assert_eq!(fs::read_dir(&path).unwrap().count(), 0);
    }
}

#[test]
fn full_selection_rejects_stale_versions_duplicates_and_unrelated_publications() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    let keys = (1..=MAX_SLOTS + 1)
        .map(|id| format!("task-{id}"))
        .collect::<Vec<_>>();
    store
        .submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())
        .unwrap();
    let _active = store.start(&[(1, b"one"), (2, b"two")]).unwrap();
    drop(store);
    let initial = site.pair();
    let mut selected = vec![Hold(id(1, 1)), Abandon(id(2, 1))];
    selected.extend((3..=MAX_SLOTS as u64).map(|job| CancelWaiting(id(job, 0))));
    let stale = plan(&site, &selected);
    assert_eq!(stale.changes().len(), MAX_SLOTS);
    let last = MAX_SLOTS - 1;
    for replacement in [
        Hold(id(1, 1)),
        Abandon(id(1, 1)),
        CancelWaiting(id(MAX_SLOTS as u64, 1)),
        Hold(id(3, 0)),
    ] {
        let mut invalid = selected.clone();
        invalid[last] = replacement;
        assert!(
            RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Resolve(&invalid))
                .is_err()
        );
    }
    let mut oversized = selected.clone();
    oversized.push(CancelWaiting(id(MAX_SLOTS as u64 + 1, 0)));
    assert!(
        RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Resolve(&oversized)).is_err()
    );
    assert_eq!(site.pair(), initial);
    let mut reopened = site.open();
    assert_eq!(reopened.submit(&["other"]).unwrap(), [MAX_SLOTS as u64 + 2]);
    drop(reopened);
    let changed = site.pair();
    assert!(stale.record().is_err());
    assert_eq!(changed, site.pair());
    let receipt = plan(&site, &selected[1..]).record().unwrap();
    assert_eq!(receipt.changed, MAX_SLOTS - 1);
    let current = site.open();
    assert_eq!(current.jobs()[0].state, State::Interrupted);
    assert!(current.jobs()[1..MAX_SLOTS]
        .iter()
        .all(|job| job.state == State::Cancelled));
    assert!(current.jobs()[MAX_SLOTS..]
        .iter()
        .all(|job| job.state == State::Queued && job.attempts == 0));
}
