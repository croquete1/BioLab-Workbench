//! Duas reservas no mesmo volume e um único teto de conteúdo. O processo
//! do supervisor e o dono da fila podem desaparecer em qualquer ordem.
#[path = "shared/batch.rs"]
mod batch;
#[path = "shared/commands.rs"]
mod commands;
#[path = "shared/continuity.rs"]
mod continuity;
#[path = "shared/live.rs"]
mod live;
#[path = "shared/outcomes.rs"]
mod outcomes;
use super::super::limits::probe_in;
use super::{
    check_publication, contract, exited, fixture_command, kill_storage, receive, receive_end,
    send_frame, AttemptId, ChildGuard, EchoQueue, Store, TaskWorkspace, CHILD, EMPTY,
    MAX_RESERVED_BYTES, MAX_SLOTS, SLOT_BYTES,
};
use biolab_core::queue::scratch::{echo::SHARED_QUEUE_SLOTS, ScratchError, ScratchQueue};
use biolab_core::workspace::WorkspaceError;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Stdio;

const CASE: &str =
    "contracts::disposable::shared::both_loss_orders_release_only_their_own_part_of_the_volume";

fn volume(folder: &Path) -> PathBuf {
    #[cfg(target_os = "linux")]
    if let Some(value) = std::env::var_os("BIOLAB_TEST_ECHO_TMPFS") {
        assert_eq!(value, "2097152");
        return PathBuf::from("/scratch/shared");
    }
    folder.join("shared")
}

fn prepare(supplemental: bool) -> Store {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "joint").unwrap();
    let queue = owner.path().join("state");
    let ordinary = owner.path().join("shared");
    let parent = if supplemental {
        volume(owner.path())
    } else {
        ordinary.clone()
    };
    let root = parent.join("slots");
    if parent == ordinary {
        fs::create_dir(&parent).unwrap();
        fs::create_dir(&root).unwrap();
        fs::create_dir(parent.join("delivery")).unwrap();
    }
    let store = Store {
        _owner: owner,
        queue,
        root,
    };
    measure(&store, 0, 0);
    store
}

fn data(store: &Store) -> &Path {
    store.root.parent().unwrap()
}

fn open(store: &Store) -> EchoQueue {
    EchoQueue::open_shared(&store.queue, data(store), &contract()).unwrap()
}

fn create(store: &Store) -> EchoQueue {
    let mut queue = EchoQueue::create_shared(&store.queue, data(store), &contract()).unwrap();
    let keys = (1..=MAX_SLOTS)
        .map(|id| format!("joint-{id}"))
        .collect::<Vec<_>>();
    queue
        .submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())
        .unwrap();
    queue
}

fn measure(store: &Store, slots: usize, writers: usize) {
    let delivery = data(store).join("delivery");
    let total = (slots + writers) * SLOT_BYTES;
    assert!(writers <= 1 && slots <= SHARED_QUEUE_SLOTS && total <= MAX_RESERVED_BYTES);
    if slots == 0 {
        store.empty();
    }
    if writers == 0 {
        assert_eq!(fs::read_dir(&delivery).unwrap().count(), 0);
    }
    #[cfg(windows)]
    {
        let mut files = std::collections::BTreeSet::new();
        let mut volumes = std::collections::BTreeSet::new();
        let mut measured = 0;
        for (root, count) in [(&store.root, slots), (&delivery, writers)] {
            if count > 0 {
                let rows = super::measure::sample(root).unwrap();
                assert_eq!(rows.len(), count);
                for row in rows {
                    volumes.insert(row.volume);
                    assert!(files.insert((row.volume, row.index)));
                    assert_eq!(row.bytes, SLOT_BYTES as u64);
                    measured += row.bytes;
                }
            }
        }
        assert_eq!(volumes.len(), usize::from(total > 0));
        assert_eq!(measured, total as u64);
    }
    #[cfg(target_os = "linux")]
    {
        // Na bateria comum os dois donos medem st_blocks nos seus descritores.
        store.empty();
        assert_eq!(fs::read_dir(&delivery).unwrap().count(), 0);
        if data(store) == Path::new("/scratch/shared") {
            use std::os::unix::fs::OpenOptionsExt;
            let output = fixture_command("observe_slots.py", "volume")
                .current_dir(data(store))
                .output()
                .unwrap();
            assert!(output.status.success());
            let bytes = u64::from_be_bytes(output.stdout.try_into().unwrap());
            assert_eq!(bytes, total as u64);
            if total == MAX_RESERVED_BYTES {
                const TMPFILE_EXCLUSIVE_NOFOLLOW: i32 = 0o20200000 | 0o200 | 0o400000;
                let mut extra = fs::OpenOptions::new()
                    .write(true)
                    .custom_flags(TMPFILE_EXCLUSIVE_NOFOLLOW)
                    .mode(0o600)
                    .open(data(store))
                    .unwrap();
                assert_eq!(extra.write_all(b"x").unwrap_err().raw_os_error(), Some(28));
            }
        }
    }
}

fn reserve_and_wait() -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", CASE]));
    let mut queue =
        EchoQueue::open_shared(Path::new("state"), &volume(Path::new(".")), &contract()).unwrap();
    let ids = (1..=SHARED_QUEUE_SLOTS as u64).collect::<Vec<_>>();
    let mut reserved = queue.start(&ids).unwrap();
    let request = queue.issue(&mut reserved[0]).unwrap();
    assert!(queue.issue(&mut reserved[1]).is_err());
    let mut frame = Vec::new();
    biolab_core::exchange_io::write_request("1", queue.descriptor(), &request, &mut frame).unwrap();
    send_frame(&frame)
}

#[test]
fn both_loss_orders_release_only_their_own_part_of_the_volume() {
    let capacity = crate::contracts::disposable::schedule::full();
    if std::env::var(CHILD).as_deref() == Ok("active") {
        reserve_and_wait();
    }
    for owner_first in [true, false] {
        loss(&capacity, owner_first);
    }
}

fn shared_witness(delivery: &Path) -> ChildGuard {
    ChildGuard(Some(
        fixture_command("echo_loss.py", "watch-shared")
            .current_dir(delivery)
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ))
}

// O filho ocupa as 31 parcelas da fila e a da entrega. Exigir os quatro
// grupos antes de preparar o cenário e iniciar qualquer relógio da prova.
type FullCapacity = [std::sync::MutexGuard<'static, ()>; 4];

fn start_owner(_capacity: &FullCapacity, folder: &Path) -> (ChildGuard, Vec<u8>) {
    super::start_owner(CASE, folder)
}

fn loss(capacity: &FullCapacity, owner_first: bool) {
    let store = prepare(true);
    let mut initial = create(&store);
    let folder = store.queue.parent().unwrap();
    let delivery = data(&store).join("delivery");
    let mut witness = shared_witness(&delivery);
    let child = witness.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = initial.watch_next(1, child).unwrap();
    drop(initial);
    let (mut owner, message) = start_owner(capacity, folder);
    let owner = owner.0.as_mut().unwrap();
    measure(&store, SHARED_QUEUE_SLOTS, 0);
    input.write_all(&message).unwrap();
    input.flush().unwrap();
    let mut signal = receive("entrega partilhada", move || signal.read_ready());
    watch.ready(&mut signal).unwrap();
    assert!(owner.try_wait().unwrap().is_none());
    measure(&store, SHARED_QUEUE_SLOTS, 1);
    // Um segundo supervisor não pode obter uma segunda reserva, nem
    // sequer durante o intervalo entre a perda do dono e a reabertura.
    if owner_first {
        kill_storage(owner, &store);
        measure(&store, 0, 1);
        let mut reopened = open(&store);
        let unchanged = store.pair();
        assert!(reopened.start(&[MAX_SLOTS as u64]).is_err());
        assert_eq!(unchanged, store.pair());
    }
    let mut extra = ChildGuard(Some(
        fixture_command("echo_probe.py", "shared")
            .current_dir(&delivery)
            .spawn()
            .unwrap(),
    ));
    extra
        .0
        .as_mut()
        .unwrap()
        .stdin
        .take()
        .unwrap()
        .write_all(&message[4..])
        .unwrap();
    let denied = crate::finish_before(extra, std::time::Duration::from_secs(5));
    assert_eq!(denied.status.code(), Some(24));
    assert!(denied.stdout.is_empty());
    let (status, channels) = receive_end(&mut watch, signal, input, b"C\0\0\0\x01");
    assert!(status.success());
    watch.finish(channels).unwrap();
    if !owner_first {
        measure(&store, SHARED_QUEUE_SLOTS, 0);
        kill_storage(owner, &store);
    }
    measure(&store, 0, 0);
    let mut queue = open(&store);
    let id = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    let review = queue.review(id).unwrap();
    queue
        .retry_watched(&mut [(&review, &mut watch, EMPTY)])
        .unwrap();
    let mut retry = queue.start(&[1]).unwrap().pop().unwrap();
    let receipt = live::succeed(&store, &mut queue, &mut retry);
    assert_eq!(receipt.request_id, 2);
    assert_eq!(receipt.captured_bytes, Some(SLOT_BYTES as u64));
    drop(queue);
    measure(&store, 0, 0);
    let summary = check_publication(&store.pair()).unwrap().unwrap();
    assert!(summary.echo && summary.shared);
    assert_eq!(
        (summary.succeeded, summary.queued, summary.interrupted),
        (1, 1, SHARED_QUEUE_SLOTS - 1)
    );
}

#[test]
fn loss_decisions_require_the_same_shared_directories_as_the_interrupted_batch() {
    let _capacity = crate::contracts::disposable::capacity();
    for abandon in [false, true] {
        let store = prepare(false);
        let mut queue = create(&store);
        let attempts = queue.start(&[1, 2]).unwrap();
        drop(queue);
        let mut restored = open(&store);
        let first = restored.review(attempts[0].id()).unwrap();
        let second = restored.review(attempts[1].id()).unwrap();
        let before = store.pair();
        let delivery = data(&store).join("delivery");
        let saved = store.queue.with_file_name("saved");
        fs::rename(&delivery, &saved).unwrap();
        fs::create_dir(&delivery).unwrap();
        if abandon {
            assert!(restored.abandon(&[&first, &second]).is_err());
        } else {
            assert!(restored.review(attempts[0].id()).is_err());
        }
        assert_eq!(store.pair(), before);
        fs::remove_dir(&delivery).unwrap();
        fs::rename(saved, &delivery).unwrap();
        assert!(restored.abandon(&[&first, &second]).is_err());
        drop(restored);
        let mut fresh = open(&store);
        assert!(fresh.abandon(&[&first, &second]).is_err());
        assert_eq!(store.pair(), before);
        let decisions = attempts
            .iter()
            .map(|a| fresh.review(a.id()).unwrap())
            .collect::<Vec<_>>();
        fresh.abandon(&[&decisions[0], &decisions[1]]).unwrap();
        assert!(fresh.jobs()[..2]
            .iter()
            .all(|job| job.state == super::State::Cancelled && job.attempts == 1));
        assert!(fresh.jobs()[2..]
            .iter()
            .all(|job| job.state == super::State::Queued && job.attempts == 0));
        drop(fresh);
        measure(&store, 0, 0);
    }
}

#[test]
fn the_extra_slot_cannot_be_spent_by_the_queue_or_downgraded_by_reopening() {
    let _capacity = crate::contracts::disposable::schedule::full();
    let store = prepare(false);
    let mut queue = create(&store);
    let before = store.pair();
    let ids = (1..=MAX_SLOTS as u64).collect::<Vec<_>>();
    assert!(matches!(
        queue.start(&ids),
        Err(ScratchError::Storage(WorkspaceError::QuotaExceeded))
    ));
    assert_eq!(store.pair(), before);
    let mut attempts = queue.start(&ids[..SHARED_QUEUE_SLOTS]).unwrap();
    // A parcela da entrega permanece reservada antes de emitir o pedido.
    let outside = Store::new();
    let mut separate = outside.create();
    separate.submit(&["outside"]).unwrap();
    let original = outside.pair();
    assert!(matches!(
        separate.start(&[1]),
        Err(ScratchError::Storage(WorkspaceError::QuotaExceeded))
    ));
    assert_eq!(outside.pair(), original);
    drop(separate);
    outside.empty();
    let running = store.pair();
    assert!(queue.start(&ids[SHARED_QUEUE_SLOTS..]).is_err());
    assert_eq!(store.pair(), running);
    let path = data(&store).join("delivery");
    let unrelated = data(&store).join("unrelated");
    fs::write(&unrelated, b"preserve").unwrap();
    assert!(matches!(
        queue.issue(&mut attempts[0]),
        Err(ScratchError::UnexpectedEntry)
    ));
    assert_eq!(fs::read(&unrelated).unwrap(), b"preserve");
    fs::remove_file(unrelated).unwrap();
    let foreign = path.join("foreign");
    fs::write(&foreign, b"preserve").unwrap();
    assert!(queue.issue(&mut attempts[0]).is_err());
    assert_eq!(fs::read(&foreign).unwrap(), b"preserve");
    fs::remove_file(foreign).unwrap();
    queue.issue(&mut attempts[0]).unwrap();
    assert!(queue.issue(&mut attempts[1]).is_err());
    drop(queue);
    assert!(EchoQueue::open(&store.queue, &store.root, &contract()).is_err());
    assert!(ScratchQueue::open(&store.queue, &store.root).is_err());
    let previous = store.queue.with_file_name("previous");
    fs::rename(&path, &previous).unwrap();
    fs::create_dir(&path).unwrap();
    assert!(EchoQueue::open_shared(&store.queue, data(&store), &contract()).is_err());
    assert_eq!(store.pair(), running);
    fs::rename(&path, store.queue.with_file_name("other")).unwrap();
    fs::rename(previous, path).unwrap();
    assert!(open(&store)
        .jobs()
        .iter()
        .take(SHARED_QUEUE_SLOTS)
        .all(|job| job.state == super::State::Interrupted));
    measure(&store, 0, 0);
}

#[test]
fn an_active_supervisor_blocks_a_premature_completion_and_a_second_delivery() {
    let _capacity = crate::contracts::disposable::capacity();
    use biolab_core::queue::fixture::Completion;

    let store = prepare(false);
    let mut queue = create(&store);
    let directory = data(&store).join("delivery");
    let mut witness = shared_witness(&directory);
    let child = witness.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = queue.watch_next(1, child).unwrap();
    let mut batch = queue.start(&[1, 2]).unwrap();
    let mut signal = super::send_request(&mut queue, &mut batch[0], &mut input, signal);
    watch.ready(&mut signal).unwrap();
    let unchanged = store.pair();
    assert!(queue
        .complete(&mut batch[0], EMPTY, Completion::LaunchFailed)
        .is_err());
    assert!(queue.issue(&mut batch[1]).is_err());
    assert!(queue.start(&[3]).is_err());
    assert_eq!(store.pair(), unchanged);
    let (status, channels) = receive_end(&mut watch, signal, input, b"C\0\0\0\x01");
    assert!(status.success());
    watch.finish(channels).unwrap();
    assert!(queue
        .complete(&mut batch[0], EMPTY, Completion::LaunchFailed)
        .is_err());
    assert!(queue
        .complete(&mut batch[0], EMPTY, Completion::Interrupted(status))
        .is_err());
    let receipt = queue
        .interrupt_watched(&mut batch[0], EMPTY, &mut watch)
        .unwrap();
    assert_eq!(receipt.state, super::State::Interrupted);
    assert_eq!(
        live::succeed(&store, &mut queue, &mut batch[1]).state,
        super::State::Succeeded
    );
    drop(queue);
    measure(&store, 0, 0);
}

#[test]
fn even_a_live_shared_witness_for_another_delivery_directory_is_rejected() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let other = prepare(false);
    let mut queue = create(&store);
    let mut witness = shared_witness(&data(&other).join("delivery"));
    let child = witness.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (watch, signal) = queue.watch_next(1, child).unwrap();
    let mut active = queue.start(&[1]).unwrap().pop().unwrap();
    let request = queue.issue(&mut active).unwrap();
    let mut frame = Vec::new();
    biolab_core::exchange_io::write_request("1", queue.descriptor(), &request, &mut frame).unwrap();
    input
        .write_all(&u32::try_from(frame.len()).unwrap().to_be_bytes())
        .unwrap();
    input.write_all(&frame).unwrap();
    input.flush().unwrap();
    // Manter o leitor até ao fim. A recusa tem de depender da pasta
    // divergente, mesmo com recibo válido e saída zero na outra pasta.
    let (wrong, mut rejected) = receive("notificação de outra pasta", move || {
        let mut signal = signal;
        Ok((signal.receive_ready().err(), signal))
    });
    assert_eq!(wrong.unwrap().kind(), std::io::ErrorKind::Other);
    assert!(rejected.receive_ready().is_err());
    measure(&other, 0, 1);
    drop(queue);
    drop(watch);
    input.write_all(b"C\0\0\0\x01").unwrap();
    drop(input);
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(30);
    let status = loop {
        if let Some(status) = child.try_wait().unwrap() {
            break status;
        }
        assert!(std::time::Instant::now() < deadline);
        std::thread::sleep(std::time::Duration::from_millis(5));
    };
    assert!(status.success());
    assert!(rejected.read_end().is_err());
    let mut queue = open(&store);
    let review = queue.review(active.id()).unwrap();
    assert!(queue.retry(&[(&review, EMPTY)]).is_err());
    queue.abandon(&[&review]).unwrap();
    drop(queue);
    measure(&store, 0, 0);
    measure(&other, 0, 0);
}

#[test]
fn a_reply_obtained_in_another_directory_cannot_complete_a_shared_attempt() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let other = prepare(false);
    let mut queue = create(&store);
    let mut active = queue.start(&[1]).unwrap().pop().unwrap();
    let request = queue.issue(&mut active).unwrap();
    let before = store.pair();
    let result = probe_in(
        queue.descriptor(),
        &request,
        "shared",
        &data(&other).join("delivery"),
    );
    assert!(result.status.success());
    assert!(queue.complete(&mut active, EMPTY, exited(&result)).is_err());
    assert_eq!(store.pair(), before);
    assert_eq!(queue.reserved_bytes(), SLOT_BYTES);
    drop(queue);
    measure(&store, 0, 0);
    measure(&other, 0, 0);
    assert_eq!(open(&store).jobs()[0].state, super::State::Interrupted);
}
