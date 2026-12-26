//! Integração F02.2/F02.3 em diretórios sintéticos próprios. Sem executor.

use biolab_core::queue::{ProcessCleanup, Queue, QueueError, RecoveryError, State, MAX_JOBS};
use biolab_core::recovery::{PendingRecovery, ReleaseError};
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, WorkspaceError, OWNER_MARKER};
use std::fs;

const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;
const QUOTA: Quota = Quota {
    max_files: 1,
    max_total_bytes: 3,
    max_entries: 4,
};

fn interrupted() -> (TaskWorkspace, Queue) {
    // O pai é o dono exterior dos descartáveis, inclusive dos que a prova deve preservar.
    let root = TaskWorkspace::create(&std::env::temp_dir(), "recovery-case").unwrap();
    let mut queue = Queue::open(&root.path().join("queue.tsv")).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    queue.start_batch(2).unwrap();
    queue.interrupt_batch(&[1, 2]).unwrap();
    (root, queue)
}

fn pending(root: &TaskWorkspace, queue: &Queue, id: u64) -> PendingRecovery {
    let area = TaskWorkspace::create(root.path(), "child").unwrap();
    fs::write(area.output_path("out/item").unwrap(), b"abc").unwrap();
    PendingRecovery::new(
        queue.interrupted_attempt(id, 1, "fixture").unwrap(),
        area,
        OutputPlan::new(&["out/item"], QUOTA).unwrap(),
    )
}

#[test]
fn active_or_uncertain_tree_preserves_files_even_when_the_observer_is_dropped() {
    let (root, mut queue) = interrupted();
    let path = root.path().join("queue.tsv");
    let before = fs::read(&path).unwrap();
    let mut recovery = pending(&root, &queue, 1);
    let item = recovery.path().join("out/item");
    assert!(matches!(
        recovery.release(ProcessCleanup::ProcessesRemaining),
        Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
    ));
    assert!(matches!(
        recovery.release(ProcessCleanup::Unconfirmed),
        Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
    ));
    drop(recovery);
    assert_eq!(fs::read(item).unwrap(), b"abc");
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(path).unwrap(), before);
}

#[test]
fn unwinding_preserves_the_pending_directory_and_its_owner_marker() {
    let (root, queue) = interrupted();
    let recovery = pending(&root, &queue, 1);
    let path = recovery.path().to_owned();
    let marker = fs::read(path.join(OWNER_MARKER)).unwrap();
    let unwound = std::panic::catch_unwind(move || {
        let _owned = recovery;
        panic!("synthetic observer interruption");
    });
    assert!(unwound.is_err());
    assert_eq!(fs::read(path.join(OWNER_MARKER)).unwrap(), marker);
    assert_eq!(fs::read(path.join("out/item")).unwrap(), b"abc");
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
}

#[test]
fn empty_plan_rejects_even_an_empty_directory_but_accepts_the_owner_marker() {
    let (root, mut queue) = interrupted();
    let area = TaskWorkspace::create(root.path(), "none").unwrap();
    let folder = area.path().join("unlisted");
    fs::create_dir(&folder).unwrap();
    let mut recovery = PendingRecovery::new(
        queue.interrupted_attempt(1, 1, "fixture").unwrap(),
        area,
        OutputPlan::new(
            &[],
            Quota {
                max_files: 0,
                max_total_bytes: 0,
                max_entries: 2,
            },
        )
        .unwrap(),
    );
    let error = recovery.release(EMPTY).unwrap_err();
    assert!(matches!(
        error,
        ReleaseError::Workspace(WorkspaceError::ForbiddenEntry)
    ));
    assert!(!error.to_string().contains("unlisted"));
    fs::remove_dir(&folder).unwrap();
    let receipt = recovery.release(EMPTY).unwrap();
    assert!(!recovery.path().try_exists().unwrap());
    queue.requeue_released(&[&receipt]).unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2)]);
}

#[test]
fn failed_preflight_never_removes_an_accepted_prefix_or_widens_the_plan() {
    let (root, mut queue) = interrupted();
    let mut recovery = pending(&root, &queue, 1);
    let path = recovery.path().to_owned();
    let item = path.join("out/item");
    let extra = path.join("extra");
    fs::write(&extra, b"x").unwrap();
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::ForbiddenEntry))
    ));
    assert_eq!(fs::read(&extra).unwrap(), b"x");
    assert_eq!(fs::read(&item).unwrap(), b"abc");
    fs::remove_file(extra).unwrap();
    fs::write(&item, b"abcd").unwrap();
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::QuotaExceeded))
    ));
    assert_eq!(fs::read(&item).unwrap(), b"abcd");
    assert_eq!(queue.start_next().unwrap(), None);
    fs::write(&item, b"abc").unwrap();
    let receipt = recovery.release(EMPTY).unwrap();
    assert!(!path.try_exists().unwrap());
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::AlreadyReleased)
    ));
    assert_eq!(queue.start_next().unwrap(), None);
    queue.requeue_released(&[&receipt]).unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2)]);
}

#[test]
fn relocated_or_substituted_workspace_never_produces_a_receipt() {
    let (root, mut queue) = interrupted();
    let mut recovery = pending(&root, &queue, 1);
    let path = recovery.path().to_owned();
    let moved = root.path().join("moved");
    fs::rename(&path, &moved).unwrap();
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::Missing))
    ));
    fs::create_dir(&path).unwrap();
    fs::copy(moved.join(OWNER_MARKER), path.join(OWNER_MARKER)).unwrap();
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::IdentityChanged))
    ));
    drop(recovery);
    assert!(path.join(OWNER_MARKER).is_file());
    assert_eq!(fs::read(moved.join("out/item")).unwrap(), b"abc");
    assert_eq!(queue.start_next().unwrap(), None);
}

#[test]
fn linked_file_blocks_disposal_and_preserves_both_names() {
    let (root, queue) = interrupted();
    let mut recovery = pending(&root, &queue, 1);
    let inside = recovery.path().join("out/item");
    let outside = root.path().join("unrelated");
    fs::hard_link(&inside, &outside).unwrap();
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::ForbiddenEntry))
    ));
    drop(recovery);
    assert_eq!(fs::read(inside).unwrap(), b"abc");
    assert_eq!(fs::read(outside).unwrap(), b"abc");
}

#[test]
fn released_batch_is_atomic_fifo_and_rejects_replayed_receipts() {
    let (root, mut queue) = interrupted();
    let first = pending(&root, &queue, 1).release(EMPTY).unwrap();
    let second = pending(&root, &queue, 2).release(EMPTY).unwrap();
    let path = root.path().join("queue.tsv");
    let before = fs::read(&path).unwrap();
    queue.requeue_released(&[]).unwrap();
    assert!(matches!(
        queue.requeue_released(&[&first, &first]),
        Err(RecoveryError::Queue(QueueError::DuplicateOutcome))
    ));
    assert!(matches!(
        queue.requeue_released(&vec![&first; MAX_JOBS + 1]),
        Err(RecoveryError::Queue(QueueError::Full))
    ));
    assert_eq!(fs::read(&path).unwrap(), before);

    // Impedir a substituição, sem alterar os bytes originais nem o sidecar.
    let saved = root.path().join("original.tsv");
    fs::rename(&path, &saved).unwrap();
    fs::create_dir(&path).unwrap();
    assert!(matches!(
        queue.requeue_released(&[&second, &first]),
        Err(RecoveryError::Queue(QueueError::Io(_)))
    ));
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(&saved).unwrap(), before);
    fs::remove_dir(&path).unwrap();
    fs::rename(saved, &path).unwrap();
    queue.requeue_released(&[&second, &first]).unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
    queue.interrupt_batch(&[1, 2]).unwrap();
    let retried = fs::read(&path).unwrap();
    assert!(matches!(
        queue.requeue_released(&[&first]),
        Err(RecoveryError::Queue(QueueError::StaleAttempt { .. }))
    ));
    assert_eq!(fs::read(&path).unwrap(), retried);
    drop(queue);
    let mut reopened = Queue::open(&path).unwrap();
    assert!(matches!(
        reopened.requeue_released(&[&second]),
        Err(RecoveryError::DifferentOpening)
    ));
    assert_eq!(fs::read(&path).unwrap(), retried);
}

#[test]
fn cancellation_during_release_disposes_only_its_directory_and_blocks_the_batch() {
    let (root, mut queue) = interrupted();
    let first = pending(&root, &queue, 1).release(EMPTY).unwrap();
    let mut second = pending(&root, &queue, 2);
    let other = TaskWorkspace::create(root.path(), "child").unwrap();
    let sentinel = other.output_path("out/item").unwrap();
    fs::write(&sentinel, b"other").unwrap();
    let barrier = std::sync::Barrier::new(2);
    let cancelled = std::thread::scope(|scope| {
        let releasing = scope.spawn(|| {
            barrier.wait();
            second.release(EMPTY).unwrap()
        });
        barrier.wait();
        queue.cancel(2).unwrap();
        releasing.join().unwrap()
    });
    let path = root.path().join("queue.tsv");
    let before = fs::read(&path).unwrap();
    assert!(!second.path().try_exists().unwrap());
    assert_eq!(fs::read(sentinel).unwrap(), b"other");
    assert!(matches!(
        queue.requeue_released(&[&first, &cancelled]),
        Err(RecoveryError::Queue(QueueError::InvalidTransition {
            from: State::Cancelled,
            to: State::Queued
        }))
    ));
    assert_eq!(fs::read(&path).unwrap(), before);
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    assert_eq!(queue.get(2).unwrap().state, State::Cancelled);
}
