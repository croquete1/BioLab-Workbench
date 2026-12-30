//! O caminho e o marcador lateral pertencem à abertura, mesmo em chamadas
//! diretas. Todos os artefactos substituídos são cópias sintéticas privadas.
use super::{plan, Fixture, Queue, QueueError, ReleaseError, State, TrackedSnapshot, EMPTY};
use std::fs;

#[test]
fn checking_a_stop_before_signalling_confirms_the_queue_and_the_sidecar() {
    for sidecar in [false, true] {
        let (f, queue) = Fixture::new();
        drop(queue);
        let lock = f.path.with_extension("lock");
        let lock_bytes = fs::read(&lock).unwrap();
        let mut queue = Queue::open_tracked(&f.path).unwrap();
        let _owners = f.pair(&mut queue);
        queue.check_process_cancellation(2, 1, "fixture").unwrap();
        let names = f.folders();
        let before = f.bytes();
        let target = if sidecar { lock } else { f.path.clone() };
        let saved = f.path.with_extension("saved");
        fs::rename(&target, &saved).unwrap();
        fs::write(&target, if sidecar { &lock_bytes } else { &before }).unwrap();
        let checked = queue.check_process_cancellation(2, 1, "fixture");
        if sidecar {
            assert!(
                matches!(checked, Err(QueueError::LockNeedsReview)),
                "{checked:?}"
            );
        } else {
            assert!(
                matches!(checked, Err(QueueError::DocumentChanged)),
                "{checked:?}"
            );
        }
        assert_eq!(queue.get(2).unwrap().state, State::Running);
        assert_eq!(fs::read(names[1].join("out/item")).unwrap(), b"two");
        assert_eq!(f.bytes(), before);
    }
}

#[test]
fn no_creation_or_automatic_reopening_inside_the_area_tree() {
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    let bytes = f.bytes();
    drop(queue);
    let inside = f.folders()[0].join("out");
    for folder in [&f.areas, &inside] {
        let path = folder.join("copy");
        let lock = path.with_extension("lock");
        assert!(matches!(
            Queue::create_tracked(&path, &f.areas),
            Err(QueueError::StorageInsideAreas)
        ));
        assert!(!path.try_exists().unwrap() && !lock.try_exists().unwrap());
        fs::copy(&f.path, &path).unwrap();
        fs::copy(f.path.with_extension("lock"), lock).unwrap();
        assert!(matches!(
            Queue::open_tracked(&path),
            Err(QueueError::StorageInsideAreas)
        ));
        assert_eq!(fs::read(path).unwrap(), bytes);
    }
    assert_eq!(fs::read(inside.join("item")).unwrap(), b"one");
    assert_eq!(f.bytes(), bytes);
}

#[test]
fn neither_half_of_a_tracked_pair_is_recreated_from_the_other() {
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    drop(queue);
    let before = f.bytes();
    let lock = f.path.with_extension("lock");
    let saved = f.path.with_extension("backup");
    fs::rename(&lock, &saved).unwrap();
    assert!(matches!(
        Queue::open_tracked(&f.path),
        Err(QueueError::LockNeedsReview)
    ));
    assert!(Queue::create_tracked(&f.path, &f.areas).is_err());
    assert!(!lock.try_exists().unwrap());
    assert_eq!(f.bytes(), before);
    fs::rename(&saved, &lock).unwrap();
    let original = fs::read(&lock).unwrap();
    fs::rename(&f.path, &saved).unwrap();
    assert!(Queue::create_tracked(&f.path, &f.areas).is_err());
    assert!(!f.path.try_exists().unwrap());
    assert_eq!(fs::read(&lock).unwrap(), original);
    fs::rename(&saved, &f.path).unwrap();
    let reopened = Queue::open_tracked(&f.path).unwrap();
    assert_eq!(reopened.get(1).unwrap().state, State::Interrupted);
    assert_eq!(reopened.get(2).unwrap().state, State::Interrupted);
}

#[test]
fn replaced_lock_refuses_publication_and_both_physical_releases() {
    let (f, queue) = Fixture::new();
    drop(queue);
    let lock = f.path.with_extension("lock");
    let saved = f.path.with_extension("backup");
    let original = fs::read(&lock).unwrap();
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let [mut a, mut b] = f.pair(&mut queue);
    queue.interrupt(1).unwrap();
    queue.succeed(2).unwrap();
    let before = f.bytes();
    let names = f.folders();
    let retry = a.recovery(&queue).unwrap();
    let terminal = b.terminal(&queue).unwrap();
    fs::rename(&lock, &saved).unwrap();
    fs::write(&lock, &original).unwrap();
    assert!(matches!(queue.cancel(3), Err(QueueError::LockNeedsReview)));
    assert!(matches!(
        queue.recover_custodied(vec![(retry, EMPTY)]),
        Err(ReleaseError::Queue(QueueError::LockNeedsReview))
    ));
    assert!(matches!(
        queue.finish_custodied(vec![(terminal, EMPTY)]),
        Err(ReleaseError::Queue(QueueError::LockNeedsReview))
    ));
    assert_eq!(fs::read(names[0].join("out/item")).unwrap(), b"one");
    assert_eq!(fs::read(names[1].join("out/item")).unwrap(), b"two");
    assert_eq!(f.bytes(), before);
    assert_eq!(queue.get(3).unwrap().state, State::Queued);
    assert_eq!(fs::read(&lock).unwrap(), original);
    fs::remove_file(&lock).unwrap();
    fs::rename(&saved, &lock).unwrap();
    queue
        .finish_custodied(vec![(b.terminal(&queue).unwrap(), EMPTY)])
        .unwrap();
    queue
        .recover_custodied(vec![(a.recovery(&queue).unwrap(), EMPTY)])
        .unwrap();
    assert_eq!(f.snapshot().binding_count(), 0);
}

#[test]
fn surviving_guards_do_not_accept_an_identical_lock_copy_on_reopen() {
    let (f, mut queue) = Fixture::new();
    let [mut a, mut b] = f.pair(&mut queue);
    queue.interrupt(1).unwrap();
    queue.succeed(2).unwrap();
    drop(queue);
    let paths = f.folders();
    let before = f.bytes();
    let lock = f.path.with_extension("lock");
    let backup = f.path.with_extension("backup");
    fs::rename(&lock, &backup).unwrap();
    fs::copy(&backup, &lock).unwrap();
    let other = Queue::open_tracked(&f.path).unwrap();
    assert!(matches!(
        a.recovery(&other),
        Err(ReleaseError::DifferentJob)
    ));
    assert!(matches!(
        b.terminal(&other),
        Err(ReleaseError::DifferentJob)
    ));
    drop(other);
    assert_eq!(f.bytes(), before);
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
    fs::remove_file(lock.as_path()).unwrap();
    fs::rename(backup, lock).unwrap();
    let mut original = Queue::open_tracked(&f.path).unwrap();
    original
        .finish_custodied(vec![(b.terminal(&original).unwrap(), EMPTY)])
        .unwrap();
    original
        .recover_custodied(vec![(a.recovery(&original).unwrap(), EMPTY)])
        .unwrap();
    assert_eq!(f.snapshot().binding_count(), 0);
}

#[test]
fn extra_link_on_the_lock_prevents_writes_and_implicit_recovery() {
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    let before = f.bytes();
    let lock = f.path.with_extension("lock");
    let alias = f.path.with_extension("alias");
    fs::hard_link(&lock, &alias).unwrap();
    assert!(matches!(
        queue.interrupt(1),
        Err(QueueError::LockNeedsReview)
    ));
    drop(queue);
    assert!(matches!(
        Queue::open_tracked(&f.path),
        Err(QueueError::LockNeedsReview)
    ));
    assert_eq!(f.bytes(), before);
    fs::remove_file(alias).unwrap();
    let reopened = Queue::open_tracked(&f.path).unwrap();
    assert_eq!(reopened.get(1).unwrap().state, State::Interrupted);
}

#[test]
fn moving_both_original_files_to_a_new_parent_does_not_transfer_an_opening() {
    let (f, _queue) = Fixture::new();
    let folder = f.path.with_extension("folder");
    let old = f.path.with_extension("old");
    fs::create_dir(&folder).unwrap();
    let path = folder.join("other");
    let mut other = Queue::create_tracked(&path, &f.areas).unwrap();
    let before = fs::read(&path).unwrap();
    for name in ["other", "other.lock"] {
        fs::rename(folder.join(name), f._guard.path().join(name)).unwrap();
    }
    fs::rename(&folder, &old).unwrap();
    fs::create_dir(&folder).unwrap();
    for name in ["other", "other.lock"] {
        fs::rename(f._guard.path().join(name), folder.join(name)).unwrap();
    }
    assert!(matches!(
        other.submit("x", "fixture"),
        Err(QueueError::DocumentChanged)
    ));
    assert_eq!(fs::read(&path).unwrap(), before);
    assert!(other.jobs().is_empty());
    drop(other);
    let reopened = Queue::open_tracked(&path).unwrap();
    assert!(reopened.jobs().is_empty());
}

#[cfg(unix)]
#[test]
fn same_length_marker_edit_on_the_held_descriptor_is_not_a_valid_lock() {
    let (f, mut queue) = Fixture::new();
    let before = f.bytes();
    let lock = f.path.with_extension("lock");
    let bytes = fs::read(&lock).unwrap();
    fs::write(&lock, vec![b'x'; bytes.len()]).unwrap();
    assert!(matches!(queue.cancel(1), Err(QueueError::LockNeedsReview)));
    assert_eq!(f.bytes(), before);
    fs::write(lock, bytes).unwrap();
    queue.cancel(1).unwrap();
}

#[test]
fn a_change_in_the_last_of_ten_thousand_jobs_blocks_the_next_chunk() {
    use biolab_core::queue::MAX_JOBS;
    use biolab_core::workspace::{OutputPlan, Quota};
    let (f, mut queue) = Fixture::new();
    let keys: Vec<_> = (4..=MAX_JOBS).map(|id| format!("k{id:063}")).collect();
    let adapter = "x".repeat(64);
    let rows: Vec<_> = keys
        .iter()
        .map(|key| (key.as_str(), adapter.as_str()))
        .collect();
    queue.submit_batch(&rows).unwrap();
    assert_eq!(queue.jobs().len(), MAX_JOBS);
    let quota = Quota {
        max_files: 1,
        max_total_bytes: 65,
        max_entries: 4,
    };
    let plan = OutputPlan::new(&["out/item"], quota).unwrap();
    let mut owner = queue
        .start_custodied(&queue.get(1).unwrap().clone(), &f.areas, plan)
        .unwrap();
    let output = f.folders()[0].join("out/item");
    let mut writer = owner.begin_output(&queue, "out/item", 65).unwrap();
    for n in 0..64 {
        writer.append(&queue, &[n]).unwrap();
    }
    let mut bytes = f.bytes();
    assert!(bytes.len() > 1_000_000);
    let last = bytes
        .windows(64)
        .rposition(|s| s == adapter.as_bytes())
        .unwrap();
    bytes[last] = b'y';
    TrackedSnapshot::parse(&bytes).unwrap();
    fs::write(&f.path, &bytes).unwrap();
    assert!(matches!(
        writer.append(&queue, b"x"),
        Err(ReleaseError::Queue(QueueError::DocumentChanged))
    ));
    drop(writer);
    assert_eq!(fs::read(output).unwrap(), (0..64).collect::<Vec<u8>>());
    assert_eq!(f.bytes(), bytes);
}

#[test]
fn each_output_chunk_and_completion_require_the_original_queue_and_lock() {
    for change in ["edited", "copy", "lock"] {
        for complete in [false, true] {
            let (f, mut queue) = Fixture::new();
            let job = queue.get(1).unwrap().clone();
            let mut owner = queue.start_custodied(&job, &f.areas, plan()).unwrap();
            let output = f.folders()[0].join("out/item");
            let mut stream = owner
                .begin_output(&queue, "out/item", if complete { 1 } else { 2 })
                .unwrap();
            stream.append(&queue, b"a").unwrap();
            let bytes = f.bytes();
            let saved = f.path.with_extension("backup");
            match change {
                "edited" => {
                    let edited = String::from_utf8(bytes.clone())
                        .unwrap()
                        .replace("\tc\tfixture", "\tz\tfixture");
                    assert_ne!(edited.as_bytes(), bytes);
                    assert!(TrackedSnapshot::parse(edited.as_bytes()).is_ok());
                    fs::write(&f.path, edited).unwrap();
                }
                "copy" => {
                    fs::rename(&f.path, &saved).unwrap();
                    fs::write(&f.path, &bytes).unwrap();
                }
                "lock" => fs::hard_link(f.path.with_extension("lock"), saved).unwrap(),
                _ => unreachable!(),
            }
            let expected = f.bytes();
            let result = if complete {
                stream.complete(&queue).map(|_| ())
            } else {
                let result = stream.append(&queue, b"b");
                drop(stream);
                result
            };
            assert!(
                matches!(
                    result,
                    Err(ReleaseError::Queue(
                        QueueError::DocumentChanged | QueueError::LockNeedsReview
                    ))
                ),
                "{change}, complete={complete}"
            );
            assert_eq!(f.bytes(), expected);
            assert_eq!(fs::read(output).unwrap(), b"a");
            assert_eq!(queue.get(1).unwrap().state, State::Running);
        }
    }
}

#[test]
fn observed_queue_objects_cannot_double_as_retained_folders_or_markers() {
    use biolab_core::queue::history::Capture;
    use biolab_core::queue::{inspect_tracked_bindings, review_tracked_bindings};
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    let paths = f.folders();
    let saved = f.bytes();
    let lock = f.path.with_extension("lock");
    let capture = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    let observed = capture
        .lines()
        .nth(1)
        .unwrap()
        .split('\t')
        .skip(1)
        .collect::<Vec<_>>();
    let raw = std::str::from_utf8(&saved).unwrap();
    let second = raw.lines().last().unwrap();
    drop(queue);
    let original_marker = fs::read(&lock).unwrap();
    let (objects, remainder) = observed.as_chunks::<2>();
    assert!(remainder.is_empty());
    assert_eq!(objects.len(), 3);
    for (index, object) in objects.iter().enumerate() {
        for column in [3, 5] {
            let mut fields = second.split('\t').collect::<Vec<_>>();
            fields[column..column + 2].copy_from_slice(object);
            let changed = raw.replace(second, &fields.join("\t"));
            fs::write(&f.path, &changed).unwrap();
            let copy = review_tracked_bindings(changed.as_bytes()).unwrap();
            assert!(copy.storage.is_none() && copy.conflicts.is_empty());
            let review = inspect_tracked_bindings(&f.path, &f.areas).unwrap();
            assert_eq!(review.repeated_objects, 1);
            let storage = review.storage.unwrap();
            let mut expected = [None; 3];
            expected[index] = Some(1);
            assert_eq!(
                [
                    storage.parent_group,
                    storage.lock_group,
                    storage.document_group
                ],
                expected
            );
            let [claim] = review.conflicts.as_slice() else {
                panic!("esperada uma tentativa")
            };
            assert_eq!((claim.job_id, claim.attempt), (2, 1));
            assert_eq!(claim.directory_group, (column == 3).then_some(1));
            assert_eq!(claim.marker_group, (column == 5).then_some(1));
            assert!(matches!(
                Queue::open_tracked(&f.path),
                Err(QueueError::BindingMismatch)
            ));
            assert_eq!(f.bytes(), changed.as_bytes());
            assert_eq!(fs::read(&lock).unwrap(), original_marker);
            assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
            assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
        }
    }
    fs::write(&f.path, &saved).unwrap();
    let clean = inspect_tracked_bindings(&f.path, &f.areas).unwrap();
    assert!(clean.conflicts.is_empty());
    assert_eq!(f.bytes(), saved);
    let reopened = Queue::open_tracked(&f.path).unwrap();
    assert!(reopened.jobs()[..2]
        .iter()
        .all(|j| j.state == State::Interrupted));
}
