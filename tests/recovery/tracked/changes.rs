use super::Fixture;
use biolab_core::queue::{
    check_tracked_reopening, ChangeError, ChangeReview, Queue, QueueChange, QueueError, State,
};
use biolab_core::workspace::OWNER_MARKER;
use std::fs;

fn running() -> Fixture {
    let (fixture, mut queue) = Fixture::new();
    drop(fixture.pair(&mut queue));
    fixture
}

fn interrupt(f: &Fixture) -> ChangeReview {
    ChangeReview::prepare(&f.path, &f.areas, QueueChange::InterruptRunning).unwrap()
}

fn cancellation(f: &Fixture, items: &[(u64, u32)]) -> Result<ChangeReview, ChangeError> {
    ChangeReview::prepare(&f.path, &f.areas, QueueChange::CancelInterrupted(items))
}

#[test]
fn operator_never_targets_a_queue_copied_under_the_area_root() {
    let f = running();
    let before = f.bytes();
    let inside = f.folders()[0].join("out");
    for folder in [&f.areas, &inside] {
        let copy = folder.join("copy");
        fs::copy(&f.path, &copy).unwrap();
        fs::copy(f.path.with_extension("lock"), copy.with_extension("lock")).unwrap();
        let result = ChangeReview::prepare(&copy, &f.areas, QueueChange::InterruptRunning);
        assert!(matches!(
            result,
            Err(ChangeError::Queue(QueueError::StorageInsideAreas))
        ));
        assert_eq!(fs::read(&copy).unwrap(), before);
        assert_eq!(f.bytes(), before);
    }
    assert_eq!(fs::read(inside.join("item")).unwrap(), b"one");
}

#[test]
fn operator_reviews_interruptions_then_cancels_only_the_selected_attempts() {
    let f = running();
    let before = f.bytes();
    let folders = f.folders();
    let review = interrupt(&f);
    assert_eq!(review.destination(), State::Interrupted);
    assert_eq!(review.count(), 2);
    assert_eq!(review.report().running, 2);
    let shown = review
        .selected()
        .map(|(job, _)| (job.job_id, job.attempt))
        .collect::<Vec<_>>();
    assert_eq!(shown, [(1, 1), (2, 1)]);
    assert!(matches!(
        cancellation(&f, &[(1, 1)]),
        Err(ChangeError::RunningJobs)
    ));
    assert_eq!(before, f.bytes());
    let competing = interrupt(&f);
    review.record().unwrap();
    let after = f.bytes();
    assert!(matches!(competing.record(), Err(ChangeError::Changed)));
    let pair = [before.as_slice(), b"===\n", &after].concat();
    assert_eq!(
        check_tracked_reopening(&pair)
            .unwrap()
            .unwrap()
            .running_to_interrupted,
        2
    );
    assert_eq!(after, f.bytes());

    let review = cancellation(&f, &[(2, 1)]).unwrap();
    assert_eq!(review.count(), 1);
    assert_eq!(review.destination(), State::Cancelled);
    assert_eq!(review.selected().next().unwrap().0.job_id, 2);
    review.record().unwrap();
    let snapshot = f.snapshot();
    assert_eq!(snapshot.binding_count(), 2);
    let states = snapshot
        .jobs()
        .iter()
        .map(|job| (job.state, job.attempts))
        .collect::<Vec<_>>();
    assert_eq!(
        states,
        [
            (State::Interrupted, 1),
            (State::Cancelled, 1),
            (State::Queued, 0)
        ]
    );
    assert_eq!(folders, f.folders());
    for (folder, payload) in folders.iter().zip([b"one", b"two"]) {
        assert_eq!(fs::read(folder.join("out/item")).unwrap(), payload);
        assert!(folder.join(OWNER_MARKER).is_file());
    }
}

#[test]
fn no_cancel_prefix_is_recorded_for_invalid_repeated_or_stale_attempts() {
    let f = running();
    interrupt(&f).record().unwrap();
    let expected = f.bytes();
    for selection in [
        &[][..],
        &[(1, 0)],
        &[(1, 1), (2, 2)],
        &[(1, 1), (3, 0)],
        &[(2, 1), (2, 1)],
        &[(1, 1), (77, 1)],
    ] {
        assert!(cancellation(&f, selection).is_err());
        assert_eq!(f.bytes(), expected);
    }
    assert!(matches!(
        ChangeReview::prepare(&f.path, &f.areas, QueueChange::InterruptRunning),
        Err(ChangeError::Empty)
    ));
    assert!(matches!(
        cancellation(&f, &[(1, 1); 10_001]),
        Err(ChangeError::Queue(QueueError::Full))
    ));
    assert_eq!(f.bytes(), expected);
    let review = cancellation(&f, &[(2, 1), (1, 1)]).unwrap();
    assert_eq!(
        review
            .selected()
            .map(|(job, _)| job.job_id)
            .collect::<Vec<_>>(),
        [1, 2]
    );
    review.record().unwrap();
    assert!(f.snapshot().jobs()[..2]
        .iter()
        .all(|job| job.state == State::Cancelled));
}

#[test]
fn existing_lock_is_required_and_no_review_holds_it_during_a_decision() {
    let f = running();
    let before = f.bytes();
    let lock = f.path.with_extension("lock");
    let original = f.path.with_extension("saved");
    let require_error = || {
        assert!(ChangeReview::prepare(&f.path, &f.areas, QueueChange::InterruptRunning).is_err());
        assert_eq!(before, f.bytes());
    };
    fs::rename(&lock, &original).unwrap();
    require_error();
    assert!(!lock.try_exists().unwrap());
    fs::hard_link(&original, &lock).unwrap();
    require_error();
    fs::remove_file(&lock).unwrap();
    fs::write(&lock, b"biolab-queue-lock\t3\n").unwrap();
    require_error();
    fs::remove_file(&lock).unwrap();
    fs::rename(&original, &lock).unwrap();
    #[cfg(windows)]
    for path in [&f.path, &lock] {
        use std::os::windows::fs::OpenOptionsExt;
        let review = interrupt(&f);
        let exclusive = fs::OpenOptions::new()
            .read(true)
            .share_mode(0)
            .open(path)
            .unwrap();
        assert!(matches!(review.record(), Err(ChangeError::Queue(_))));
        drop(exclusive);
        assert_eq!(f.bytes(), before);
    }
    let review = interrupt(&f);
    let held = fs::OpenOptions::new()
        .read(true)
        .write(true)
        .open(&lock)
        .unwrap();
    held.try_lock().unwrap();
    require_error();
    assert!(matches!(
        review.record(),
        Err(ChangeError::Queue(QueueError::Locked))
    ));
    held.unlock().unwrap();
    assert_eq!(before, f.bytes());
    drop(interrupt(&f));
    assert_eq!(before, f.bytes());
}

#[test]
fn replacing_a_removed_document_lock_or_marker_abandons_the_pending_decision() {
    for index in 0..3 {
        let f = running();
        let before = f.bytes();
        let second = f.folders()[1].clone();
        let paths = [
            f.path.clone(),
            f.path.with_extension("lock"),
            second.join(OWNER_MARKER),
        ];
        let path = &paths[index];
        let original = fs::read(path).unwrap();
        let pending = interrupt(&f);
        let retired = f.path.with_extension("retired");
        fs::rename(path, &retired).unwrap();
        fs::remove_file(&retired).unwrap();
        fs::write(path, &original).unwrap();
        assert!(matches!(pending.record(), Err(ChangeError::Changed)));
        assert_eq!(f.bytes(), before);
        assert_eq!(fs::read(path).unwrap(), original);
        assert_eq!(fs::read(second.join("out/item")).unwrap(), b"two");
        interrupt(&f).record().unwrap();
        assert_ne!(f.bytes(), before);
    }
}

#[test]
fn an_in_place_marker_timestamp_change_invalidates_the_decision() {
    use std::time::SystemTime;
    let f = running();
    let before = f.bytes();
    let second = f.folders()[1].clone();
    let path = second.join(OWNER_MARKER);
    let pending = interrupt(&f);
    let marker = fs::OpenOptions::new().write(true).open(&path).unwrap();
    marker.set_modified(SystemTime::UNIX_EPOCH).unwrap();
    drop(marker);
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert_eq!(f.bytes(), before);
    assert_eq!(fs::read(second.join("out/item")).unwrap(), b"two");
    interrupt(&f).record().unwrap();
}

#[test]
fn a_pending_review_does_not_prevent_the_owner_from_finishing_an_area() {
    use biolab_core::workspace::TaskWorkspace;
    let f = running();
    let before = f.bytes();
    let spare = TaskWorkspace::create(&f.areas, "spare").unwrap();
    let name = spare.path().to_owned();
    let pending = interrupt(&f);
    spare.finish().unwrap();
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert!(!name.try_exists().unwrap());
    assert_eq!(f.bytes(), before);
    interrupt(&f).record().unwrap();
}

#[test]
fn recycling_an_empty_directory_without_a_marker_invalidates_review() {
    let f = running();
    let before = f.bytes();
    let empty = f.areas.join("attempt-1-2-3");
    let retired = f.path.with_extension("retired");
    fs::create_dir(&empty).unwrap();
    let pending = interrupt(&f);
    fs::rename(&empty, &retired).unwrap();
    fs::remove_dir(&retired).unwrap();
    fs::create_dir(&empty).unwrap();
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert_eq!(f.bytes(), before);
    assert!(fs::read_dir(&empty).unwrap().next().is_none());
    interrupt(&f).record().unwrap();
}

#[test]
fn identical_replacements_and_in_place_changes_outside_the_selection_are_refused() {
    let f = running();
    for path in [&f.path, &f.path.with_extension("lock")] {
        let pending = interrupt(&f);
        let before = f.bytes();
        let original = f.path.with_extension("original");
        fs::rename(path, &original).unwrap();
        fs::copy(&original, path).unwrap();
        assert!(matches!(pending.record(), Err(ChangeError::Changed)));
        assert_eq!(before, f.bytes());
        fs::remove_file(path).unwrap();
        fs::rename(original, path).unwrap();
    }
    interrupt(&f).record().unwrap();
    let pending = cancellation(&f, &[(1, 1)]).unwrap();
    let text = String::from_utf8(f.bytes()).unwrap();
    let edited = text.replace("\tc\tfixture\tqueued\t", "\tz\tfixture\tqueued\t");
    assert_ne!(text, edited);
    fs::write(&f.path, &edited).unwrap();
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert_eq!(f.bytes(), edited.as_bytes());
    let pending = cancellation(&f, &[(1, 1)]).unwrap();
    let mut other = Queue::open_tracked(&f.path).unwrap();
    other.submit("new", "fixture").unwrap();
    drop(other);
    let after = f.bytes();
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert_eq!(after, f.bytes());
}

#[test]
fn a_new_candidate_or_replaced_marker_invalidates_the_decision_even_on_another_job() {
    let f = running();
    let pending = interrupt(&f);
    let before = f.bytes();
    let additional = f.areas.join("attempt-1-2-3");
    fs::create_dir(&additional).unwrap();
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert_eq!(before, f.bytes());
    interrupt(&f).record().unwrap();
    let pending = cancellation(&f, &[(1, 1)]).unwrap();
    let before = f.bytes();
    let second = f.folders()[1].clone();
    let marker = second.join(OWNER_MARKER);
    let original = f.path.with_extension("marker");
    fs::rename(&marker, &original).unwrap();
    fs::copy(&original, &marker).unwrap();
    assert!(matches!(pending.record(), Err(ChangeError::Changed)));
    assert_eq!(before, f.bytes());
    assert_eq!(fs::read(second.join("out/item")).unwrap(), b"two");
    let pending = cancellation(&f, &[(1, 1)]).unwrap();
    let relocated = f.path.with_extension("elsewhere");
    fs::rename(&f.areas, &relocated).unwrap();
    fs::create_dir(&f.areas).unwrap();
    assert!(matches!(pending.record(), Err(ChangeError::Inspection(_))));
    assert_eq!(before, f.bytes());
    assert!(relocated.join("attempt-1-2-3").is_dir());
}

#[test]
fn same_counts_do_not_hide_a_different_unclassified_name_during_review() {
    let f = running();
    let dir = f.areas.join("entrada privada A");
    let other = f.areas.join("entrada privada B");
    let archive = f.path.with_extension("after.tsv");
    fs::create_dir(&dir).unwrap();
    fs::write(dir.join("data"), b"unclassified").unwrap();
    let before = f.bytes();
    let review = interrupt(&f).with_history(None, &archive).unwrap();
    assert_eq!(review.report().unclassified_entries, 1);
    fs::rename(&dir, &other).unwrap();
    assert!(matches!(review.record(), Err(ChangeError::Changed)));
    assert_eq!(f.bytes(), before);
    assert!(!archive.exists());
    assert_eq!(fs::read(other.join("data")).unwrap(), b"unclassified");
    // O operador ainda pode registar a interrupção após uma nova observação.
    interrupt(&f).record().unwrap();
    assert_eq!(fs::read(other.join("data")).unwrap(), b"unclassified");
}

#[test]
fn a_new_directory_with_the_same_missing_marker_cannot_receive_an_old_decision() {
    let f = running();
    let second = f.folders()[1].clone();
    let marker = f.path.with_extension("marker");
    let previous = f.path.with_extension("area");
    fs::rename(second.join(OWNER_MARKER), marker).unwrap();
    interrupt(&f).record().unwrap();
    let before = f.bytes();
    let review = cancellation(&f, &[(1, 1)]).unwrap();
    fs::rename(&second, &previous).unwrap();
    fs::create_dir(&second).unwrap();
    fs::write(second.join("foreign"), b"other").unwrap();
    assert!(matches!(review.record(), Err(ChangeError::Changed)));
    assert_eq!(f.bytes(), before);
    assert_eq!(fs::read(second.join("foreign")).unwrap(), b"other");
    assert_eq!(fs::read(previous.join("out/item")).unwrap(), b"two");
}
