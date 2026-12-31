//! Escrita transitória. O observador exterior não conserva os descritores.
#[path = "scratch/review.rs"]
mod review;

use super::{ProcessCleanup, Queue, QueueError, State, TaskWorkspace, WorkspaceError, EMPTY};
use biolab_core::queue::scratch::{
    Finish, ScratchError, ScratchQueue, MAX_RESERVED_BYTES, MAX_SLOTS, SLOT_BYTES,
};
use biolab_core::recovery::AttemptId;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{self, Command, Stdio};
use std::time::{Duration, Instant};

// Os cenários independentes partilham o teto real do processo de teste.
// Cada cenário conserva as suas filas e os seus produtores concorrentes.
pub(super) fn capacity() -> std::sync::MutexGuard<'static, ()> {
    static RUN: std::sync::Mutex<()> = std::sync::Mutex::new(());
    RUN.lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

struct Site {
    _owner: TaskWorkspace,
    path: PathBuf,
    root: PathBuf,
}

impl Site {
    fn new() -> Self {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-proof").unwrap();
        let path = owner.path().join("queue");
        let root = owner.path().join("private");
        fs::create_dir(&root).unwrap();
        Self {
            _owner: owner,
            path,
            root,
        }
    }
    fn create(&self) -> ScratchQueue {
        ScratchQueue::create(&self.path, &self.root).unwrap()
    }
    fn open(&self) -> ScratchQueue {
        ScratchQueue::open(&self.path, &self.root).unwrap()
    }
    fn bytes(&self) -> Vec<u8> {
        fs::read(&self.path).unwrap()
    }
    fn idle(&self) {
        let names = fs::read_dir(&self.root)
            .unwrap()
            .map(|e| e.unwrap().file_name())
            .collect::<Vec<_>>();
        if cfg!(windows) {
            assert_eq!(names, ["scratch.active"]);
        } else {
            assert!(names.is_empty());
        }
    }
    fn empty(&self) {
        assert_eq!(fs::read_dir(&self.root).unwrap().count(), 0);
    }
}

#[test]
fn allocation_fifo_and_verified_release_are_bounded_by_the_current_opening() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    assert_eq!(
        store.submit(&["alpha", "beta", "alpha", "empty"]).unwrap(),
        [1, 2, 1, 3]
    );
    let first = site.bytes();
    assert!(store.start(&[(2, b"x")]).is_err());
    assert!(store.start(&[(1, b"x"), (1, b"y")]).is_err());
    assert!(store
        .start(&[(1, b"small"), (2, &vec![0; SLOT_BYTES + 1])])
        .is_err());
    assert_eq!(store.reserved_bytes(), 0);
    assert_eq!(site.bytes(), first);
    site.idle();
    let data = vec![0x92u8; SLOT_BYTES];
    let refs = store.start(&[(1, &data), (2, b"two"), (3, b"")]).unwrap();
    assert_eq!(store.reserved_bytes(), 3 * SLOT_BYTES);
    assert!(!site.bytes().windows(12).any(|p| p == &data[..12]));
    let current = site.bytes();
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    assert!(store.finish(&refs[0], Finish::Verify, EMPTY).is_err());
    for block in data.chunks(7001) {
        store.append(&refs[0], block).unwrap();
    }
    for tree in [
        ProcessCleanup::Unconfirmed,
        ProcessCleanup::ProcessesRemaining,
    ] {
        assert!(store.finish(&refs[0], Finish::Verify, tree).is_err());
        assert_eq!(site.bytes(), current);
        assert_eq!(store.reserved_bytes(), 3 * SLOT_BYTES);
    }
    assert_eq!(
        store.finish(&refs[2], Finish::Verify, EMPTY).unwrap(),
        Some(0)
    );
    assert_eq!(
        store.finish(&refs[0], Finish::Verify, EMPTY).unwrap(),
        Some(SLOT_BYTES)
    );
    store.append(&refs[1], b"tw").unwrap();
    assert_eq!(
        store.finish(&refs[1], Finish::Cancelled, EMPTY).unwrap(),
        None
    );
    assert_eq!(store.reserved_bytes(), 0);
    site.idle();
    drop(store);
    let mut reopened = site.open();
    assert_eq!(
        reopened.jobs().iter().map(|j| j.state).collect::<Vec<_>>(),
        [State::Succeeded, State::Cancelled, State::Succeeded]
    );
    assert!(reopened.append(&refs[0], b"x").is_err());
    assert!(reopened.start(&[(1, b"")]).is_err());
    assert_eq!(reopened.submit(&["beta"]).unwrap(), [2]);
}

#[test]
fn excessive_or_divergent_chunk_permanently_invalidates_this_delivery_only() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store
        .submit(&["excess", "different", "empty", "exact"])
        .unwrap();
    let refs = store
        .start(&[(1, b"ab"), (2, b"ab"), (3, b"ab"), (4, b"ab")])
        .unwrap();
    for (item, bad) in refs[..3].iter().zip([b"abc".as_slice(), b"ba", b""]) {
        assert!(matches!(
            store.append(item, bad),
            Err(ScratchError::Storage(
                WorkspaceError::ContentChanged
                    | WorkspaceError::QuotaExceeded
                    | WorkspaceError::InvalidChunk
            ))
        ));
        assert!(store.append(item, b"ab").is_err());
        assert!(store.finish(item, Finish::Verify, EMPTY).is_err());
        store.finish(item, Finish::Failed, EMPTY).unwrap();
    }
    assert_eq!(store.reserved_bytes(), SLOT_BYTES);
    store.append(&refs[3], b"ab").unwrap();
    assert_eq!(
        store.finish(&refs[3], Finish::Verify, EMPTY).unwrap(),
        Some(2)
    );
    site.idle();
}

#[test]
fn the_aggregate_ceiling_precedes_start_and_capacity_returns_after_cancellation() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    let names = (0..=MAX_SLOTS)
        .map(|id| format!("k-{id}"))
        .collect::<Vec<_>>();
    let ids = store
        .submit(&names.iter().map(String::as_str).collect::<Vec<_>>())
        .unwrap();
    let requests = ids
        .iter()
        .map(|&id| (id, b"fixture".as_slice()))
        .collect::<Vec<_>>();
    let before = site.bytes();
    assert!(store.start(&requests).is_err());
    assert_eq!(site.bytes(), before);
    let refs = store.start(&requests[..MAX_SLOTS]).unwrap();
    assert_eq!(store.reserved_bytes(), MAX_RESERVED_BYTES);
    let waiting = site.bytes();
    let other = Site::new();
    let mut second = other.create();
    second.submit(&["first", "second"]).unwrap();
    let unchanged = other.bytes();
    let pair = [(1, b"".as_slice()), (2, b"".as_slice())];
    assert!(second.start(&pair[..1]).is_err());
    assert_eq!(other.bytes(), unchanged);
    other.idle();
    assert!(store.start(&requests[MAX_SLOTS..]).is_err());
    assert_eq!(site.bytes(), waiting);
    store.finish(&refs[0], Finish::Cancelled, EMPTY).unwrap();
    assert!(second.start(&pair).is_err());
    assert_eq!(other.bytes(), unchanged);
    other.idle();
    let third_site = Site::new();
    let mut third = third_site.create();
    third.submit(&["other"]).unwrap();
    let gate = std::sync::Barrier::new(2);
    let (left, right) = std::thread::scope(|scope| {
        let first = scope.spawn(|| {
            gate.wait();
            second.start(&pair[..1])
        });
        gate.wait();
        let other = third.start(&pair[..1]);
        (first.join().unwrap(), other)
    });
    let (winner, active) = match (left, right) {
        (Ok(items), Err(ScratchError::Storage(WorkspaceError::QuotaExceeded))) => {
            (&mut second, items)
        }
        (Err(ScratchError::Storage(WorkspaceError::QuotaExceeded)), Ok(items)) => {
            (&mut third, items)
        }
        _ => panic!("a última parcela exige um único vencedor"),
    };
    assert_eq!(
        store.reserved_bytes() + winner.reserved_bytes(),
        MAX_RESERVED_BYTES
    );
    assert!(store.start(&requests[MAX_SLOTS..]).is_err());
    winner.finish(&active[0], Finish::Cancelled, EMPTY).unwrap();
    store.start(&requests[MAX_SLOTS..]).unwrap();
    assert_eq!(store.reserved_bytes(), MAX_RESERVED_BYTES);
    drop(store);
    site.empty();
    let reopened = site.open();
    assert_eq!(
        reopened
            .jobs()
            .iter()
            .filter(|j| j.state == State::Interrupted)
            .count(),
        MAX_SLOTS
    );
}

#[test]
fn ordinary_queues_never_adopt_the_transient_layout_or_the_reverse() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store.submit(&["one"]).unwrap();
    drop(store.start(&[(1, b"data")]).unwrap());
    drop(store);
    let before = site.bytes();
    assert!(Queue::open(&site.path).is_err());
    assert!(Queue::open_tracked(&site.path).is_err());
    assert!(ScratchQueue::create(&site.path, &site.root).is_err());
    assert_eq!(site.bytes(), before);
    let other = Site::new();
    drop(Queue::create_tracked(&other.path, &other.root).unwrap());
    let original = other.bytes();
    assert!(ScratchQueue::open(&other.path, &other.root).is_err());
    assert_eq!(other.bytes(), original);
    assert!(ScratchQueue::open(&site.path, &other.root).is_err());
    let saved = site.path.with_extension("saved");
    fs::rename(site.path.with_file_name("queue.lock"), &saved).unwrap();
    fs::copy(&saved, site.path.with_file_name("queue.lock")).unwrap();
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    assert_eq!(site.bytes(), before);
}

#[test]
fn stale_or_mixed_observations_cannot_recover_the_batch() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store.submit(&["a", "b"]).unwrap();
    let refs = store.start(&[(1, b"x"), (2, b"y")]).unwrap();
    for item in &refs {
        store.finish(item, Finish::Interrupted, EMPTY).unwrap();
    }
    let old = store.review(refs[0].id()).unwrap();
    drop(store);
    let mut store = site.open();
    let a = store.review(refs[0].id()).unwrap();
    let b = store.review(refs[1].id()).unwrap();
    let before = site.bytes();
    for pair in [
        [(&old, EMPTY), (&b, EMPTY)],
        [(&a, EMPTY), (&a, EMPTY)],
        [(&a, EMPTY), (&b, ProcessCleanup::Unconfirmed)],
        [(&a, ProcessCleanup::ProcessesRemaining), (&b, EMPTY)],
    ] {
        assert!(store.retry(&pair).is_err());
        assert_eq!(site.bytes(), before);
    }
    store.retry(&[(&b, EMPTY), (&a, EMPTY)]).unwrap();
    let next = store.start(&[(1, b"x")]).unwrap();
    assert_eq!(
        next[0].id(),
        AttemptId {
            job_id: 1,
            attempt: 2
        }
    );
    assert!(store.append(&refs[0], b"x").is_err());
    assert!(store.retry(&[(&a, EMPTY)]).is_err());
    store.append(&next[0], b"x").unwrap();
    store.finish(&next[0], Finish::Verify, EMPTY).unwrap();
    site.idle();
}

const OWNER_MODE: &str = "BIOLAB_TEST_SCRATCH_RELEASE";
const OWNER_CASE: &str =
    "scratch::forced_loss_releases_exactly_the_private_capacity_and_never_restarts";

fn die_with_slots(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", OWNER_CASE]));
    let mut store = ScratchQueue::create(Path::new("queue"), Path::new("private")).unwrap();
    store.submit(&["first", "second", "next"]).unwrap();
    let data = vec![12; SLOT_BYTES];
    let refs = store.start(&[(1, &data), (2, &data)]).unwrap();
    if point != "start" {
        store.append(&refs[0], &data).unwrap();
        store.append(&refs[1], &data[..SLOT_BYTES / 2]).unwrap();
        if point == "first" {
            store.finish(&refs[0], Finish::Verify, EMPTY).unwrap();
        }
    }
    assert_eq!(
        store.reserved_bytes(),
        if point == "first" {
            SLOT_BYTES
        } else {
            SLOT_BYTES * 2
        }
    );
    assert!(fs::File::create_new("ready").is_ok());
    std::thread::sleep(Duration::from_secs(30));
    process::exit(76)
}

fn forced_loss(point: &str) {
    let site = Site::new();
    let fixture = site.path.parent().unwrap();
    let mut child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", OWNER_CASE])
        .env(OWNER_MODE, point)
        .current_dir(fixture)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .spawn()
        .unwrap();
    let deadline = Instant::now() + Duration::from_secs(16);
    while !fixture.join("ready").exists() {
        if let Some(status) = child.try_wait().unwrap() {
            panic!("dono terminou cedo: {status}")
        }
        if Instant::now() >= deadline {
            let _ = child.kill();
            child.wait().unwrap();
            panic!("dono não confirmou a preparação")
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let before = site.bytes();
    // Conferir o descritor real antes da perda. Em Linux nunca há entrada.
    let files = fs::read_dir(&site.root)
        .unwrap()
        .collect::<Result<Vec<_>, _>>()
        .unwrap();
    let occupied = if point == "first" { 1 } else { 2 };
    let names = files.iter().all(|entry| {
        if cfg!(windows) && entry.file_name() == "scratch.active" {
            return fs::File::open(entry.path()).is_err();
        }
        entry.file_name().to_string_lossy().starts_with("scratch-")
            && entry
                .metadata()
                .is_ok_and(|m| m.is_file() && m.len() == SLOT_BYTES as u64)
            && fs::File::open(entry.path()).is_err()
    });
    let second_open = ScratchQueue::open(&site.path, &site.root);
    child.kill().unwrap();
    let status = child.wait().unwrap();
    assert!(!status.success() && status.code() != Some(76));
    assert!(names && second_open.is_err());
    assert_eq!(files.len(), if cfg!(windows) { occupied + 1 } else { 0 });
    assert_eq!(before, site.bytes());
    site.empty();

    let mut store = site.open();
    assert_eq!(store.reserved_bytes(), 0);
    assert_eq!(
        store.jobs()[0].state,
        if point == "first" {
            State::Succeeded
        } else {
            State::Interrupted
        }
    );
    assert_eq!(store.jobs()[1].state, State::Interrupted);
    assert_eq!(store.jobs()[2].state, State::Queued);
    let at_review = site.bytes();
    assert!(store.start(&[(2, b"new")]).is_err());
    let id = AttemptId {
        job_id: 2,
        attempt: 1,
    };
    let observed = store.review(id).unwrap();
    assert!(store
        .retry(&[(&observed, ProcessCleanup::Unconfirmed)])
        .is_err());
    assert_eq!(site.bytes(), at_review);
    let evidence = if let Some(exit) = child.try_wait().unwrap() {
        assert_eq!(exit, status);
        EMPTY
    } else {
        ProcessCleanup::Unconfirmed
    };
    store.retry(&[(&observed, evidence)]).unwrap();
    let resumed = store.start(&[(2, b"new")]).unwrap();
    assert_eq!(resumed[0].id().attempt, 2);
    store.append(&resumed[0], b"new").unwrap();
    assert_eq!(
        store.finish(&resumed[0], Finish::Verify, EMPTY).unwrap(),
        Some(3)
    );
    site.idle();
    assert_eq!(store.jobs()[2].state, State::Queued);
}

#[test]
fn forced_loss_releases_exactly_the_private_capacity_and_never_restarts() {
    let _capacity = crate::scratch::capacity();
    if let Ok(point) = std::env::var(OWNER_MODE) {
        die_with_slots(&point)
    }
    for point in ["start", "partial", "first"] {
        forced_loss(point);
    }
}

#[test]
fn unknown_entry_or_replaced_root_never_becomes_a_cleanup_target() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let foreign = site.root.join("scratch-unknown");
    fs::write(&foreign, b"preserve").unwrap();
    assert!(matches!(
        ScratchQueue::create(&site.path, &site.root),
        Err(ScratchError::UnexpectedEntry)
    ));
    assert!(!site.path.exists());
    fs::remove_file(&foreign).unwrap();
    let mut store = site.create();
    store.submit(&["job"]).unwrap();
    let refs = store.start(&[(1, b"abc")]).unwrap();
    store.append(&refs[0], b"a").unwrap();
    let during = site.bytes();
    fs::write(&foreign, b"preserve").unwrap();
    assert!(store.append(&refs[0], b"bc").is_err());
    assert!(store.finish(&refs[0], Finish::Cancelled, EMPTY).is_err());
    drop(store);
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    assert_eq!(fs::read(&foreign).unwrap(), b"preserve");
    assert_eq!(site.bytes(), during);
    assert_eq!(fs::read_dir(&site.root).unwrap().count(), 1);
    fs::rename(&site.root, site.root.with_file_name("original")).unwrap();
    fs::create_dir(&site.root).unwrap();
    assert!(matches!(
        ScratchQueue::open(&site.path, &site.root),
        Err(ScratchError::Queue(QueueError::BindingMismatch))
    ));
    assert_eq!(site.bytes(), during);
}

#[test]
fn attempt_from_a_different_host_queue_cannot_contribute_bytes() {
    let _capacity = crate::scratch::capacity();
    let mut stores = [Site::new(), Site::new()].map(|site| {
        let mut store = site.create();
        store.submit(&["same"]).unwrap();
        let item = store.start(&[(1, b"one")]).unwrap().pop().unwrap();
        (site, store, item)
    });
    let [(_, first, original), (_, second, other)] = &mut stores;
    assert!(first.append(other, b"one").is_err());
    assert!(first.finish(other, Finish::Interrupted, EMPTY).is_err());
    first.append(original, b"one").unwrap();
    second.append(other, b"one").unwrap();
    for (store, item) in [(first, original), (second, other)] {
        assert_eq!(store.finish(item, Finish::Verify, EMPTY).unwrap(), Some(3));
    }
}

#[test]
fn same_directory_rejects_another_queue_even_while_visibly_empty() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    let other = site.path.with_extension("second");
    assert!(ScratchQueue::create(&other, &site.root).is_err());
    assert!(!other.exists());
    store.submit(&["only"]).unwrap();
    let refs = store.start(&[(1, b"ok")]).unwrap();
    assert!(ScratchQueue::create(&other, &site.root).is_err());
    assert!(!other.exists());
    store.finish(&refs[0], Finish::Interrupted, EMPTY).unwrap();
    drop(store);
    site.empty();
    let next = ScratchQueue::create(&other, &site.root).unwrap();
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    drop(next);
    assert_eq!(site.open().jobs()[0].state, State::Interrupted);
}

#[test]
fn abandonment_is_explicit_atomic_bound_to_the_review_and_terminal() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store.submit(&["a", "b", "waiting"]).unwrap();
    let refs = store.start(&[(1, b"a"), (2, b"b")]).unwrap();
    drop(store);
    let mut store = site.open();
    let a = store.review(refs[0].id()).unwrap();
    assert_eq!(a.id(), refs[0].id());
    assert!(store
        .review(AttemptId {
            job_id: 3,
            attempt: 0
        })
        .is_err());
    assert!(store
        .review(AttemptId {
            job_id: 1,
            attempt: 2
        })
        .is_err());
    store.submit(&["next"]).unwrap();
    let b = store.review(refs[1].id()).unwrap();
    let before = site.bytes();
    assert!(store.abandon(&[]).is_err());
    assert!(store.abandon(&[&b, &b]).is_err());
    assert!(store.abandon(&[&b, &a]).is_err());
    assert!(store.retry(&[(&b, EMPTY), (&a, EMPTY)]).is_err());
    drop(store);
    let mut store = site.open();
    let current = store.review(refs[0].id()).unwrap();
    assert!(store.abandon(&[&current, &b]).is_err());
    assert_eq!(site.bytes(), before);
    let second = store.review(refs[1].id()).unwrap();
    assert!(store
        .retry(&[(&second, ProcessCleanup::Unconfirmed)])
        .is_err());
    store.abandon(&[&second, &current]).unwrap();
    assert!(store.retry(&[(&second, EMPTY)]).is_err());
    assert!(store.abandon(&[&current]).is_err());
    assert!(store.review(refs[0].id()).is_err());
    drop(store);
    site.empty();
    let store = site.open();
    assert_eq!(
        store
            .jobs()
            .iter()
            .map(|j| (j.state, j.attempts))
            .collect::<Vec<_>>(),
        [
            (State::Cancelled, 1),
            (State::Cancelled, 1),
            (State::Queued, 0),
            (State::Queued, 0)
        ]
    );
}

#[test]
fn a_transient_change_invalidates_the_opening_even_if_the_bytes_return() {
    let _capacity = crate::scratch::capacity();
    for document in [false, true] {
        let site = Site::new();
        let mut store = site.create();
        store.submit(&["job"]).unwrap();
        let item = store.start(&[(1, b"job")]).unwrap().pop().unwrap();
        drop(store);
        let mut store = site.open();
        let review = store.review(item.id()).unwrap();
        let old = site.bytes();
        let foreign = site.root.join("unowned");
        if document {
            fs::write(&site.path, b"invalid").unwrap();
        } else {
            fs::write(&foreign, b"preserve").unwrap();
        }
        assert!(store.retry(&[(&review, EMPTY)]).is_err());
        if document {
            fs::write(&site.path, &old).unwrap();
        } else {
            assert_eq!(fs::read(&foreign).unwrap(), b"preserve");
            fs::remove_file(foreign).unwrap();
        }
        assert!(matches!(
            store.abandon(&[&review]),
            Err(ScratchError::Queue(QueueError::ReopenRequired))
        ));
        assert!(store.retry(&[(&review, EMPTY)]).is_err());
        assert_eq!(site.bytes(), old);
        drop(store);
        let mut store = site.open();
        assert!(store.abandon(&[&review]).is_err());
        let next = store.review(item.id()).unwrap();
        store.abandon(&[&next]).unwrap();
    }
}

#[test]
fn damaged_or_noncanonical_documents_are_never_rewritten_during_recovery() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store.submit(&["a"]).unwrap();
    drop(store.start(&[(1, b"a")]).unwrap());
    drop(store);
    let original = String::from_utf8(site.bytes()).unwrap();
    for broken in [
        original.replace("scratch-roundtrip", "fixture-echo"),
        original.replacen("\t2\t", "\t1\t", 1),
        original.replace("\trunning\t1\n", "\trunning\t01\n"),
        original.replace("\trunning\t1\n", "\trunning\t0\n"),
        original.replace("\trunning\t1\n", "\trunning\t1000\n"),
        original.replace("\trunning\t1\n", "\trunning\t1001\n"),
        original.replace('\n', "\r\n"),
        original.trim_end().to_owned(),
        (2..=MAX_SLOTS + 1).fold(original.clone(), |mut doc, id| {
            doc.push_str(&format!("{id}\ta{id}\tscratch-roundtrip\trunning\t1\n"));
            doc
        }),
    ] {
        assert_ne!(broken, original);
        fs::write(&site.path, &broken).unwrap();
        assert!(ScratchQueue::open(&site.path, &site.root).is_err());
        assert_eq!(site.bytes(), broken.as_bytes());
        site.empty();
    }
    fs::write(&site.path, &original).unwrap();
    let store = site.open();
    assert_eq!(store.jobs()[0].state, State::Interrupted);
}

#[test]
fn waiting_cancellation_checks_the_attempt_and_never_takes_a_running_reservation() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store.submit(&["hold", "pending", "retry"]).unwrap();
    let first = store.start(&[(1, b"hold")]).unwrap();
    let pending = AttemptId {
        job_id: 2,
        attempt: 0,
    };
    let before = site.bytes();
    assert!(store.cancel_waiting(&[pending, first[0].id()]).is_err());
    assert!(store.cancel_waiting(&[pending, pending]).is_err());
    assert_eq!(site.bytes(), before);
    store.cancel_waiting(&[pending]).unwrap();
    assert_eq!(store.reserved_bytes(), SLOT_BYTES);
    let next = store.start(&[(3, b"retry")]).unwrap();
    store.finish(&next[0], Finish::Interrupted, EMPTY).unwrap();
    assert!(store.cancel_waiting(&[next[0].id()]).is_err());
    let review = store.review(next[0].id()).unwrap();
    store.retry(&[(&review, EMPTY)]).unwrap();
    assert!(store
        .cancel_waiting(&[AttemptId {
            job_id: 3,
            attempt: 0
        }])
        .is_err());
    store.cancel_waiting(&[next[0].id()]).unwrap();
    store.finish(&first[0], Finish::Failed, EMPTY).unwrap();
    assert_eq!(store.reserved_bytes(), 0);
    drop(store);
    assert_eq!(
        site.open()
            .jobs()
            .iter()
            .map(|j| j.state)
            .collect::<Vec<_>>(),
        [State::Failed, State::Cancelled, State::Cancelled]
    );
}

#[test]
fn an_old_well_formed_queue_cannot_resurrect_a_completed_delivery_after_owner_loss() {
    let _capacity = crate::scratch::capacity();
    for replace in [false, true] {
        let site = Site::new();
        let mut store = site.create();
        store.submit(&["finished", "other"]).unwrap();
        let queued = site.bytes();
        let item = store.start(&[(1, b"first")]).unwrap().pop().unwrap();
        let running = site.bytes();
        store.append(&item, b"first").unwrap();
        store.finish(&item, Finish::Verify, EMPTY).unwrap();
        drop(store);
        let completed = site.bytes();
        for old in [queued, running] {
            if replace {
                let restored = site.path.with_extension("restore");
                fs::write(&restored, &old).unwrap();
                fs::rename(&restored, &site.path).unwrap();
            } else {
                fs::write(&site.path, &old).unwrap();
            }
            assert!(ScratchQueue::open(&site.path, &site.root).is_err());
            assert_eq!(site.bytes(), old);
            site.empty();
        }
        if !replace {
            fs::write(&site.path, &completed).unwrap();
            let store = site.open();
            assert_eq!(store.jobs()[0].state, State::Succeeded);
            assert_eq!(store.jobs()[1].state, State::Queued);
        }
    }
}

#[test]
fn losing_the_scratch_document_does_not_make_its_name_a_new_simple_queue() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let mut store = site.create();
    store.submit(&["first"]).unwrap();
    drop(store);
    let record = site.path.with_extension("checkpoint.lock");
    let before = fs::read(&record).unwrap();
    let saved = site.path.with_extension("original");
    fs::rename(&site.path, &saved).unwrap();
    assert!(Queue::open(&site.path).is_err());
    assert!(Queue::create_simple(&site.path).is_err());
    assert!(Queue::create_tracked(&site.path, &site.root).is_err());
    assert!(!site.path.exists());
    let other = b"biolab-queue\t1\n1\tother\tfixture\trunning\t1\n";
    fs::write(&site.path, other).unwrap();
    assert!(Queue::open(&site.path).is_err());
    assert!(Queue::review_reopening(&site.path).is_err());
    assert_eq!(site.bytes(), other);
    assert_eq!(fs::read(&record).unwrap(), before);
    fs::remove_file(&site.path).unwrap();
    let alias = site.path.with_extension("alt");
    drop(Queue::create_tracked(&alias, &site.root).unwrap());
    fs::copy(&alias, &site.path).unwrap();
    assert!(Queue::open_tracked(&site.path).is_err());
    assert_eq!(site.bytes(), fs::read(alias).unwrap());
    fs::remove_file(&site.path).unwrap();
    fs::rename(saved, &site.path).unwrap();
    assert_eq!(site.open().jobs()[0].key, "first");
}

#[test]
fn checkpoint_must_be_present_private_bounded_and_current_before_any_recovery() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let record = site.path.with_extension("checkpoint.lock");
    fs::write(&record, b"owned-by-another-queue").unwrap();
    assert!(ScratchQueue::create(&site.path, &site.root).is_err());
    assert_eq!(fs::read(&record).unwrap(), b"owned-by-another-queue");
    assert!(!site.path.exists() && !site.path.with_extension("lock").exists());
    fs::remove_file(&record).unwrap();
    let mut store = site.create();
    store.submit(&["initial"]).unwrap();
    let previous = fs::read(&record).unwrap();
    let active = store.start(&[(1, b"unpublished")]).unwrap();
    let expected = fs::read(&record).unwrap();
    let before = site.bytes();
    fs::write(&record, &previous).unwrap();
    assert!(store.append(&active[0], b"unpublished").is_err());
    fs::write(&record, &expected).unwrap();
    assert!(store.append(&active[0], b"unpublished").is_err());
    drop(store);
    fs::remove_file(&record).unwrap();
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    assert!(!record.exists());
    for bytes in [
        previous,
        expected[1..].to_vec(),
        expected[..expected.len() - 1].to_vec(),
        [expected.as_slice(), expected.as_slice()].concat(),
        vec![0; 4 * 1024 * 1024 + 1024],
    ] {
        fs::write(&record, &bytes).unwrap();
        assert!(ScratchQueue::open(&site.path, &site.root).is_err());
        assert_eq!(site.bytes(), before);
        assert_eq!(fs::read(&record).unwrap(), bytes);
        site.empty();
    }
    fs::write(&record, &expected).unwrap();
    let alias = site.path.with_extension("alias");
    fs::hard_link(&record, &alias).unwrap();
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    assert_eq!(site.bytes(), before);
    assert_eq!(fs::read(&alias).unwrap(), expected);
    fs::remove_file(alias).unwrap();
    assert!(Queue::open(&record).is_err());
    assert_eq!(site.open().jobs()[0].state, State::Interrupted);
}

#[test]
fn another_queue_or_a_replaced_record_cannot_complete_the_current_attempt() {
    let _capacity = crate::scratch::capacity();
    let site = Site::new();
    let record = site.path.with_extension("checkpoint.lock");
    let mut store = site.create();
    store.submit(&["first"]).unwrap();
    let delivery = store.start(&[(1, b"original")]).unwrap();
    store.append(&delivery[0], b"original").unwrap();
    let before = site.bytes();
    let original = fs::read(&record).unwrap();
    let restore = site.path.with_extension("replacement");
    fs::write(&restore, &original).unwrap();
    fs::rename(&restore, &record).unwrap();
    assert!(store.finish(&delivery[0], Finish::Verify, EMPTY).is_err());
    assert_eq!(site.bytes(), before);
    drop(store);
    let other = Site::new();
    let mut separate = other.create();
    separate.submit(&["first"]).unwrap();
    separate.start(&[(1, b"original")]).unwrap();
    drop(separate);
    fs::copy(other.path.with_extension("checkpoint.lock"), &record).unwrap();
    assert!(ScratchQueue::open(&site.path, &site.root).is_err());
    assert_eq!(site.bytes(), before);
    assert_eq!(other.open().jobs()[0].state, State::Interrupted);
}
