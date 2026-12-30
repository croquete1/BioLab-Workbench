use super::*;
use crate::workspace::TaskWorkspace;
use std::io;

const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

fn fail_sync(_: &Path) -> io::Result<()> {
    Err(io::Error::other("falha depois da substituição"))
}

#[test]
fn reopening_holds_the_queue_and_rechecks_publication_after_claiming_the_directory() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-claim").unwrap();
    let root = owner.path().join("slots");
    let path = owner.path().join("queue");
    let record = owner.path().join("queue.checkpoint.lock");
    let saved = owner.path().join("saved");
    fs::create_dir(&root).unwrap();
    let directory = ScratchDirectory::new(&root).unwrap();
    let mut store = ScratchQueue::create(&path, &root).unwrap();
    store.submit(&["started", "waiting"]).unwrap();
    store.start(&[(1, b"private")]).unwrap();
    drop(store);
    let original = fs::read(&path).unwrap();
    let checkpoint = fs::read(&record).unwrap();
    let wrong = Kind::Echo("a".repeat(64));
    let refused = Queue::reopen_scratch(&path, &directory, wrong, || {
        panic!("referência incompatível não pode reservar a pasta")
    });
    assert!(matches!(
        refused,
        Err(ScratchError::Queue(QueueError::BindingMismatch))
    ));
    for file in [&path, &record] {
        let changed = Queue::reopen_scratch(&path, &directory, Kind::RoundTrip, || {
            assert!(matches!(
                inspect_local(&path, &root),
                Err(QueueError::Locked)
            ));
            let lease = Lease::acquire(&root)?;
            fs::rename(file, &saved).unwrap();
            fs::copy(&saved, file).unwrap();
            Ok(lease)
        });
        assert!(matches!(
            changed,
            Err(ScratchError::Queue(QueueError::DocumentChanged))
        ));
        assert_eq!(fs::read(&path).unwrap(), original);
        assert_eq!(fs::read(&record).unwrap(), checkpoint);
        check_directory(&root, false, std::iter::empty()).unwrap();
        fs::remove_file(file).unwrap();
        fs::rename(&saved, file).unwrap();
    }
    let changed = Queue::reopen_scratch(&path, &directory, Kind::RoundTrip, || {
        let lease = Lease::acquire(&root)?;
        fs::hard_link(crate::queue::LockGuard::path(&path), &saved).unwrap();
        Ok(lease)
    });
    assert!(matches!(
        changed,
        Err(ScratchError::Queue(QueueError::LockNeedsReview))
    ));
    assert_eq!(fs::read(&path).unwrap(), original);
    assert_eq!(fs::read(&record).unwrap(), checkpoint);
    fs::remove_file(&saved).unwrap();
    let report = inspect_local(&path, &root).unwrap();
    assert_eq!(report.summary.running, 1);
    let store = ScratchQueue::open(&path, &root).unwrap();
    assert_eq!(store.jobs()[0].state, State::Interrupted);
    assert_eq!(store.jobs()[1].state, State::Queued);
}

#[test]
fn a_late_directory_entry_stops_reopening_before_interrupting() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "late-entry").unwrap();
    let root = owner.path().join("slots");
    let queue = owner.path().join("queue");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["started", "waiting"]).unwrap();
    store.start(&[(1, b"private")]).unwrap();
    drop(store);
    let witness = fs::read(queue.with_extension("checkpoint.lock")).unwrap();
    let visible = fs::read(&queue).unwrap();
    let late = root.join("preserve");
    let directory = ScratchDirectory::new(&root).unwrap();
    let outcome = Queue::reopen_scratch(&queue, &directory, Kind::RoundTrip, || {
        let lease = directory.claim()?;
        fs::write(&late, b"late").unwrap();
        Ok(lease)
    });
    assert_eq!(
        fs::read(queue.with_extension("checkpoint.lock")).unwrap(),
        witness
    );
    assert_eq!(fs::read(&queue).unwrap(), visible);
    assert_eq!(fs::read(&late).unwrap(), b"late");
    assert!(matches!(outcome, Err(ScratchError::UnexpectedEntry)));
    let observed = inspect_local(&queue, &root).unwrap();
    assert_eq!(observed.summary.publication, Publication::Settled);
    assert_eq!(observed.summary.running, 1);
    assert!(observed.slots_have_entries);
}

#[test]
fn uncertain_reservation_never_leaves_a_live_handle_or_replays_a_start() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-sync").unwrap();
    let root = owner.path().join("slots");
    fs::create_dir(&root).unwrap();
    let path = owner.path().join("queue");
    let mut store = ScratchQueue::create(&path, &root).unwrap();
    store.submit(&["running", "uncertain", "waiting"]).unwrap();
    let existing = store.start(&[(1, b"first")]).unwrap();
    store.queue.sync_directory = fail_sync;
    assert!(matches!(
        store.start(&[(2, b"second")]),
        Err(ScratchError::Queue(QueueError::DurabilityUncertain(_)))
    ));
    assert_eq!(store.reserved_bytes(), SLOT_BYTES);
    assert_eq!(store.jobs()[1].state, State::Running);
    check_directory(&root, true, store.slots.values()).unwrap();
    assert!(matches!(
        store.append(&existing[0], b"first"),
        Err(ScratchError::Queue(QueueError::ReopenRequired))
    ));
    drop(store);
    check_directory(&root, false, std::iter::empty()).unwrap();
    let mut store = ScratchQueue::open(&path, &root).unwrap();
    assert_eq!(
        store.jobs().iter().map(|job| job.state).collect::<Vec<_>>(),
        [State::Interrupted, State::Interrupted, State::Queued]
    );
    let first = store.review(existing[0].id()).unwrap();
    store.queue.sync_directory = fail_sync;
    assert!(matches!(
        store.retry(&[(&first, EMPTY)]),
        Err(ScratchError::Queue(QueueError::DurabilityUncertain(_)))
    ));
    assert!(store.retry(&[(&first, EMPTY)]).is_err());
    assert!(store.start(&[(1, b"retry")]).is_err());
    drop(store);
    let mut store = ScratchQueue::open(&path, &root).unwrap();
    assert_eq!(store.jobs()[0].state, State::Queued);
    assert_eq!(store.jobs()[1].state, State::Interrupted);
    let retry = store.start(&[(1, b"retry")]).unwrap();
    assert_eq!(retry[0].id().attempt, 2);
}

#[test]
fn uncertain_final_publication_cannot_duplicate_the_verified_write_or_cancellation() {
    for end in [
        Finish::Verify,
        Finish::Interrupted,
        Finish::Cancelled,
        Finish::Failed,
    ] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-final").unwrap();
        let root = owner.path().join("slots");
        fs::create_dir(&root).unwrap();
        let path = owner.path().join("queue");
        let mut store = ScratchQueue::create(&path, &root).unwrap();
        store.submit(&["slot"]).unwrap();
        let item = store.start(&[(1, b"ok")]).unwrap().pop().unwrap();
        store.append(&item, b"ok").unwrap();
        store.queue.sync_directory = fail_sync;
        assert!(matches!(
            store.finish(&item, end, EMPTY),
            Err(ScratchError::Queue(QueueError::DurabilityUncertain(_)))
        ));
        assert_eq!(store.reserved_bytes(), 0);
        assert!(matches!(
            store.finish(&item, end, EMPTY),
            Err(ScratchError::Queue(QueueError::ReopenRequired))
        ));
        drop(store);
        check_directory(&root, false, std::iter::empty()).unwrap();
        let mut store = ScratchQueue::open(&path, &root).unwrap();
        assert_eq!(store.jobs()[0].state, end.state());
        assert_eq!(store.jobs()[0].attempts, 1);
        assert!(store.finish(&item, end, EMPTY).is_err());
        if end == Finish::Interrupted {
            let item = store.review(item.id()).unwrap();
            store.queue.sync_directory = fail_sync;
            assert!(matches!(
                store.abandon(&[&item]),
                Err(ScratchError::Queue(QueueError::DurabilityUncertain(_)))
            ));
            drop(store);
            assert_eq!(
                ScratchQueue::open(&path, &root).unwrap().jobs()[0].state,
                State::Cancelled
            );
        }
    }
}

#[test]
fn closing_the_root_lease_releases_it_even_during_a_concurrent_process_start() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-lease").unwrap();
    let root = owner.path().join("slots");
    fs::create_dir(&root).unwrap();
    let path = owner.path().join("queue");
    let store = ScratchQueue::create(&path, &root).unwrap();
    // Um fork conserva a mesma descrição até exec. Reproduzir o intervalo
    // sem depender de um interleaving específico do runner de testes.
    #[cfg(target_os = "linux")]
    let inherited = store._lease.fork_reference();
    #[cfg(windows)]
    assert!(fs::File::open(root.join(Lease::NAME)).is_err());
    assert!(Lease::acquire(&root).is_err());
    drop(store);
    let next = ScratchQueue::open(&path, &root).unwrap();
    #[cfg(target_os = "linux")]
    drop(inherited);
    assert!(Lease::acquire(&root).is_err());
    drop(next);
    check_directory(&root, false, std::iter::empty()).unwrap();
}
