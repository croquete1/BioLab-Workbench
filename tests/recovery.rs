//! Integração F02.2/F02.3 em diretórios sintéticos próprios. Sem executor.

#[path = "recovery/batch.rs"]
mod batch;
#[path = "recovery/contents.rs"]
mod contents;
#[path = "recovery/custody.rs"]
mod custody;
#[path = "recovery/loss.rs"]
mod loss;
#[cfg(any(windows, target_os = "linux"))]
#[path = "fixtures/custody_blocked.rs"]
mod refusal;
#[cfg(any(windows, all(target_os = "linux", target_arch = "x86_64")))]
#[path = "recovery/scratch.rs"]
mod scratch;
#[path = "recovery/stream.rs"]
mod stream;
#[path = "recovery/tracked.rs"]
mod tracked;

use biolab_core::queue::{ProcessCleanup, Queue, QueueError, RecoveryError, State, MAX_JOBS};
use biolab_core::recovery::{GuardedAttempt, ReleaseError};
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, WorkspaceError, OWNER_MARKER};
use std::fs;

const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;
const QUOTA: Quota = Quota {
    max_files: 1,
    max_total_bytes: 3,
    max_entries: 4,
};

fn queued() -> (TaskWorkspace, Queue) {
    // O pai é o dono exterior dos descartáveis, inclusive dos que a prova deve preservar.
    let root = TaskWorkspace::create(&std::env::temp_dir(), "recovery-case").unwrap();
    let mut queue = Queue::open(&root.path().join("queue.tsv")).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    (root, queue)
}

fn plan() -> OutputPlan {
    OutputPlan::new(&["out/item"], QUOTA).unwrap()
}

// Esgotar a publicação sem retirar a fila original. Uma troca do TSV é
// recusada antes da limpeza e já não exerce a falha tardia de gravação.
fn block_publication(root: &TaskWorkspace) -> std::path::PathBuf {
    let candidate = |index| {
        root.path()
            .join(format!("queue.tsv.tmp-{}-{index}", std::process::id()))
    };
    for index in 0..128 {
        fs::create_dir(candidate(index)).unwrap();
    }
    candidate(127)
}

fn start(root: &TaskWorkspace, queue: &mut Queue, id: u64) -> GuardedAttempt {
    let job = queue.get(id).unwrap().clone();
    let area = queue.start_guarded(&job, root.path(), plan()).unwrap();
    fs::write(area.output_path("out/item").unwrap(), b"abc").unwrap();
    area
}

fn interrupted() -> (TaskWorkspace, Queue, GuardedAttempt) {
    let (root, mut queue) = queued();
    let area = start(&root, &mut queue, 1);
    queue.interrupt(1).unwrap();
    queue.cancel(2).unwrap();
    (root, queue, area)
}

fn interrupted_pair() -> (TaskWorkspace, Queue, GuardedAttempt, GuardedAttempt) {
    let (root, mut queue) = queued();
    let first = start(&root, &mut queue, 1);
    let second = start(&root, &mut queue, 2);
    queue.interrupt_batch(&[1, 2]).unwrap();
    (root, queue, first, second)
}

#[test]
fn guarded_start_checks_the_entire_fifo_head_before_creating_a_directory() {
    let (root, mut queue) = queued();
    let path = root.path().join("queue.tsv");
    let before = fs::read(&path).unwrap();
    let first = queue.get(1).unwrap().clone();
    let mut wrong = vec![queue.get(2).unwrap().clone()];
    for index in 0..5 {
        let mut job = first.clone();
        match index {
            0 => job.id = 2,
            1 => job.key = "other".to_string(),
            2 => job.adapter_id = "other".to_string(),
            3 => job.attempts += 1,
            _ => job.state = State::Running,
        }
        wrong.push(job);
    }
    let missing = root.path().join("missing");
    for job in &wrong {
        assert!(matches!(
            queue.start_guarded(job, &missing, plan()),
            Err(ReleaseError::NotCurrentHead)
        ));
    }
    assert!(matches!(
        queue.start_guarded(&first, &missing, plan()),
        Err(ReleaseError::Workspace(WorkspaceError::InvalidRoot))
    ));
    let impossible = OutputPlan::new(
        &[],
        Quota {
            max_entries: 0,
            ..QUOTA
        },
    )
    .unwrap();
    assert!(matches!(
        queue.start_guarded(&first, root.path(), impossible),
        Err(ReleaseError::Workspace(WorkspaceError::TooManyEntries))
    ));
    assert_eq!(fs::read(path).unwrap(), before);
    assert_eq!(queue.get(1), Some(&first));
    assert!(fs::read_dir(root.path())
        .unwrap()
        .all(|e| e.unwrap().file_type().unwrap().is_file()));
    let mut area = start(&root, &mut queue, 1);
    assert!(matches!(
        queue.start_guarded(&first, root.path(), plan()),
        Err(ReleaseError::NotCurrentHead)
    ));
    queue.cancel(1).unwrap();
    area.finish(EMPTY).unwrap();
}

#[test]
fn failed_queue_write_reclaims_only_the_unpublished_workspace() {
    let (root, mut queue) = queued();
    let job = queue.get(1).unwrap().clone();
    let path = root.path().join("queue.tsv");
    let saved = root.path().join("saved");
    let before = fs::read(&path).unwrap();
    fs::rename(&path, &saved).unwrap();
    fs::create_dir(&path).unwrap();
    let sibling = root.path().join("sibling");
    fs::create_dir(&sibling).unwrap();
    fs::write(sibling.join("keep"), b"keep").unwrap();
    let names = || {
        let mut all: Vec<_> = fs::read_dir(root.path())
            .unwrap()
            .map(|entry| entry.unwrap().file_name())
            .collect();
        all.sort();
        all
    };
    let expected = names();
    assert!(matches!(
        queue.start_guarded(&job, root.path(), plan()),
        Err(ReleaseError::Queue(QueueError::DocumentChanged))
    ));
    assert_eq!(names(), expected);
    assert_eq!(fs::read(&saved).unwrap(), before);
    assert_eq!(fs::read(sibling.join("keep")).unwrap(), b"keep");
    assert_eq!(queue.get(1), Some(&job));
    fs::remove_dir(&path).unwrap();
    fs::rename(saved, path).unwrap();
    let last = block_publication(&root);
    let expected = names();
    assert!(matches!(
        queue.start_guarded(&job, root.path(), plan()),
        Err(ReleaseError::Queue(QueueError::Io(_)))
    ));
    assert_eq!(names(), expected);
    assert_eq!(queue.get(1), Some(&job));
    fs::remove_dir(last).unwrap();
    let mut area = start(&root, &mut queue, 1);
    assert_eq!(queue.get(1).unwrap().attempts, 1);
    area.finish(EMPTY).unwrap();
}

#[test]
fn a_guard_does_not_authorize_an_identical_queue_with_a_new_lock() {
    let (root, queue, mut area) = interrupted();
    let path = root.path().join("queue.tsv");
    let marker = root.path().join("queue.tsv.lock");
    let saved = root.path().join("prior-marker");
    let original = fs::read(&path).unwrap();
    drop(queue);
    fs::rename(&marker, &saved).unwrap();
    fs::copy(&saved, &marker).unwrap();
    let another = Queue::open(&path).unwrap();
    assert!(matches!(
        area.recovery(&another),
        Err(ReleaseError::DifferentJob)
    ));
    assert_eq!(fs::read(&path).unwrap(), original);
    assert_eq!(fs::read(area.path().join("out/item")).unwrap(), b"abc");
    drop(another);
    fs::remove_file(&marker).unwrap();
    fs::rename(saved, marker).unwrap();
    let mut queue = Queue::open(&path).unwrap();
    let receipt = area.recovery(&queue).unwrap().release(EMPTY).unwrap();
    queue.requeue_released(&[&receipt]).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
}

#[test]
fn guarded_release_rejects_another_queue_or_a_replaced_job_at_the_same_path() {
    let (root, queue, mut area) = interrupted();
    let path = root.path().join("queue.tsv");
    let copy = root.path().join("copy.tsv");
    fs::copy(&path, &copy).unwrap();
    let other = Queue::open(&copy).unwrap();
    assert!(matches!(
        area.recovery(&other),
        Err(ReleaseError::DifferentJob)
    ));
    drop(queue);
    let original = fs::read_to_string(&path).unwrap();
    for (from, to) in [
        ("\ta\t", "\tz\t"),
        ("\tfixture\t", "\tother\t"),
        ("interrupted\t1", "interrupted\t2"),
    ] {
        let changed = original.replacen(from, to, 1);
        assert_ne!(original, changed);
        fs::write(&path, &changed).unwrap();
        let changed_queue = Queue::open(&path).unwrap();
        let refused = area.recovery(&changed_queue);
        match from {
            "\ta\t" => assert!(matches!(refused, Err(ReleaseError::DifferentJob))),
            "\tfixture\t" => assert!(matches!(
                refused,
                Err(ReleaseError::Queue(QueueError::InvalidAdapter))
            )),
            _ => assert!(matches!(
                refused,
                Err(ReleaseError::Queue(QueueError::StaleAttempt { .. }))
            )),
        }
        assert_eq!(fs::read_to_string(&path).unwrap(), changed);
        assert_eq!(fs::read(area.path().join("out/item")).unwrap(), b"abc");
    }
    fs::write(&path, original).unwrap();
    let mut queue = Queue::open(&path).unwrap();
    let receipt = area.recovery(&queue).unwrap().release(EMPTY).unwrap();
    assert!(matches!(
        area.recovery(&queue),
        Err(ReleaseError::AlreadyReleased)
    ));
    queue.requeue_released(&[&receipt]).unwrap();
    assert_eq!(queue.start_batch(1).unwrap(), [(1, 2)]);
}

#[test]
fn cancellation_and_terminal_outcomes_allow_cleanup_without_a_retry() {
    for state in [State::Cancelled, State::Failed, State::Succeeded] {
        let (root, mut queue) = queued();
        let mut area = start(&root, &mut queue, 1);
        assert!(matches!(
            area.output_path("other/item"),
            Err(WorkspaceError::InvalidOutputPath)
        ));
        assert!(!area.path().join("other").try_exists().unwrap());
        assert!(matches!(
            area.recovery(&queue),
            Err(ReleaseError::Queue(QueueError::InvalidTransition {
                from: State::Running,
                ..
            }))
        ));
        match state {
            State::Cancelled => queue.cancel(1).unwrap(),
            State::Failed => queue.fail(1).unwrap(),
            _ => queue.succeed(1).unwrap(),
        }
        let path = root.path().join("queue.tsv");
        let before = fs::read(&path).unwrap();
        assert!(area.recovery(&queue).is_err());
        for tree in [
            ProcessCleanup::ProcessesRemaining,
            ProcessCleanup::Unconfirmed,
        ] {
            assert!(matches!(
                area.finish(tree),
                Err(ReleaseError::Observation(_))
            ));
            assert_eq!(fs::read(area.path().join("out/item")).unwrap(), b"abc");
        }
        area.finish(EMPTY).unwrap();
        assert!(!area.path().try_exists().unwrap());
        assert!(matches!(
            area.finish(EMPTY),
            Err(ReleaseError::AlreadyReleased)
        ));
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_eq!(queue.get(1).unwrap().state, state);
    }
}

#[test]
fn exhausted_attempt_can_be_cleaned_without_reopening_the_retry_gate() {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "exhausted").unwrap();
    let path = root.path().join("queue.tsv");
    fs::write(
        &path,
        format!(
            "{}\n1\ta\tfixture\tqueued\t999\n",
            biolab_core::queue::HEADER
        ),
    )
    .unwrap();
    let mut queue = Queue::open(&path).unwrap();
    let mut area = start(&root, &mut queue, 1);
    queue.interrupt(1).unwrap();
    let before = fs::read(&path).unwrap();
    assert!(matches!(
        area.recovery(&queue),
        Err(ReleaseError::Queue(QueueError::TooManyAttempts))
    ));
    area.finish(EMPTY).unwrap();
    assert!(!area.path().try_exists().unwrap());
    assert_eq!(fs::read(path).unwrap(), before);
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(queue.get(1).unwrap().attempts, 1000);
}

#[test]
fn active_or_uncertain_tree_preserves_files_even_when_the_observer_is_dropped() {
    let (root, mut queue, mut area) = interrupted();
    let path = root.path().join("queue.tsv");
    let before = fs::read(&path).unwrap();
    let mut recovery = area.recovery(&queue).unwrap();
    let item = recovery.path().join("out/item");
    assert!(matches!(
        recovery.release(ProcessCleanup::ProcessesRemaining),
        Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
    ));
    assert!(matches!(
        recovery.release(ProcessCleanup::Unconfirmed),
        Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
    ));
    drop(area);
    assert_eq!(fs::read(item).unwrap(), b"abc");
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(path).unwrap(), before);
}

#[test]
fn unwinding_preserves_the_pending_directory_and_its_owner_marker() {
    let (_root, queue, mut area) = interrupted();
    let path = area.path().to_owned();
    let marker = fs::read(path.join(OWNER_MARKER)).unwrap();
    let queue_ref = &queue;
    let unwound = std::panic::catch_unwind(move || {
        let _owned = area.recovery(queue_ref).unwrap();
        panic!("synthetic observer interruption");
    });
    assert!(unwound.is_err());
    assert_eq!(fs::read(path.join(OWNER_MARKER)).unwrap(), marker);
    assert_eq!(fs::read(path.join("out/item")).unwrap(), b"abc");
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
}

#[test]
fn empty_plan_rejects_even_an_empty_directory_but_accepts_the_owner_marker() {
    let (root, mut queue) = queued();
    let job = queue.get(1).unwrap().clone();
    let plan = OutputPlan::new(
        &[],
        Quota {
            max_files: 0,
            max_total_bytes: 0,
            max_entries: 2,
        },
    )
    .unwrap();
    let mut area = queue.start_guarded(&job, root.path(), plan).unwrap();
    let folder = area.path().join("unlisted");
    fs::create_dir(&folder).unwrap();
    queue.interrupt(1).unwrap();
    queue.cancel(2).unwrap();
    let mut recovery = area.recovery(&queue).unwrap();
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
    let (_root, mut queue, mut area) = interrupted();
    let mut recovery = area.recovery(&queue).unwrap();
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
    let (root, mut queue, mut area) = interrupted();
    let mut recovery = area.recovery(&queue).unwrap();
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
    drop(area);
    assert!(path.join(OWNER_MARKER).is_file());
    assert_eq!(fs::read(moved.join("out/item")).unwrap(), b"abc");
    assert_eq!(queue.start_next().unwrap(), None);
}

#[test]
fn linked_file_blocks_disposal_and_preserves_both_names() {
    let (root, queue, mut area) = interrupted();
    let mut recovery = area.recovery(&queue).unwrap();
    let inside = recovery.path().join("out/item");
    let outside = root.path().join("unrelated");
    fs::hard_link(&inside, &outside).unwrap();
    assert!(matches!(
        recovery.release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::ForbiddenEntry))
    ));
    drop(area);
    assert_eq!(fs::read(inside).unwrap(), b"abc");
    assert_eq!(fs::read(outside).unwrap(), b"abc");
}

#[test]
fn guarded_release_rejects_a_copied_marker_and_a_repopulated_destination() {
    let (root, mut queue, mut area) = interrupted();
    let path = area.path().to_owned();
    let marker = path.join(OWNER_MARKER);
    let original = root.path().join("original");
    fs::rename(&marker, &original).unwrap();
    fs::copy(&original, &marker).unwrap();
    assert!(matches!(
        area.recovery(&queue).unwrap().release(EMPTY),
        Err(ReleaseError::Workspace(WorkspaceError::ForbiddenEntry))
    ));
    assert_eq!(fs::read(path.join("out/item")).unwrap(), b"abc");
    fs::remove_file(&marker).unwrap();
    fs::rename(&original, &marker).unwrap();
    let receipt = area.recovery(&queue).unwrap().release(EMPTY).unwrap();
    fs::create_dir(&path).unwrap();
    fs::write(path.join("foreign"), b"keep").unwrap();
    let before = fs::read(root.path().join("queue.tsv")).unwrap();
    assert!(matches!(
        queue.requeue_released(&[&receipt]),
        Err(RecoveryError::CleanupUnconfirmed)
    ));
    assert_eq!(fs::read(path.join("foreign")).unwrap(), b"keep");
    assert_eq!(fs::read(root.path().join("queue.tsv")).unwrap(), before);
    assert_eq!(queue.start_next().unwrap(), None);
}

#[test]
fn released_batch_is_atomic_fifo_and_rejects_replayed_receipts() {
    let (root, mut queue, mut area, mut other_area) = interrupted_pair();
    let first = area.recovery(&queue).unwrap().release(EMPTY).unwrap();
    let second = other_area.recovery(&queue).unwrap().release(EMPTY).unwrap();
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
        Err(RecoveryError::Queue(QueueError::DocumentChanged))
    ));
    assert_eq!(fs::read(&saved).unwrap(), before);
    fs::remove_dir(&path).unwrap();
    fs::rename(saved, &path).unwrap();
    let last = block_publication(&root);
    assert!(matches!(
        queue.requeue_released(&[&second, &first]),
        Err(RecoveryError::Queue(QueueError::Io(_)))
    ));
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(&path).unwrap(), before);
    fs::remove_dir(last).unwrap();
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
    let (root, mut queue, mut area, mut other_area) = interrupted_pair();
    let first = area.recovery(&queue).unwrap().release(EMPTY).unwrap();
    let mut second = other_area.recovery(&queue).unwrap();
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
