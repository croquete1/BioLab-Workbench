//! Apenas a fixture exterior inspeciona a pasta dentro da raiz descartável.

use super::{plan, queued, EMPTY, QUOTA};
use biolab_core::queue::{ProcessCleanup, Queue, QueueError, RecoveryError, State};
use biolab_core::recovery::{CustodiedAttempt, ReleaseError};
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, WorkspaceError, OWNER_MARKER};
use std::fs;
use std::path::PathBuf;

pub(super) fn setup(plan: OutputPlan) -> (TaskWorkspace, Queue, CustodiedAttempt, PathBuf) {
    let (root, mut queue) = queued();
    let job = queue.get(1).unwrap().clone();
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let guard = queue.start_custodied(&job, &areas, plan).unwrap();
    let mut entries = fs::read_dir(areas).unwrap();
    let area = entries.next().unwrap().unwrap().path();
    assert!(entries.next().is_none());
    assert!(area.join(OWNER_MARKER).is_file());
    (root, queue, guard, area)
}

fn declared(quota: Quota) -> OutputPlan {
    OutputPlan::new(&["a/b/c/one", "a/b/c/two", "d/three"], quota).unwrap()
}

#[test]
fn custodied_prepare_fails_before_queue_commit_or_delivery() {
    let (root, mut queue) = queued();
    let job = queue.get(1).unwrap().clone();
    let last = queue.get(2).unwrap().clone();
    let path = root.path().join("queue.tsv");
    let before = fs::read(&path).unwrap();
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    assert!(matches!(
        queue.start_custodied(&last, &areas, plan()),
        Err(ReleaseError::NotCurrentHead)
    ));
    assert!(matches!(
        queue.start_custodied(
            &job,
            &areas,
            declared(Quota {
                max_entries: 0,
                ..QUOTA
            })
        ),
        Err(ReleaseError::Workspace(WorkspaceError::TooManyEntries))
    ));
    let saved = root.path().join("saved");
    fs::rename(&path, &saved).unwrap();
    fs::create_dir(&path).unwrap();
    assert!(matches!(
        queue.start_custodied(&job, &areas, plan()),
        Err(ReleaseError::Queue(QueueError::DocumentChanged))
    ));
    assert!(fs::read_dir(&areas).unwrap().next().is_none());
    assert_eq!(fs::read(&saved).unwrap(), before);
    assert_eq!(queue.get(1), Some(&job));
    fs::remove_dir(&path).unwrap();
    fs::rename(&saved, &path).unwrap();
    let last = super::block_publication(&root);
    assert!(matches!(
        queue.start_custodied(&job, &areas, plan()),
        Err(ReleaseError::Queue(QueueError::Io(_)))
    ));
    assert!(fs::read_dir(&areas).unwrap().next().is_none());
    assert_eq!(fs::read(&path).unwrap(), before);
    fs::remove_dir(last).unwrap();
    let mut owner = queue.start_custodied(&job, &areas, plan()).unwrap();
    assert_eq!(queue.get(1).unwrap().attempts, 1);
    queue.cancel(1).unwrap();
    owner.finish(EMPTY).unwrap();
}

#[test]
fn writes_count_each_shared_directory_once_and_never_overwrite() {
    let budget = Quota {
        max_files: 2,
        max_total_bytes: 3,
        max_entries: 6,
    };
    let (_root, mut queue, mut owner, area) = setup(declared(budget));
    let output = owner.write_output(&queue, "a/b/c/one", b"abc").unwrap();
    assert_eq!(output.relative, "a/b/c/one");
    assert_eq!(output.bytes, 3);
    assert!(matches!(
        owner.write_output(&queue, "a/b/c/one", b""),
        Err(ReleaseError::Workspace(WorkspaceError::OutputExists))
    ));
    assert!(matches!(
        owner.write_output(&queue, "a/b/c/two", b"x"),
        Err(ReleaseError::Workspace(WorkspaceError::QuotaExceeded))
    ));
    assert!(!area.join("a/b/c/two").try_exists().unwrap());
    assert_eq!(
        owner.write_output(&queue, "a/b/c/two", b"").unwrap().bytes,
        0
    );
    assert!(matches!(
        owner.write_output(&queue, "d/three", b""),
        Err(ReleaseError::Workspace(WorkspaceError::TooManyFiles))
    ));
    assert!(!area.join("d").try_exists().unwrap());
    assert_eq!(fs::read(area.join("a/b/c/one")).unwrap(), b"abc");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        for path in ["a", "a/b", "a/b/c", "a/b/c/one", "a/b/c/two"] {
            assert_eq!(
                fs::metadata(area.join(path)).unwrap().permissions().mode() & 0o077,
                0
            );
        }
    }
    queue.interrupt(1).unwrap();
    let receipt = owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
    assert!(!area.try_exists().unwrap());
    queue.requeue_released(&[&receipt]).unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2), (2, 1)]);
}

#[test]
fn quotas_and_invalid_names_leave_no_prefix_on_disk() {
    for budget in [
        Quota {
            max_entries: 4,
            ..QUOTA
        },
        Quota {
            max_entries: 5,
            max_files: 0,
            ..QUOTA
        },
        Quota {
            max_entries: 5,
            max_total_bytes: 0,
            ..QUOTA
        },
    ] {
        let (_root, mut queue, mut owner, area) = setup(declared(budget));
        for name in [
            "",
            "../outside",
            "a/b",
            "a/b/c",
            "a/b/c/One",
            "a//b/c/one",
            "a\\b\\c\\one",
            "a/b/c/one.",
            "nul",
            "a/b/c/one:stream",
            OWNER_MARKER,
            &"a".repeat(500),
        ] {
            assert!(matches!(
                owner.write_output(&queue, name, b"x"),
                Err(ReleaseError::Workspace(WorkspaceError::InvalidOutputPath))
            ));
        }
        let result = owner.write_output(&queue, "a/b/c/one", b"x");
        let Err(ReleaseError::Workspace(error)) = result else {
            panic!("quota ignorada")
        };
        match budget {
            Quota { max_files: 0, .. } => assert!(matches!(error, WorkspaceError::TooManyFiles)),
            Quota {
                max_total_bytes: 0, ..
            } => assert!(matches!(error, WorkspaceError::QuotaExceeded)),
            _ => assert!(matches!(error, WorkspaceError::TooManyEntries)),
        }
        assert_eq!(fs::read_dir(&area).unwrap().count(), 1);
        assert!(area.join(OWNER_MARKER).is_file());
        queue.cancel(1).unwrap();
        owner.finish(EMPTY).unwrap();
        assert!(!area.try_exists().unwrap());
    }
}

#[test]
fn writes_are_bound_to_the_running_job_and_its_original_opening() {
    let (root, mut queue, mut owner, area) = setup(plan());
    let (_other_root, mut other) = queued();
    assert_eq!(other.start_next().unwrap(), Some(1));
    assert!(matches!(
        owner.write_output(&other, "out/item", b"x"),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    queue.interrupt(1).unwrap();
    assert!(matches!(
        owner.write_output(&queue, "out/item", b"x"),
        Err(ReleaseError::Queue(QueueError::InvalidTransition { .. }))
    ));
    // Simular retoma pela API administrativa anterior e tentar reutilizar a guarda.
    queue.requeue(1).unwrap();
    assert_eq!(queue.start_batch(1).unwrap(), [(1, 2)]);
    assert!(matches!(
        owner.write_output(&queue, "out/item", b"x"),
        Err(ReleaseError::Queue(QueueError::StaleAttempt { .. }))
    ));
    drop(queue);
    let queue = Queue::open(&root.path().join("queue.tsv")).unwrap();
    assert!(matches!(
        owner.write_output(&queue, "out/item", b"x"),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    assert!(!area.join("out").try_exists().unwrap());
    assert!(owner.recovery(&queue).is_err());
    owner.finish(EMPTY).unwrap();
    assert_eq!(queue.get(1).unwrap().attempts, 2);
}

#[test]
fn cancelled_or_terminal_attempt_never_receives_another_output_or_receipt() {
    for end in [Queue::cancel, Queue::fail, Queue::succeed] {
        let (_root, mut queue, mut owner, area) = setup(plan());
        end(&mut queue, 1).unwrap();
        let state = queue.get(1).unwrap().state;
        assert!(state.is_terminal());
        assert!(owner.write_output(&queue, "out/item", b"x").is_err());
        assert!(!area.join("out").try_exists().unwrap());
        for observation in [
            ProcessCleanup::ProcessesRemaining,
            ProcessCleanup::Unconfirmed,
        ] {
            assert!(matches!(
                owner.finish(observation),
                Err(ReleaseError::Observation(_))
            ));
            assert!(area.join(OWNER_MARKER).is_file());
        }
        owner.finish(EMPTY).unwrap();
        assert!(!area.try_exists().unwrap());
        assert!(owner.recovery(&queue).is_err());
        assert!(matches!(
            owner.finish(EMPTY),
            Err(ReleaseError::AlreadyReleased)
        ));
        assert_eq!(queue.get(1).unwrap().state, state);
    }
}

#[test]
fn declared_but_unowned_entries_never_become_part_of_the_inventory() {
    for entry in [
        "a",
        "d/three",
        "outside",
        "marker",
        "hard-link",
        "parent",
        "same-size",
        "growth",
        #[cfg(unix)]
        "dangling-link",
    ] {
        let (root, mut queue, mut owner, area) = setup(declared(Quota {
            max_entries: 10,
            max_files: 3,
            max_total_bytes: 12,
        }));
        let original = area.join("a/b/c/one");
        if entry != "a" {
            owner.write_output(&queue, "a/b/c/one", b"abc").unwrap();
        }
        let saved = root.path().join("saved");
        match entry {
            "a" => fs::create_dir(area.join("a")).unwrap(),
            "d/three" => {
                fs::create_dir(area.join("d")).unwrap();
                fs::write(area.join("d/three"), b"new").unwrap();
            }
            "outside" => fs::write(area.join("outside"), b"x").unwrap(),
            "marker" => {
                let marker = area.join(OWNER_MARKER);
                fs::rename(&marker, &saved).unwrap();
                fs::copy(&saved, &marker).unwrap();
            }
            "hard-link" => fs::hard_link(&original, &saved).unwrap(),
            "parent" => {
                let parent = area.join("a/b/c");
                fs::rename(&parent, &saved).unwrap();
                fs::create_dir(&parent).unwrap();
                fs::rename(saved.join("one"), &original).unwrap();
            }
            "same-size" => {
                fs::rename(&original, &saved).unwrap();
                fs::write(&original, b"new").unwrap();
            }
            "growth" => fs::write(&original, b"abcd").unwrap(),
            #[cfg(unix)]
            "dangling-link" => {
                std::os::unix::fs::symlink(&saved, area.join("a/b/c/two")).unwrap();
            }
            _ => unreachable!(),
        }
        let preserved = fs::read(&original).ok();
        assert!(
            owner.write_output(&queue, "a/b/c/two", b"y").is_err(),
            "{entry}"
        );
        assert!(!area.join("a/b/c/two").try_exists().unwrap());
        queue.interrupt(1).unwrap();
        assert!(
            owner.recovery(&queue).unwrap().release(EMPTY).is_err(),
            "{entry}"
        );
        assert!(owner.finish(EMPTY).is_err());
        assert!(area.join(OWNER_MARKER).is_file());
        assert_eq!(fs::read(&original).ok(), preserved);
        #[cfg(unix)]
        if entry == "dangling-link" {
            assert!(fs::symlink_metadata(area.join("a/b/c/two"))
                .unwrap()
                .is_symlink());
            assert!(!saved.try_exists().unwrap());
        }
        assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    }
}

#[test]
fn second_opening_requires_a_fresh_observation_after_physical_removal() {
    let (root, mut queue, mut owner, area) = setup(plan());
    let path = root.path().join("queue.tsv");
    owner.write_output(&queue, "out/item", b"abc").unwrap();
    queue.interrupt(1).unwrap();
    let receipt = owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
    assert!(!area.try_exists().unwrap());
    let before = fs::read(&path).unwrap();
    drop(queue);
    let mut queue = Queue::open(&path).unwrap();
    assert!(matches!(
        queue.requeue_released(&[&receipt]),
        Err(RecoveryError::DifferentOpening)
    ));
    for state in [
        ProcessCleanup::Unconfirmed,
        ProcessCleanup::ProcessesRemaining,
    ] {
        assert!(matches!(
            owner.recovery(&queue).unwrap().release(state),
            Err(ReleaseError::Observation(_))
        ));
    }
    let fresh = owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
    assert_eq!(fs::read(&path).unwrap(), before);
    queue.requeue_released(&[&fresh]).unwrap();
    assert_eq!(queue.start_batch(1).unwrap(), [(1, 2)]);
    queue.interrupt(1).unwrap();
    assert!(matches!(
        owner.recovery(&queue),
        Err(ReleaseError::Queue(QueueError::StaleAttempt { .. }))
    ));
    assert!(!area.try_exists().unwrap());
}

#[test]
fn replaced_or_missing_parent_revokes_the_release_across_openings() {
    for replacement in ["parent", "missing", "directory", "file"] {
        let (root, mut queue, mut owner, area) = setup(plan());
        let parent = area.parent().unwrap();
        let saved = root.path().join("saved");
        owner.write_output(&queue, "out/item", b"abc").unwrap();
        queue.interrupt(1).unwrap();
        let receipt = owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
        match replacement {
            "parent" | "missing" => {
                fs::rename(parent, &saved).unwrap();
                if replacement == "parent" {
                    fs::create_dir(parent).unwrap();
                }
            }
            "directory" => fs::create_dir(&area).unwrap(),
            "file" => fs::write(&area, b"keep").unwrap(),
            _ => unreachable!(),
        }
        let path = root.path().join("queue.tsv");
        let before = fs::read(&path).unwrap();
        assert!(matches!(
            queue.requeue_released(&[&receipt]),
            Err(RecoveryError::CleanupUnconfirmed)
        ));
        match replacement {
            "parent" | "missing" => {
                if replacement == "parent" {
                    fs::remove_dir(parent).unwrap();
                }
                fs::rename(&saved, parent).unwrap();
            }
            "directory" => fs::remove_dir(&area).unwrap(),
            "file" => {
                assert_eq!(fs::read(&area).unwrap(), b"keep");
                fs::remove_file(&area).unwrap();
            }
            _ => unreachable!(),
        }
        assert!(matches!(
            queue.requeue_released(&[&receipt]),
            Err(RecoveryError::CleanupUnconfirmed)
        ));
        drop(queue);
        let queue = Queue::open(&path).unwrap();
        assert!(owner.recovery(&queue).unwrap().release(EMPTY).is_err());
        assert_eq!(fs::read(&path).unwrap(), before);
    }
}

#[test]
fn cancellation_and_foreign_paths_block_a_batch_after_renewal() {
    for cancel in [true, false] {
        let (root, mut queue, mut owner, area) = setup(plan());
        let second = queue.get(2).unwrap().clone();
        let mut other = queue.start_custodied(&second, root.path(), plan()).unwrap();
        owner.write_output(&queue, "out/item", b"one").unwrap();
        other.write_output(&queue, "out/item", b"two").unwrap();
        queue.interrupt_batch(&[1, 2]).unwrap();
        owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
        other.recovery(&queue).unwrap().release(EMPTY).unwrap();
        drop(queue);
        let path = root.path().join("queue.tsv");
        let mut queue = Queue::open(&path).unwrap();
        let first = owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
        let second = other.recovery(&queue).unwrap().release(EMPTY).unwrap();
        if cancel {
            queue.cancel(1).unwrap();
        } else {
            fs::write(&area, b"keep").unwrap();
        }
        let before = fs::read(&path).unwrap();
        assert!(queue.requeue_released(&[&second, &first]).is_err());
        assert_eq!(queue.start_next().unwrap(), None);
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_eq!(queue.get(2).unwrap().state, State::Interrupted);
        if cancel {
            assert!(owner.recovery(&queue).is_err());
        } else {
            assert_eq!(fs::read(&area).unwrap(), b"keep");
        }
    }
}
