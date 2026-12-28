//! A fila simples mantém a mesma origem durante toda a abertura.
use super::{lock_path, Dir, Queue, QueueError, State, HEADER, LOCK_MARKER};
use std::fs;

fn running(dir: &Dir) -> Queue {
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(1));
    queue
}

fn edit_last(dir: &Dir) -> String {
    let before = fs::read_to_string(dir.file()).unwrap();
    let after = before.replace("\tb\t", "\tc\t");
    assert_ne!(before, after);
    fs::write(dir.file(), &after).unwrap();
    after
}

#[test]
fn strict_creation_persists_an_empty_queue_and_preserves_partial_initializations() {
    let dir = Dir::new();
    let path = dir.file();
    let owner = Queue::create_simple(&path).unwrap();
    assert!(owner.jobs().is_empty());
    assert_eq!(fs::read_to_string(&path).unwrap(), format!("{HEADER}\n"));
    assert!(Queue::create_simple(&path).is_err());
    assert!(matches!(
        Queue::review_reopening(&path),
        Err(QueueError::Locked)
    ));
    drop(owner);
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    let review = Queue::review_reopening(&path).unwrap();
    assert!(review.pending().is_empty());
    assert_eq!(review.summary().job_count, 0);
    let mut resumed = review.reopen().unwrap();
    assert_eq!(resumed.submit("first", "fixture").unwrap(), 1);
    resumed.start_next().unwrap();
    drop(resumed);
    let running = fs::read(&path).unwrap();
    assert!(Queue::create_simple(&path).is_err());
    assert_eq!(fs::read(&path).unwrap(), running);

    for (name, bytes) in [
        ("queue.tsv", running.as_slice()),
        ("queue.tsv.lock", LOCK_MARKER),
        ("queue.tsv.lock", b"partial"),
        ("queue.tsv.checkpoint.lock", b"unknown"),
    ] {
        let fresh = Dir::new();
        let previous = fresh.0.join(name);
        fs::write(&previous, bytes).unwrap();
        assert!(Queue::create_simple(&fresh.file()).is_err());
        assert_eq!(fs::read_dir(&fresh.0).unwrap().count(), 1);
        assert_eq!(fs::read(previous).unwrap(), bytes);
    }
}

#[test]
fn concurrent_creators_have_one_winner_even_after_it_has_closed() {
    let dir = Dir::new();
    let ready = std::sync::Barrier::new(8);
    let winners = std::thread::scope(|scope| {
        let threads: Vec<_> = (0..8)
            .map(|id| {
                let path = dir.file();
                let barrier = &ready;
                scope.spawn(move || {
                    barrier.wait();
                    let mut queue = Queue::create_simple(&path).ok()?;
                    let key = format!("worker-{id}");
                    queue.submit(&key, "fixture").unwrap();
                    Some(key)
                })
            })
            .collect();
        threads
            .into_iter()
            .filter_map(|thread| thread.join().unwrap())
            .collect::<Vec<_>>()
    });
    assert_eq!(winners.len(), 1);
    let review = Queue::review_reopening(&dir.file()).unwrap();
    assert_eq!(review.jobs().len(), 1);
    assert_eq!(review.jobs()[0].key, winners[0]);
    assert!(Queue::create_simple(&dir.file()).is_err());
    assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 2);
}

#[test]
fn a_separate_legacy_marker_requires_its_exact_contents() {
    let dir = Dir::new();
    let nearby = dir.0.join("queue.tsv.checkpoint");
    let mut neighbour = Queue::open(&nearby).unwrap();
    neighbour.submit("different", "fixture").unwrap();
    drop(neighbour);
    let original = fs::read(&nearby).unwrap();
    let mut queue = running(&dir);
    let before = fs::read(dir.file()).unwrap();
    let marker = dir.0.join("queue.tsv.checkpoint.lock");
    let mut changed = LOCK_MARKER.to_vec();
    changed[0] = b'x';
    fs::write(&marker, &changed).unwrap();
    assert!(matches!(queue.cancel(1), Err(QueueError::DocumentChanged)));
    drop(queue);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    assert_eq!(fs::read(nearby).unwrap(), original);
    assert_eq!(fs::read(marker).unwrap(), changed);
}

#[test]
fn an_unexpected_checkpoint_stops_the_simple_owner_and_a_prior_review() {
    let dir = Dir::new();
    let path = dir.file();
    let record = dir.0.join("queue.tsv.checkpoint.lock");
    let mut owner = running(&dir);
    let before = fs::read(&path).unwrap();
    fs::write(&record, b"preserve").unwrap();
    assert!(owner.cancel(1).is_err());
    assert_eq!(fs::read(&path).unwrap(), before);
    drop(owner);
    assert_eq!(fs::read(&record).unwrap(), b"preserve");
    fs::remove_file(&record).unwrap();
    let review = Queue::review_reopening(&path).unwrap();
    fs::create_dir(&record).unwrap();
    assert!(review.reopen().is_err());
    assert_eq!(fs::read(&path).unwrap(), before);
    assert!(record.is_dir());
}

#[test]
fn a_changed_last_record_stops_a_stale_first_outcome() {
    let dir = Dir::new();
    let mut queue = running(&dir);
    let jobs = queue.jobs().to_vec();
    let edited = edit_last(&dir);
    let result = queue.interrupt(1);
    assert_eq!(fs::read_to_string(dir.file()).unwrap(), edited);
    assert_eq!(queue.jobs(), jobs);
    assert!(matches!(result, Err(QueueError::DocumentChanged)));
    drop(queue);
    let mut actual = Queue::open(&dir.file()).unwrap();
    assert_eq!(actual.submit("c", "fixture").unwrap(), 2);
    assert_eq!(actual.get(1).unwrap().state, State::Interrupted);
}

#[test]
fn an_outdated_queue_cannot_confirm_cancellation_or_idempotence() {
    let dir = Dir::new();
    let mut queue = running(&dir);
    let edited = edit_last(&dir);
    for result in [
        queue.check_process_cancellation(1, 1, "fixture"),
        queue.submit("b", "fixture").map(drop),
        queue.submit_batch(&[("b", "fixture")]).map(drop),
    ] {
        assert!(
            matches!(result, Err(QueueError::DocumentChanged)),
            "{result:?}"
        );
    }
    assert_eq!(fs::read_to_string(dir.file()).unwrap(), edited);
}

#[test]
fn a_new_document_is_not_replaced_by_a_previously_empty_queue() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert!(!dir.file().exists());
    let external = format!("{HEADER}\n4\tother\tfixture\trunning\t1\n");
    fs::write(dir.file(), &external).unwrap();
    let result = queue.submit("local", "fixture");
    assert_eq!(fs::read_to_string(dir.file()).unwrap(), external);
    assert!(matches!(result, Err(QueueError::DocumentChanged)));
    assert!(queue.jobs().is_empty());
}

#[test]
fn a_missing_or_copied_document_is_not_recreated_over_the_original() {
    for copy in [false, true] {
        let dir = Dir::new();
        let mut queue = running(&dir);
        let saved = dir.0.join("original");
        fs::rename(dir.file(), &saved).unwrap();
        let before = fs::read(&saved).unwrap();
        if copy {
            fs::copy(&saved, dir.file()).unwrap();
        }
        assert!(matches!(
            queue.cancel_batch(&[1, 2]),
            Err(QueueError::DocumentChanged)
        ));
        assert_eq!(fs::read(&saved).unwrap(), before);
        assert_eq!(dir.file().exists(), copy);
        if copy {
            assert_eq!(fs::read(dir.file()).unwrap(), before);
        }
        assert_eq!(queue.get(1).unwrap().state, State::Running);
    }
}

#[test]
fn a_detached_owner_cannot_overwrite_a_second_owners_recovery() {
    let dir = Dir::new();
    let mut stale = running(&dir);
    fs::rename(lock_path(&dir), dir.0.join("old-marker")).unwrap();
    fs::write(lock_path(&dir), LOCK_MARKER).unwrap();
    let mut current = Queue::open(&dir.file()).unwrap();
    assert_eq!(current.get(1).unwrap().state, State::Interrupted);
    current.submit("c", "fixture").unwrap();
    let before = fs::read(dir.file()).unwrap();
    let result = stale.cancel(1);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    assert!(matches!(result, Err(QueueError::LockNeedsReview)));
    drop(stale);
    assert!(matches!(Queue::open(&dir.file()), Err(QueueError::Locked)));
    assert_eq!(current.start_next().unwrap(), Some(2));
}

#[test]
fn hard_links_never_inherit_recovery_or_a_lock() {
    let dir = Dir::new();
    let target = dir.0.join("unrelated");
    let before = format!("{HEADER}\n1\ta\tfixture\trunning\t1\n");
    fs::write(&target, &before).unwrap();
    fs::hard_link(&target, dir.file()).unwrap();
    assert!(Queue::open(&dir.file()).is_err());
    assert!(!lock_path(&dir).exists());
    assert_eq!(fs::read_to_string(target).unwrap(), before);

    for marker in [false, true] {
        let dir = Dir::new();
        drop(running(&dir));
        let before = fs::read(dir.file()).unwrap();
        let original = if marker { lock_path(&dir) } else { dir.file() };
        let alias = dir.0.join("alias");
        fs::hard_link(&original, &alias).unwrap();
        assert!(Queue::open(&dir.file()).is_err());
        assert_eq!(fs::read(dir.file()).unwrap(), before);
        assert_eq!(fs::read(&original).unwrap(), fs::read(&alias).unwrap());
    }
}

#[test]
fn reviewing_a_running_queue_neither_interrupts_nor_keeps_the_lock() {
    let dir = Dir::new();
    let queue = running(&dir);
    let path = dir.file();
    assert!(matches!(
        Queue::review_reopening(&path),
        Err(QueueError::Locked)
    ));
    let before = fs::read(&path).unwrap();
    drop(queue);
    let first = Queue::review_reopening(&path).unwrap();
    assert_eq!(first.jobs()[0].state, State::Running);
    assert_eq!(first.pending()[0].job_id, 1);
    assert_eq!(first.summary().running_to_interrupted, 1);
    let second = Queue::review_reopening(&path).unwrap();
    assert_eq!(fs::read(&path).unwrap(), before);
    assert_eq!(Queue::check_local_reopening(&path, &before).unwrap(), None);
    let mut reopened = second.reopen().unwrap();
    assert_eq!(reopened.get(1).unwrap().state, State::Interrupted);
    assert_eq!(reopened.get(1).unwrap().attempts, 1);
    assert_eq!(reopened.get(2).unwrap().state, State::Queued);
    assert!(matches!(first.reopen(), Err(QueueError::Locked)));
    assert!(matches!(Queue::open(&path), Err(QueueError::Locked)));
    let expected = fs::read(&path).unwrap();
    assert_eq!(reopened.submit("a", "fixture").unwrap(), 1);
    drop(reopened);
    assert_eq!(
        Queue::check_local_reopening(&path, &before)
            .unwrap()
            .unwrap()
            .running_to_interrupted,
        1
    );
    let review = Queue::review_reopening(&path).unwrap();
    assert_eq!(review.summary().running_to_interrupted, 0);
    drop(review.reopen().unwrap());
    assert_eq!(fs::read(&path).unwrap(), expected);
}

#[test]
fn a_review_cannot_create_or_repair_missing_files() {
    let dir = Dir::new();
    let path = dir.file();
    assert!(Queue::review_reopening(&path).is_err());
    assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0);
    drop(Queue::open(&path).unwrap());
    assert!(Queue::review_reopening(&path).is_err());
    assert!(!path.exists());
    drop(running(&dir));
    let before = fs::read(&path).unwrap();
    let review = Queue::review_reopening(&path).unwrap();
    fs::rename(lock_path(&dir), dir.0.join("saved")).unwrap();
    assert!(matches!(review.reopen(), Err(QueueError::LockNeedsReview)));
    assert!(Queue::review_reopening(&path).is_err());
    assert!(!lock_path(&dir).exists());
    assert_eq!(fs::read(&path).unwrap(), before);
}

#[test]
fn a_review_rejects_replaced_files_and_late_changes_before_interrupting() {
    for action in ["contents", "document", "marker", "publication", "missing"] {
        let dir = Dir::new();
        let path = dir.file();
        drop(running(&dir));
        let review = Queue::review_reopening(&path).unwrap();
        match action {
            "contents" => {
                edit_last(&dir);
            }
            "publication" => {
                let mut other = Queue::open(&path).unwrap();
                other.submit("next", "fixture").unwrap();
                other.start_next().unwrap();
            }
            _ => {
                let entry = if action == "marker" {
                    lock_path(&dir)
                } else {
                    dir.file()
                };
                let saved = dir.0.join("prior");
                fs::rename(&entry, &saved).unwrap();
                if action != "missing" {
                    fs::copy(&saved, &entry).unwrap();
                }
            }
        }
        let prior = fs::read(&path).ok();
        let result = review.reopen();
        if action == "marker" {
            assert!(matches!(result, Err(QueueError::LockNeedsReview)));
        } else {
            assert!(
                matches!(result, Err(QueueError::DocumentChanged)),
                "{action}"
            );
        }
        assert_eq!(fs::read(&path).ok(), prior);
    }
}

#[test]
fn empty_fifo_and_interruption_receipts_require_the_current_queue() {
    let dir = Dir::new();
    let mut queue = running(&dir);
    queue.interrupt(1).unwrap();
    queue.cancel(2).unwrap();
    let changed = edit_last(&dir);
    assert!(matches!(
        queue.start_next(),
        Err(QueueError::DocumentChanged)
    ));
    assert!(matches!(
        queue.start_batch(1),
        Err(QueueError::DocumentChanged)
    ));
    assert!(matches!(
        queue.interrupted_attempt(1, 1, "fixture"),
        Err(QueueError::DocumentChanged)
    ));
    assert_eq!(fs::read_to_string(dir.file()).unwrap(), changed);
}
