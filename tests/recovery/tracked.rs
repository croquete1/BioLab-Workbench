//! Fila com áreas. Os produtores são apenas escritas sintéticas locais.
#[path = "tracked/assessment.rs"]
mod assessment;
#[path = "tracked/changes.rs"]
mod changes;
#[path = "tracked/history.rs"]
mod history;
#[path = "tracked/reconcile.rs"]
mod reconcile;
#[path = "tracked/storage.rs"]
mod storage;

use super::{plan, EMPTY, QUOTA};
use biolab_core::queue::{
    check_tracked_reopening, parse_document, AreaStatus, ProcessCleanup, Queue, QueueError,
    RecoveryError, State, TrackedSnapshot,
};
use biolab_core::recovery::{CustodiedAttempt, ReleaseError};
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, OWNER_MARKER};
use std::fs;
use std::path::PathBuf;

struct Fixture {
    path: PathBuf,
    areas: PathBuf,
    _guard: TaskWorkspace,
}

fn assert_name_collision(result: Result<(), ReleaseError>) {
    assert!(
        matches!(&result, Err(ReleaseError::Queue(QueueError::Io(e))) if e.kind() == std::io::ErrorKind::AlreadyExists),
        "esperava esgotamento dos nomes de publicação, obtive {result:?}"
    );
}

impl Fixture {
    // Colidir com todos os nomes, sem fazer depender esta prova de haver
    // 128 unidades livres para resíduos regulares no saldo da instalação.
    fn candidates(&self) -> impl Iterator<Item = PathBuf> + '_ {
        (0..128).map(|index| {
            self.path
                .with_file_name(format!("queue.tmp-{}-{index}", std::process::id()))
        })
    }

    fn block_publication(&self, sentinel: &[u8]) {
        for (index, path) in self.candidates().enumerate() {
            if index == 0 {
                fs::write(path, sentinel).unwrap();
            } else {
                fs::create_dir(&path).unwrap();
                fs::write(path.join("keep"), sentinel).unwrap();
            }
        }
    }

    fn unblock_publication(&self, sentinel: &[u8]) {
        for (index, path) in self.candidates().enumerate() {
            let item = if index == 0 {
                path.clone()
            } else {
                path.join("keep")
            };
            assert_eq!(fs::read(&item).unwrap(), sentinel);
            fs::remove_file(item).unwrap();
            if index != 0 {
                fs::remove_dir(path).unwrap();
            }
        }
    }

    fn new() -> (Self, Queue) {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "tracked").unwrap();
        let path = root.path().join("queue");
        let areas = root.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let mut queue = Queue::create_tracked(&path, &areas).unwrap();
        assert!(queue.is_tracked());
        queue
            .submit_batch(&[("a", "fixture"), ("b", "fixture"), ("c", "fixture")])
            .unwrap();
        (
            Self {
                path,
                areas,
                _guard: root,
            },
            queue,
        )
    }

    fn pair(&self, queue: &mut Queue) -> [CustodiedAttempt; 2] {
        let requests = queue
            .jobs()
            .iter()
            .take(2)
            .map(|job| (job.clone(), plan()))
            .collect();
        let mut owners = queue.start_custodied_batch(&self.areas, requests).unwrap();
        owners[0].write_output(queue, "out/item", b"one").unwrap();
        owners[1].write_output(queue, "out/item", b"two").unwrap();
        owners.try_into().ok().unwrap()
    }

    fn bytes(&self) -> Vec<u8> {
        fs::read(&self.path).unwrap()
    }

    fn snapshot(&self) -> TrackedSnapshot {
        TrackedSnapshot::parse(&self.bytes()).unwrap()
    }

    fn folders(&self) -> Vec<PathBuf> {
        self.snapshot()
            .inspect_areas(&self.areas)
            .unwrap()
            .areas
            .iter()
            .map(|area| self.areas.join(&area.name))
            .collect()
    }
}

#[test]
fn explicit_format_never_converts_or_overwrites_an_existing_queue() {
    let (fixture, queue) = Fixture::new();
    let before = fixture.bytes();
    #[cfg(unix)]
    {
        use std::os::unix::fs::{symlink, PermissionsExt};
        assert_eq!(
            fs::metadata(&fixture.path).unwrap().permissions().mode() & 0o077,
            0
        );
        let link = fixture.path.with_extension("alias");
        symlink(&fixture.areas, &link).unwrap();
        let other = fixture.path.with_extension("other");
        for alias in [link.clone(), link.join(""), link.join(".")] {
            assert!(Queue::create_tracked(&other, &alias).is_err());
            assert!(fixture.snapshot().inspect_areas(&alias).is_err());
            assert!(!other.exists());
        }
        fs::remove_file(link).unwrap();
    }
    assert!(parse_document(&before).is_err());
    assert!(matches!(
        Queue::open_tracked(&fixture.path),
        Err(QueueError::Locked)
    ));
    assert!(matches!(
        Queue::open(&fixture.path),
        Err(QueueError::Locked)
    ));
    drop(queue);
    assert!(Queue::open(&fixture.path).is_err());
    assert!(Queue::create_tracked(&fixture.path, &fixture.areas).is_err());
    assert_eq!(before, fixture.bytes());
    let legacy = fixture.path.with_extension("tsv");
    assert!(Queue::open_tracked(&legacy).is_err());
    assert!(!legacy.exists());
    let mut queue = Queue::open(&legacy).unwrap();
    queue.submit("legacy", "fixture").unwrap();
    drop(queue);
    let bytes = fs::read(&legacy).unwrap();
    assert!(Queue::open_tracked(&legacy).is_err());
    assert!(Queue::create_tracked(&legacy, &fixture.areas).is_err());
    assert_eq!(fs::read(&legacy).unwrap(), bytes);
    fs::hard_link(&fixture.path, fixture.path.with_extension("link")).unwrap();
    assert!(Queue::open_tracked(&fixture.path).is_err());
    assert_eq!(before, fixture.bytes());
}

#[test]
fn start_checks_the_entire_prefix_and_rolls_back_unpublished_areas() {
    let (fixture, mut queue) = Fixture::new();
    let before = fixture.bytes();
    let [a, b, c] = queue.jobs() else { panic!() };
    let (a, b, c) = (a.clone(), b.clone(), c.clone());
    let other = fixture.path.parent().unwrap();
    assert!(queue.start_custodied(&a, other, plan()).is_err());
    assert!(matches!(
        queue.start_guarded(&a, &fixture.areas, plan()),
        Err(ReleaseError::Queue(QueueError::CustodyRequired))
    ));
    assert!(matches!(
        queue.start_batch(3),
        Err(QueueError::CustodyRequired)
    ));
    assert!(matches!(
        queue.start_next(),
        Err(QueueError::CustodyRequired)
    ));
    for second in [a.clone(), c] {
        assert!(matches!(
            queue
                .start_custodied_batch(&fixture.areas, vec![(a.clone(), plan()), (second, plan())]),
            Err(ReleaseError::NotCurrentHead)
        ));
    }
    let impossible = OutputPlan::new(
        &[],
        Quota {
            max_entries: 0,
            ..QUOTA
        },
    )
    .unwrap();
    assert!(matches!(
        queue.start_custodied_batch(
            &fixture.areas,
            vec![(a.clone(), plan()), (b.clone(), impossible)]
        ),
        Err(ReleaseError::Workspace(_))
    ));
    assert_eq!(fixture.bytes(), before);
    let moved = fixture.path.with_extension("saved");
    fs::rename(&fixture.path, &moved).unwrap();
    fs::create_dir(&fixture.path).unwrap();
    assert!(queue
        .start_custodied_batch(&fixture.areas, vec![(a, plan()), (b, plan())])
        .is_err());
    assert!(fs::read_dir(&fixture.areas).unwrap().next().is_none());
    assert!(queue.jobs().iter().all(|job| job.attempts == 0));
    fs::remove_dir(&fixture.path).unwrap();
    fs::rename(moved, &fixture.path).unwrap();
    assert_eq!(fixture.bytes(), before);
    let _owners = fixture.pair(&mut queue);
    assert_eq!(fixture.snapshot().binding_count(), 2);
    assert_eq!(fixture.snapshot().jobs(), queue.jobs());
}

#[test]
fn surviving_guards_recover_fifo_and_remove_only_the_released_bindings() {
    let (fixture, mut queue) = Fixture::new();
    let [mut a, mut b] = fixture.pair(&mut queue);
    assert_eq!(queue.submit("a", "fixture").unwrap(), 1);
    let next = queue.get(3).unwrap().clone();
    let mut c = queue
        .start_custodied(&next, &fixture.areas, plan())
        .unwrap();
    let before = fixture.bytes();
    drop(queue);
    let mut queue = Queue::open_tracked(&fixture.path).unwrap();
    let after = fixture.bytes();
    let pair = [before.as_slice(), b"===\n", &after].concat();
    assert_eq!(
        check_tracked_reopening(&pair)
            .unwrap()
            .unwrap()
            .running_to_interrupted,
        3
    );
    assert_eq!(
        queue
            .inspect_areas(&fixture.areas)
            .unwrap()
            .matching_metadata,
        3
    );
    assert!(matches!(queue.requeue(1), Err(QueueError::CustodyRequired)));
    assert!(matches!(
        queue.requeue_batch(&[2, 1]),
        Err(QueueError::CustodyRequired)
    ));
    let capture = queue.interrupted_attempt(1, 1, "fixture").unwrap();
    assert!(matches!(
        queue.requeue_observed(&[(&capture, EMPTY)]),
        Err(RecoveryError::Queue(QueueError::CustodyRequired))
    ));
    for tree in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        let batch = vec![
            (a.recovery(&queue).unwrap(), EMPTY),
            (b.recovery(&queue).unwrap(), tree),
        ];
        assert!(queue.recover_custodied(batch).is_err());
        assert_eq!(fixture.bytes(), after);
        assert_eq!(
            queue
                .inspect_areas(&fixture.areas)
                .unwrap()
                .matching_metadata,
            3
        );
    }
    let batch = vec![
        (b.recovery(&queue).unwrap(), EMPTY),
        (a.recovery(&queue).unwrap(), EMPTY),
    ];
    queue.recover_custodied(batch).unwrap();
    let snapshot = fixture.snapshot();
    assert_eq!(snapshot.binding_count(), 1);
    assert_eq!(
        snapshot.inspect_areas(&fixture.areas).unwrap().areas[0]
            .attempt
            .as_ref()
            .unwrap()
            .job_id,
        3
    );
    assert!(a.recovery(&queue).is_err());
    assert!(matches!(
        c.recovery(&queue).unwrap().release(EMPTY),
        Err(ReleaseError::Queue(QueueError::CustodyRequired))
    ));
    let receipt = queue
        .release_custodied(c.recovery(&queue).unwrap(), EMPTY)
        .unwrap();
    queue.requeue_released(&[&receipt]).unwrap();
    assert!(queue.requeue_released(&[&receipt]).is_err());
    assert_eq!(fixture.snapshot().binding_count(), 0);
    let _next = fixture.pair(&mut queue);
    assert_eq!(queue.get(1).unwrap().attempts, 2);
    assert_eq!(queue.get(2).unwrap().attempts, 2);
    assert_eq!(queue.get(3).unwrap().state, State::Queued);
    assert_eq!(fixture.snapshot().binding_count(), 2);
}

#[test]
fn reviewed_cancellation_rejects_stale_or_mixed_selections_and_preserves_every_area() {
    let (fixture, mut queue) = Fixture::new();
    let owners = fixture.pair(&mut queue);
    let running = fixture.snapshot();
    drop(owners);
    let third = queue.get(3).unwrap().clone();
    let before_loss = fixture.bytes();
    let denied = queue
        .start_retaining_custody(&fixture.areas, vec![(third.clone(), plan())])
        .err()
        .unwrap();
    assert!(matches!(
        denied.cause(),
        ReleaseError::Queue(QueueError::CustodyRequired)
    ));
    assert_eq!(denied.retained_count(), 0);
    assert_eq!(fixture.bytes(), before_loss);
    assert_eq!(fixture.folders().len(), 2);
    drop(queue);
    let mut queue = Queue::open_tracked(&fixture.path).unwrap();
    let snapshot = fixture.snapshot();
    let before = fixture.bytes();
    assert!(matches!(queue.cancel(1), Err(QueueError::SnapshotRequired)));
    assert!(matches!(
        queue.cancel_batch(&[3, 2]),
        Err(QueueError::SnapshotRequired)
    ));
    assert!(queue.cancel_reviewed(&running, &[1]).is_err());
    for ids in [&[1, 3], &[1, 4], &[1, 1]] {
        assert!(queue.cancel_reviewed(&snapshot, ids).is_err());
        assert_eq!(fixture.bytes(), before);
    }
    queue.cancel_reviewed(&snapshot, &[2]).unwrap();
    assert!(matches!(
        queue.cancel_reviewed(&snapshot, &[1]),
        Err(QueueError::BindingMismatch)
    ));
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    let current = fixture.snapshot();
    queue.cancel_reviewed(&current, &[1]).unwrap();
    let cancelled = fixture.bytes();
    assert!(matches!(
        queue.start_custodied(&third, &fixture.areas, plan()),
        Err(ReleaseError::Queue(QueueError::CustodyRequired))
    ));
    assert_eq!(fixture.bytes(), cancelled);
    assert_eq!(queue.get(3).unwrap().attempts, 0);
    drop(queue);
    let queue = Queue::open_tracked(&fixture.path).unwrap();
    let report = queue.inspect_areas(&fixture.areas).unwrap();
    assert_eq!(
        (
            report.pending_terminal,
            report.matching_metadata,
            report.unassigned
        ),
        (2, 2, 0)
    );
    for (folder, data) in fixture.folders().iter().zip([b"one", b"two"]) {
        assert_eq!(fs::read(folder.join("out/item")).unwrap(), data);
    }
}

#[test]
fn terminal_cleanup_preflights_every_member_and_retries_after_failed_publication() {
    let (fixture, mut queue) = Fixture::new();
    let [mut a, mut b] = fixture.pair(&mut queue);
    queue.succeed(1).unwrap();
    assert!(matches!(
        b.terminal(&queue),
        Err(ReleaseError::DifferentJob)
    ));
    queue.cancel(2).unwrap();
    let old = b.terminal(&queue).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&fixture.path).unwrap();
    let new = a.terminal(&queue).unwrap();
    assert!(matches!(
        queue.finish_custodied(vec![(new, EMPTY), (old, EMPTY)]),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    let before = fixture.bytes();
    let paths = fixture.folders();
    let extra = paths[1].join("late");
    fs::write(&extra, b"x").unwrap();
    assert!(queue
        .finish_custodied(vec![
            (a.terminal(&queue).unwrap(), EMPTY),
            (b.terminal(&queue).unwrap(), EMPTY)
        ])
        .is_err());
    fs::remove_file(extra).unwrap();
    assert!(queue
        .finish_custodied(vec![
            (a.terminal(&queue).unwrap(), EMPTY),
            (b.terminal(&queue).unwrap(), ProcessCleanup::Unconfirmed)
        ])
        .is_err());
    assert_eq!(fixture.bytes(), before);
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    fixture.block_publication(b"reserved");
    let result = queue.finish_custodied(vec![
        (a.terminal(&queue).unwrap(), EMPTY),
        (b.terminal(&queue).unwrap(), EMPTY),
    ]);
    assert_name_collision(result);
    assert!(paths.iter().all(|path| !path.exists()));
    fixture.unblock_publication(b"reserved");
    assert_eq!(fixture.bytes(), before);
    drop(queue);
    let mut queue = Queue::open_tracked(&fixture.path).unwrap();
    assert!(queue
        .inspect_areas(&fixture.areas)
        .unwrap()
        .areas
        .iter()
        .all(|area| area.status == AreaStatus::AreaNotSeen));
    queue
        .finish_custodied(vec![
            (b.terminal(&queue).unwrap(), EMPTY),
            (a.terminal(&queue).unwrap(), EMPTY),
        ])
        .unwrap();
    assert_eq!(fixture.snapshot().binding_count(), 0);
    assert_eq!(queue.get(1).unwrap().state, State::Succeeded);
    assert_eq!(queue.get(2).unwrap().state, State::Cancelled);
    assert!(b.terminal(&queue).is_err());
}

#[test]
fn copied_marker_missing_area_and_wrong_root_are_never_confirmations() {
    let (fixture, mut queue) = Fixture::new();
    let [mut a, mut b] = fixture.pair(&mut queue);
    queue.interrupt_batch(&[1, 2]).unwrap();
    let before = fixture.bytes();
    let folders = fixture.folders();
    let marker = folders[0].join(OWNER_MARKER);
    let saved = fixture.path.with_extension("saved");
    fs::rename(&marker, &saved).unwrap();
    let inspect = || fixture.snapshot().inspect_areas(&fixture.areas).unwrap();
    assert_eq!(inspect().areas[0].status, AreaStatus::MarkerMissing);
    fs::hard_link(&saved, &marker).unwrap();
    assert_eq!(inspect().areas[0].status, AreaStatus::UnsafeOrChanged);
    fs::remove_file(&marker).unwrap();
    fs::copy(&saved, &marker).unwrap();
    assert_eq!(inspect().areas[0].status, AreaStatus::MetadataChanged);
    let batch = vec![
        (b.recovery(&queue).unwrap(), EMPTY),
        (a.recovery(&queue).unwrap(), EMPTY),
    ];
    assert!(queue.recover_custodied(batch).is_err());
    let renamed = fixture.areas.join("attempt-1-2-3");
    fs::rename(&folders[1], &renamed).unwrap();
    let review = inspect();
    assert_eq!(review.areas[1].status, AreaStatus::AreaNotSeen);
    assert_eq!(review.areas[2].status, AreaStatus::Unassigned);
    assert_eq!(review.unassigned, 1);
    assert_eq!(fs::read(renamed.join("out/item")).unwrap(), b"two");
    let other = fixture.path.with_extension("other");
    fs::rename(&fixture.areas, &other).unwrap();
    fs::create_dir(&fixture.areas).unwrap();
    assert!(queue.inspect_areas(&fixture.areas).is_err());
    assert_eq!(fixture.bytes(), before);
}

#[test]
fn partial_output_is_only_discarded_after_terminal_state_and_observation() {
    let (fixture, mut queue) = Fixture::new();
    let job = queue.get(1).unwrap().clone();
    let mut owner = queue.start_custodied(&job, &fixture.areas, plan()).unwrap();
    let mut writer = owner.begin_output(&queue, "out/item", 3).unwrap();
    writer.append(&queue, b"x").unwrap();
    drop(writer);
    assert!(matches!(
        owner.finish(EMPTY),
        Err(ReleaseError::Queue(QueueError::CustodyRequired))
    ));
    drop(queue);
    let mut queue = Queue::open_tracked(&fixture.path).unwrap();
    assert!(owner.recovery(&queue).is_err());
    assert!(owner.terminal(&queue).is_err());
    queue.cancel_reviewed(&fixture.snapshot(), &[1]).unwrap();
    assert!(queue
        .finish_custodied(vec![(
            owner.terminal(&queue).unwrap(),
            ProcessCleanup::ProcessesRemaining
        )])
        .is_err());
    assert_eq!(
        fs::read(fixture.folders()[0].join("out/item")).unwrap(),
        b"x"
    );
    queue
        .finish_custodied(vec![(owner.terminal(&queue).unwrap(), EMPTY)])
        .unwrap();
    assert_eq!(fixture.snapshot().binding_count(), 0);
    assert!(fs::read_dir(fixture.areas).unwrap().next().is_none());
}

#[test]
fn replacing_or_editing_the_open_document_preserves_the_file_and_every_output() {
    let (fixture, mut queue) = Fixture::new();
    let [mut a, mut b] = fixture.pair(&mut queue);
    queue.interrupt(1).unwrap();
    queue.succeed(2).unwrap();
    let expected = fixture.bytes();
    let items = fixture.folders();
    let saved = fixture.path.with_extension("other");
    let reviewed = fixture.snapshot();
    let reject = |queue: &mut Queue, a: &mut CustodiedAttempt, b: &mut CustodiedAttempt| {
        let before = fixture.bytes();
        assert!(queue.inspect_areas(&fixture.areas).is_err());
        assert!(matches!(
            queue.cancel_reviewed(&reviewed, &[1]),
            Err(QueueError::DocumentChanged)
        ));
        let pending = a.recovery(queue).unwrap();
        assert!(matches!(
            queue.release_custodied(pending, EMPTY),
            Err(ReleaseError::Queue(QueueError::DocumentChanged))
        ));
        let pending = a.recovery(queue).unwrap();
        assert!(matches!(
            queue.recover_custodied(vec![(pending, EMPTY)]),
            Err(ReleaseError::Queue(QueueError::DocumentChanged))
        ));
        assert!(matches!(
            queue.finish_custodied(vec![(b.terminal(queue).unwrap(), EMPTY)]),
            Err(ReleaseError::Queue(QueueError::DocumentChanged))
        ));
        assert_eq!(fs::read(items[0].join("out/item")).unwrap(), b"one");
        assert_eq!(fs::read(items[1].join("out/item")).unwrap(), b"two");
        assert_eq!(fixture.bytes(), before);
        assert_eq!(queue.jobs(), reviewed.jobs());
    };
    fs::rename(&fixture.path, &saved).unwrap();
    fs::write(&fixture.path, &expected).unwrap();
    reject(&mut queue, &mut a, &mut b);
    fs::remove_file(&fixture.path).unwrap();
    fs::rename(&saved, &fixture.path).unwrap();
    let other = String::from_utf8(expected.clone())
        .unwrap()
        .replace("\ta\tfixture", "\tz\tfixture");
    assert_ne!(other.as_bytes(), expected);
    fs::write(&fixture.path, other).unwrap();
    reject(&mut queue, &mut a, &mut b);
    fs::write(&fixture.path, &expected).unwrap();
    fs::hard_link(&fixture.path, &saved).unwrap();
    reject(&mut queue, &mut a, &mut b);
    fs::remove_file(&saved).unwrap();
    queue
        .finish_custodied(vec![(b.terminal(&queue).unwrap(), EMPTY)])
        .unwrap();
    let pending = a.recovery(&queue).unwrap();
    queue.recover_custodied(vec![(pending, EMPTY)]).unwrap();
    assert_eq!(fixture.snapshot().binding_count(), 0);
}

#[test]
fn surviving_owners_reject_valid_documents_with_swapped_areas_and_other_openings() {
    let (fixture, mut queue) = Fixture::new();
    let [mut a, mut b] = fixture.pair(&mut queue);
    queue.interrupt_batch(&[1, 2]).unwrap();
    let old = a.recovery(&queue).unwrap();
    let paths = fixture.folders();
    let expected = String::from_utf8(fixture.bytes()).unwrap();
    drop(queue);
    let (header, bindings) = expected.split_once("---\n").unwrap();
    let mut rows = bindings
        .lines()
        .map(|line| line.split_once('\t').unwrap().1);
    let (first, second) = (rows.next().unwrap(), rows.next().unwrap());
    let swapped = format!("{header}---\n1\t{second}\n2\t{first}\n");
    fs::write(&fixture.path, &swapped).unwrap();
    let queue = Queue::open_tracked(&fixture.path).unwrap();
    // Cada nome e cada identidade existem. Só a associação à tentativa mudou.
    assert_eq!(
        queue
            .inspect_areas(&fixture.areas)
            .unwrap()
            .matching_metadata,
        2
    );
    assert!(matches!(
        queue.release_custodied(old, EMPTY),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    assert!(matches!(
        a.recovery(&queue),
        Err(ReleaseError::Queue(QueueError::BindingMismatch))
    ));
    assert!(matches!(
        b.recovery(&queue),
        Err(ReleaseError::Queue(QueueError::BindingMismatch))
    ));
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
    assert_eq!(fixture.bytes(), swapped.as_bytes());
}

#[test]
fn tracked_cancellation_after_capture_cannot_release_an_interrupted_area() {
    let (fixture, mut queue) = Fixture::new();
    let [mut a, mut b] = fixture.pair(&mut queue);
    queue.interrupt_batch(&[1, 2]).unwrap();
    let snapshot = fixture.snapshot();
    let pending = a.recovery(&queue).unwrap();
    queue.cancel_reviewed(&snapshot, &[1]).unwrap();
    assert!(queue.release_custodied(pending, EMPTY).is_err());
    let paths = fixture.folders();
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    let receipt = queue
        .release_custodied(b.recovery(&queue).unwrap(), EMPTY)
        .unwrap();
    queue.cancel_reviewed(&fixture.snapshot(), &[2]).unwrap();
    assert!(queue.requeue_released(&[&receipt]).is_err());
    assert_eq!(fixture.snapshot().binding_count(), 2);
    queue
        .finish_custodied(vec![
            (b.terminal(&queue).unwrap(), EMPTY),
            (a.terminal(&queue).unwrap(), EMPTY),
        ])
        .unwrap();
    assert_eq!(fixture.snapshot().binding_count(), 0);
    assert!(paths.iter().all(|path| !path.exists()));
}

#[test]
fn full_prefix_cannot_make_a_shared_root_uninspectable() {
    use biolab_core::workspace::{WorkspaceError, MAX_WORKSPACE_SCAN_ENTRIES};
    let (fixture, mut queue) = Fixture::new();
    let n = MAX_WORKSPACE_SCAN_ENTRIES - queue.jobs().len();
    let keys = (0..n).map(|i| format!("k-{i}")).collect::<Vec<_>>();
    let batch = keys
        .iter()
        .map(|key| (key.as_str(), "fixture"))
        .collect::<Vec<_>>();
    queue.submit_batch(&batch).unwrap();
    let foreign = fixture.areas.join("preserve");
    fs::write(&foreign, b"foreign").unwrap();
    let before = fixture.bytes();
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), plan()))
        .collect();
    assert!(matches!(
        queue.start_custodied_batch(&fixture.areas, requests),
        Err(ReleaseError::Workspace(WorkspaceError::TooManyEntries))
    ));
    assert_eq!(fixture.bytes(), before);
    assert_eq!(fs::read(foreign).unwrap(), b"foreign");
    assert_eq!(fs::read_dir(&fixture.areas).unwrap().count(), 1);
    let next = queue.get(1).unwrap().clone();
    let _owner = queue
        .start_custodied(&next, &fixture.areas, plan())
        .unwrap();
    let review = queue.inspect_areas(&fixture.areas).unwrap();
    assert_eq!(
        (review.unclassified_entries, review.matching_metadata),
        (1, 1)
    );
}
