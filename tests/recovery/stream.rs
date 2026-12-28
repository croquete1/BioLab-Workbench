//! Um escritor exclusivo por tentativa. Nenhum produtor recebe o caminho.

use super::{custody::setup, plan, queued, EMPTY, QUOTA};
use biolab_core::queue::{ProcessCleanup, Queue, QueueError, RecoveryError, State};
use biolab_core::recovery::{ReleaseError, MAX_OUTPUT_CHUNK_BYTES as CHUNK};
use biolab_core::workspace::{OutputPlan, Quota, WorkspaceError, OWNER_MARKER};
use std::fs;

fn one_file(bytes: u64) -> OutputPlan {
    OutputPlan::new(
        &["out/item"],
        Quota {
            max_total_bytes: bytes,
            ..QUOTA
        },
    )
    .unwrap()
}

#[test]
fn reserve_before_io_and_match_single_write_at_the_chunk_boundary() {
    let count = (CHUNK + 1) as u64;
    let budget = Quota {
        max_files: 3,
        max_total_bytes: count * 2,
        max_entries: 5,
    };
    let plan = OutputPlan::new(&["d/one", "d/two", "d/empty"], budget).unwrap();
    let (_root, mut queue, mut owner, area) = setup(plan);
    for declared in [count * 2 + 1, u64::MAX] {
        assert!(matches!(
            owner.begin_output(&queue, "d/one", declared),
            Err(ReleaseError::Workspace(WorkspaceError::QuotaExceeded))
        ));
        assert!(!area.join("d").try_exists().unwrap());
    }
    let bytes = vec![b'x'; CHUNK + 1];
    let mut first = owner.begin_output(&queue, "d/one", count).unwrap();
    first.append(&queue, &bytes[..CHUNK]).unwrap();
    first.append(&queue, &bytes[CHUNK..]).unwrap();
    assert_eq!(first.complete(&queue).unwrap().bytes, count);
    assert!(matches!(
        owner.begin_output(&queue, "d/two", count + 1),
        Err(ReleaseError::Workspace(WorkspaceError::QuotaExceeded))
    ));
    assert!(!area.join("d/two").try_exists().unwrap());
    assert_eq!(
        owner.write_output(&queue, "d/two", &bytes).unwrap().bytes,
        count
    );
    assert_eq!(fs::read(area.join("d/one")).unwrap(), bytes);
    assert_eq!(fs::read(area.join("d/two")).unwrap(), bytes);
    let empty = owner.begin_output(&queue, "d/empty", 0).unwrap();
    assert_eq!(empty.complete(&queue).unwrap().bytes, 0);
    assert!(fs::read(area.join("d/empty")).unwrap().is_empty());
    assert_eq!(queue.get(1).unwrap().state, State::Running);
    queue.interrupt(1).unwrap();
    let receipt = owner.recovery(&queue).unwrap().release(EMPTY).unwrap();
    queue.requeue_released(&[&receipt]).unwrap();
    assert!(!area.try_exists().unwrap());
}

#[test]
fn a_changed_simple_queue_preserves_the_last_confirmed_prefix() {
    for marker in [false, true] {
        let (root, queue, mut owner, area) = setup(plan());
        let mut writer = owner.begin_output(&queue, "out/item", 3).unwrap();
        writer.append(&queue, b"a").unwrap();
        let document = root.path().join("queue.tsv");
        let marker_path = root.path().join("queue.tsv.lock");
        let saved = root.path().join("saved");
        let path = if marker { &marker_path } else { &document };
        fs::rename(path, &saved).unwrap();
        if marker {
            fs::write(path, b"biolab-queue-lock\t2\n").unwrap();
        } else {
            fs::copy(&saved, path).unwrap();
        }
        let result = writer.append(&queue, b"bc");
        if marker {
            assert!(matches!(
                result,
                Err(ReleaseError::Queue(QueueError::LockNeedsReview))
            ));
        } else {
            assert!(matches!(
                result,
                Err(ReleaseError::Queue(QueueError::DocumentChanged))
            ));
        }
        assert!(writer.complete(&queue).is_err());
        assert_eq!(fs::read(area.join("out/item")).unwrap(), b"a");
        assert!(area.join(OWNER_MARKER).is_file());
    }
}

#[test]
fn invalid_frame_does_not_write_a_prefix_and_permanently_stops_the_stream() {
    for case in ["too-many", "empty", "over-frame"] {
        let declared = if case == "over-frame" {
            (2 * CHUNK) as u64
        } else {
            3
        };
        let (_root, mut queue, mut owner, area) = setup(one_file(declared));
        let mut writer = owner.begin_output(&queue, "out/item", declared).unwrap();
        writer.append(&queue, b"a").unwrap();
        let data = match case {
            "empty" => vec![],
            "too-many" => vec![1; 3],
            _ => vec![1; CHUNK + 1],
        };
        let err = writer.append(&queue, &data).unwrap_err();
        if case == "too-many" {
            assert!(matches!(
                err,
                ReleaseError::Workspace(WorkspaceError::QuotaExceeded)
            ));
        } else {
            assert!(matches!(
                err,
                ReleaseError::Workspace(WorkspaceError::InvalidChunk)
            ));
        }
        assert!(writer.append(&queue, b"bc").is_err());
        assert!(writer.complete(&queue).is_err());
        assert_eq!(fs::read(area.join("out/item")).unwrap(), b"a");
        queue.interrupt(1).unwrap();
        assert!(matches!(
            owner.recovery(&queue),
            Err(ReleaseError::Workspace(WorkspaceError::WriteUnconfirmed))
        ));
        assert!(owner.finish(ProcessCleanup::ProcessesRemaining).is_err());
        assert!(area.join(OWNER_MARKER).is_file());
        owner.finish(EMPTY).unwrap();
        assert!(!area.try_exists().unwrap());
        assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    }
}

#[test]
fn truncation_or_abandonment_even_after_the_last_byte_never_confirms_delivery() {
    for case in ["early", "short", "full"] {
        let (_root, mut queue, mut owner, area) = setup(plan());
        let mut writer = owner.begin_output(&queue, "out/item", 3).unwrap();
        match case {
            "early" => drop(writer),
            "short" => {
                writer.append(&queue, b"a").unwrap();
                assert!(matches!(
                    writer.complete(&queue),
                    Err(ReleaseError::Workspace(WorkspaceError::WriteUnconfirmed))
                ));
            }
            _ => {
                writer.append(&queue, b"abc").unwrap();
                drop(writer);
            }
        }
        assert!(matches!(
            owner.write_output(&queue, "out/item", b"b"),
            Err(ReleaseError::Workspace(WorkspaceError::WriteUnconfirmed))
        ));
        queue.interrupt(1).unwrap();
        assert!(owner.recovery(&queue).is_err());
        assert!(owner.finish(ProcessCleanup::Unconfirmed).is_err());
        assert!(area.join("out/item").is_file());
        owner.finish(EMPTY).unwrap();
        assert!(!area.try_exists().unwrap());
    }
}

#[test]
fn cancelling_between_chunks_or_before_sync_cannot_publish_output() {
    for cancel_at_end in [false, true] {
        let (_root, mut queue, mut owner, area) = setup(plan());
        let mut writer = owner.begin_output(&queue, "out/item", 3).unwrap();
        let prefix: &[u8] = if cancel_at_end { b"abc" } else { b"a" };
        writer.append(&queue, prefix).unwrap();
        queue.cancel(1).unwrap();
        let result = if cancel_at_end {
            writer.complete(&queue).map(drop)
        } else {
            let result = writer.append(&queue, b"bc");
            assert!(writer.complete(&queue).is_err());
            result
        };
        assert!(matches!(
            result,
            Err(ReleaseError::Queue(QueueError::InvalidTransition { .. }))
        ));
        assert_eq!(fs::read(area.join("out/item")).unwrap(), prefix);
        assert!(owner.recovery(&queue).is_err());
        owner.finish(EMPTY).unwrap();
        assert_eq!(queue.get(1).unwrap().state, State::Cancelled);
    }
}

#[test]
fn a_new_opening_or_a_foreign_queue_cannot_finish_a_partial_output() {
    for reopen in [true, false] {
        let (root, queue, mut owner, area) = setup(plan());
        let (_other_root, mut other) = queued();
        let mut writer = owner.begin_output(&queue, "out/item", 3).unwrap();
        writer.append(&queue, b"a").unwrap();
        drop(queue);
        let reopened = Queue::open(&root.path().join("queue.tsv")).unwrap();
        other.start_next().unwrap();
        let substitute = if reopen { &reopened } else { &other };
        assert!(matches!(
            writer.append(substitute, b"bc"),
            Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
        ));
        assert!(writer.complete(substitute).is_err());
        assert_eq!(fs::read(area.join("out/item")).unwrap(), b"a");
        assert!(owner.recovery(&reopened).is_err());
        owner.finish(EMPTY).unwrap();
        assert_eq!(reopened.get(1).unwrap().state, State::Interrupted);
    }
}

#[test]
fn a_late_file_blocks_further_chunks_and_is_preserved_during_discard() {
    let (_root, mut queue, mut owner, area) = setup(plan());
    let mut writer = owner.begin_output(&queue, "out/item", 3).unwrap();
    writer.append(&queue, b"a").unwrap();
    let extra = area.join("unexpected");
    fs::write(&extra, b"keep").unwrap();
    assert!(writer.append(&queue, b"bc").is_err());
    drop(writer);
    queue.interrupt(1).unwrap();
    assert!(owner.recovery(&queue).is_err());
    assert!(owner.finish(EMPTY).is_err());
    assert_eq!(fs::read(&extra).unwrap(), b"keep");
    assert_eq!(fs::read(area.join("out/item")).unwrap(), b"a");
    assert!(area.join(OWNER_MARKER).is_file());
}

#[test]
fn simultaneous_streams_on_one_queue_isolate_cancellation_and_quota() {
    let (root, mut queue, mut first, area) = setup(plan());
    let second = queue.get(2).unwrap().clone();
    let mut other = queue.start_custodied(&second, root.path(), plan()).unwrap();
    let mut one = first.begin_output(&queue, "out/item", 3).unwrap();
    let mut two = other.begin_output(&queue, "out/item", 3).unwrap();
    std::thread::scope(|scope| {
        let first = scope.spawn(|| one.append(&queue, b"a"));
        let second = scope.spawn(|| two.append(&queue, b"1"));
        first.join().unwrap().unwrap();
        second.join().unwrap().unwrap();
    });
    queue.cancel(1).unwrap();
    assert!(one.append(&queue, b"bc").is_err());
    drop(one);
    assert_eq!(fs::read(area.join("out/item")).unwrap(), b"a");
    first.finish(EMPTY).unwrap();
    assert!(!area.try_exists().unwrap());
    two.append(&queue, b"23").unwrap();
    assert_eq!(two.complete(&queue).unwrap().bytes, 3);
    queue.interrupt(2).unwrap();
    let receipt = other.recovery(&queue).unwrap().release(EMPTY).unwrap();
    queue.requeue_released(&[&receipt]).unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(2, 2)]);
    assert_eq!(queue.get(1).unwrap().state, State::Cancelled);
}
