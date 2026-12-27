//! Provas com um só registo de estado. Apenas o observador conhece o processo.
use super::limits::{probe, BOUNDED};
use super::{State, EMPTY};
use crate::{finish_before, fixture_command, ChildGuard, Invocation};
use biolab_core::exchange::{encode_response, Request, Response, Status};
use biolab_core::queue::fixture::{Completion, Reply};
use biolab_core::queue::scratch::{
    check_publication, describe_document,
    echo::{EchoContract, EchoQueue},
    Publication, ScratchQueue, MAX_RESERVED_BYTES, MAX_SLOTS, SLOT_BYTES,
};
use biolab_core::queue::{ProcessCleanup, Queue};
use biolab_core::recovery::AttemptId;
use biolab_core::workspace::TaskWorkspace;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{self, Command, Stdio};
use std::time::Duration;

struct Store {
    _owner: TaskWorkspace,
    queue: PathBuf,
    root: PathBuf,
}

#[cfg(windows)]
mod measure {
    use biolab_core::queue::scratch::{allocation::Allocation, MAX_SLOTS};
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/observe_slots.rs"
    ));
}

fn contract() -> EchoContract {
    let contract = EchoContract::parse("1", BOUNDED, BOUNDED).unwrap();
    #[cfg(windows)]
    let contract = contract.with_windows_meter(measure::sample);
    contract
}

impl Store {
    fn new() -> Self {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "single-queue").unwrap();
        let root = owner.path().join("slots");
        let queue = owner.path().join("state");
        fs::create_dir(&root).unwrap();
        Self {
            _owner: owner,
            queue,
            root,
        }
    }
    fn create(&self) -> EchoQueue {
        EchoQueue::create(&self.queue, &self.root, &contract()).unwrap()
    }
    fn open(&self) -> EchoQueue {
        EchoQueue::open(&self.queue, &self.root, &contract()).unwrap()
    }
    fn pair(&self) -> Vec<u8> {
        let mut bytes = fs::read(&self.queue).unwrap();
        bytes.extend_from_slice(b"===\n");
        bytes.extend(fs::read(self.queue.with_extension("checkpoint.lock")).unwrap());
        bytes
    }
    fn empty(&self) {
        assert_eq!(fs::read_dir(&self.root).unwrap().count(), 0);
    }
}

fn confirmed(queue: &EchoQueue, request: &Request) -> Invocation {
    let start = std::time::Instant::now();
    let result = probe(queue.descriptor(), request, "confined");
    assert!(
        result.status.success(),
        "eco sem confirmação após {:?} ({})",
        start.elapsed(),
        result.status
    );
    result
}

fn witnessed(receipt: &Invocation) {
    assert!(
        receipt.status.success() && !receipt.stdout_over_limit && receipt.stdout.is_empty(),
        "saída da testemunha inconclusiva ({})",
        receipt.status
    );
}

fn exited(result: &Invocation) -> Completion<'_> {
    Completion::Exited {
        exit: result.status,
        frame: Some(&result.stdout),
    }
}

fn frame(request: &Request) -> Vec<u8> {
    encode_response(
        request,
        &Response {
            request_id: request.request_id,
            status: Status::Ok,
            payload: request.payload.clone(),
        },
    )
}

#[test]
fn one_publication_binds_the_original_native_request_response_and_reserved_bytes() {
    let store = Store::new();
    let mut queue = store.create();
    assert_eq!(
        queue.submit(&["first", "second", "first"]).unwrap(),
        [1, 2, 1]
    );
    assert!(queue.start(&[2]).is_err());
    let mut active = queue.start(&[1, 2]).unwrap();
    assert_eq!(queue.reserved_bytes(), SLOT_BYTES * 2);
    assert!(queue.check_cancellation(&active[0]).is_err());
    let first = queue.issue(&mut active[0]).unwrap();
    let second = queue.issue(&mut active[1]).unwrap();
    assert!(queue.issue(&mut active[0]).is_err());
    assert_eq!((first.request_id, second.request_id), (1, 1001));
    assert_eq!(first.payload, second.payload);
    assert_eq!(first.payload.len(), SLOT_BYTES);
    let response = confirmed(&queue, &first);
    // Mesmos bytes, outro pedido. A resposta válida da primeira tentativa
    // não pode aprovar a segunda.
    let rejected = queue
        .complete(&mut active[1], EMPTY, exited(&response))
        .unwrap();
    assert_eq!(rejected.state, State::Failed);
    assert_eq!(rejected.captured_bytes, None);
    assert!(matches!(rejected.reply, Reply::Malformed(_)));
    assert_eq!(queue.reserved_bytes(), SLOT_BYTES);
    let done = queue
        .complete(&mut active[0], EMPTY, exited(&response))
        .unwrap();
    assert_eq!(done.state, State::Succeeded);
    assert_eq!(done.reply, Reply::Valid(Status::Ok));
    assert_eq!(done.captured_bytes, Some(SLOT_BYTES as u64));
    assert_eq!(queue.reserved_bytes(), 0);
    assert!(queue
        .complete(&mut active[0], EMPTY, exited(&response))
        .is_err());
    assert!(queue.check_cancellation(&active[0]).is_err());
    drop(queue);
    store.empty();
    let pair = store.pair();
    let summary = check_publication(&pair).unwrap().unwrap();
    assert!(summary.echo && summary.publication == Publication::Settled);
    assert_eq!(
        (summary.succeeded, summary.failed, summary.running),
        (1, 1, 0)
    );
    assert!(pair.len() < 2048);
    assert_eq!(store.open().jobs()[0].state, State::Succeeded);
}

#[test]
fn reopening_checks_the_resource_profile_and_original_artifact_before_recovery() {
    let text = std::str::from_utf8(BOUNDED).unwrap();
    for (from, to) in [
        ("fixture-adapter", "alternative"),
        ("1.2.3", "1.2.4"),
        ("cpu_threads\t1", "cpu_threads\t2"),
        ("memory_mib\t128", "memory_mib\t127"),
        ("disk_mib\t1", "disk_mib\t0"),
        ("timeout_s\t10", "timeout_s\t11"),
        ("vram_mib\t0", "vram_mib\t1"),
        ("network\tnone", "network\tlocal"),
    ] {
        let replacement = text.replace(from, to);
        assert_ne!(replacement, text);
        let b = replacement.as_bytes();
        assert!(EchoContract::parse("1", b, b).is_err());
    }
    let digest = text.lines().last().unwrap().split('\t').nth(1).unwrap();
    let other = text.replace(digest, &"a".repeat(64));
    assert!(EchoContract::parse("1", BOUNDED, other.as_bytes()).is_err());
    assert!(EchoContract::parse("2", BOUNDED, BOUNDED).is_err());
    assert!(EchoContract::parse("1", other.as_bytes(), other.as_bytes()).is_err());
    let store = Store::new();
    let mut queue = store.create();
    queue.submit(&["active"]).unwrap();
    let _reservation = queue.start(&[1]).unwrap();
    drop(queue);
    let before = store.pair();
    let record = store.queue.with_extension("checkpoint.lock");
    let original = fs::read_to_string(&store.queue).unwrap();
    let saved = fs::read_to_string(&record).unwrap();
    fs::write(&store.queue, original.replace(digest, &"a".repeat(64))).unwrap();
    fs::write(&record, saved.replace(digest, &"a".repeat(64))).unwrap();
    let wrong = store.pair();
    assert!(check_publication(&wrong).unwrap().is_some());
    assert!(EchoQueue::open(&store.queue, &store.root, &contract()).is_err());
    assert_eq!(store.pair(), wrong);
    fs::write(&store.queue, original).unwrap();
    fs::write(&record, saved).unwrap();
    assert!(ScratchQueue::open(&store.queue, &store.root).is_err());
    assert!(Queue::open(&store.queue).is_err());
    assert!(Queue::open_tracked(&store.queue).is_err());
    assert_eq!(store.pair(), before);
    let original = fs::read_to_string(&store.queue).unwrap();
    for broken in [
        original.replace(digest, ""),
        original.replace("\t2\t", "\t1\t"),
        original.replace("fixture-adapter", "scratch-roundtrip"),
    ] {
        assert_ne!(original, broken);
        assert!(describe_document(broken.as_bytes()).is_err());
    }
    assert_eq!(store.open().jobs()[0].state, State::Interrupted);
    let plain = Store::new();
    drop(ScratchQueue::create(&plain.queue, &plain.root).unwrap());
    assert!(EchoQueue::open(&plain.queue, &plain.root, &contract()).is_err());
}

#[test]
fn uncertainty_closes_the_positive_path_and_late_bytes_do_not_survive_retry() {
    let store = Store::new();
    let mut queue = store.create();
    queue
        .submit(&["pending", "launch", "stop", "waiting"])
        .unwrap();
    let mut attempts = queue.start(&[1, 2, 3]).unwrap();
    let request = queue.issue(&mut attempts[0]).unwrap();
    let result = confirmed(&queue, &request);
    let before = store.pair();
    assert!(queue
        .complete(&mut attempts[1], EMPTY, exited(&result))
        .is_err());
    assert!(queue
        .complete(
            &mut attempts[0],
            ProcessCleanup::ProcessesRemaining,
            exited(&result)
        )
        .is_err());
    assert!(queue
        .complete(&mut attempts[0], EMPTY, exited(&result))
        .is_err());
    assert_eq!(store.pair(), before);
    assert_eq!(queue.reserved_bytes(), 3 * SLOT_BYTES);
    queue.check_cancellation(&attempts[0]).unwrap();
    let interruption = queue
        .complete(
            &mut attempts[0],
            EMPTY,
            Completion::Interrupted(result.status),
        )
        .unwrap();
    assert_eq!(interruption.state, State::Interrupted);
    assert_eq!(interruption.captured_bytes, None);
    let launch = queue
        .complete(&mut attempts[1], EMPTY, Completion::LaunchFailed)
        .unwrap();
    assert_eq!(launch.state, State::Failed);
    let cancelled = queue.issue(&mut attempts[2]).unwrap();
    let stopped = probe(queue.descriptor(), &cancelled, "exit-nonzero");
    assert!(!stopped.status.success() && stopped.stdout.is_empty());
    let receipt = queue
        .complete(
            &mut attempts[2],
            EMPTY,
            Completion::Cancelled(stopped.status),
        )
        .unwrap();
    assert_eq!(receipt.state, State::Cancelled);
    assert_eq!(queue.reserved_bytes(), 0);
    let review = queue.review(interruption.id).unwrap();
    queue
        .cancel_waiting(&[AttemptId {
            job_id: 4,
            attempt: 0,
        }])
        .unwrap();
    assert!(queue.retry(&[(&review, EMPTY)]).is_err());
    let fresh = queue.review(interruption.id).unwrap();
    assert!(queue
        .retry(&[(&fresh, ProcessCleanup::Unconfirmed)])
        .is_err());
    queue.retry(&[(&fresh, EMPTY)]).unwrap();
    let mut next = queue.start(&[1]).unwrap().pop().unwrap();
    let second = queue.issue(&mut next).unwrap();
    assert_eq!(second.request_id, 2);
    let stale = queue.complete(&mut next, EMPTY, exited(&result)).unwrap();
    assert!(matches!(stale.reply, Reply::Malformed(_)));
    assert_eq!(stale.state, State::Failed);
    assert!(stale.captured_bytes.is_none());
    drop(queue);
    store.empty();
}

#[test]
fn max_batch_is_released_and_owner_loss_without_exit_evidence_allows_only_abandonment() {
    let store = Store::new();
    let mut queue = store.create();
    let keys = (1..=MAX_SLOTS + 1)
        .map(|id| format!("task-{id}"))
        .collect::<Vec<_>>();
    let ids = queue
        .submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())
        .unwrap();
    assert!(queue.start(&ids).is_err());
    let mut items = queue.start(&ids[..MAX_SLOTS]).unwrap();
    queue.issue(&mut items[0]).unwrap();
    assert_eq!(queue.reserved_bytes(), MAX_RESERVED_BYTES);
    assert!(queue.start(&ids[MAX_SLOTS..]).is_err());
    drop(queue);
    store.empty();
    let mut queue = store.open();
    assert!(queue.issue(&mut items[1]).is_err());
    assert!(queue.check_cancellation(&items[0]).is_err());
    assert!(queue
        .complete(&mut items[1], EMPTY, Completion::LaunchFailed)
        .is_err());
    let reviews = items
        .iter()
        .map(|item| queue.review(item.id()).unwrap())
        .collect::<Vec<_>>();
    let mut evidence = reviews.iter().map(|r| (r, EMPTY)).collect::<Vec<_>>();
    evidence[MAX_SLOTS - 1].1 = ProcessCleanup::Unconfirmed;
    let before = store.pair();
    assert!(queue.retry(&evidence).is_err());
    assert_eq!(store.pair(), before);
    queue.abandon(&reviews.iter().collect::<Vec<_>>()).unwrap();
    assert!(queue.jobs()[..MAX_SLOTS]
        .iter()
        .all(|job| job.state == State::Cancelled));
    assert_eq!(queue.jobs()[MAX_SLOTS].state, State::Queued);
    assert_eq!(queue.reserved_bytes(), 0);
}

#[test]
fn an_external_copy_never_controls_validation_or_a_different_opening() {
    let store = Store::new();
    let unrelated = Store::new();
    let mut queue = store.create();
    let mut foreign = unrelated.create();
    for work in [&mut queue, &mut foreign] {
        work.submit(&["a", "b"]).unwrap();
    }
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut others = foreign.start(&[1, 2]).unwrap();
    assert!(foreign.issue(&mut attempts[0]).is_err());
    let mut changed = queue.issue(&mut attempts[0]).unwrap();
    changed.payload[5] ^= 1;
    let reply = confirmed(&queue, &changed);
    assert!(foreign
        .complete(&mut attempts[0], EMPTY, exited(&reply))
        .is_err());
    assert!(foreign.check_cancellation(&attempts[0]).is_err());
    let refused = queue
        .complete(&mut attempts[0], EMPTY, exited(&reply))
        .unwrap();
    assert_eq!(refused.state, State::Failed);
    assert!(matches!(refused.reply, Reply::Malformed(_)));
    let request = queue.issue(&mut attempts[1]).unwrap();
    let nonzero = probe(queue.descriptor(), &request, "exit-nonzero");
    assert!(!nonzero.status.success());
    let failed = queue
        .complete(
            &mut attempts[1],
            EMPTY,
            Completion::Exited {
                exit: nonzero.status,
                frame: Some(&frame(&request)),
            },
        )
        .unwrap();
    assert_eq!(failed.reply, Reply::Valid(Status::Ok));
    assert_eq!(failed.state, State::Failed);
    assert!(failed.captured_bytes.is_none());
    assert_eq!(foreign.reserved_bytes(), SLOT_BYTES * 2);
    assert!(queue.issue(&mut others[1]).is_err());
    assert!(foreign.jobs().iter().all(|job| job.state == State::Running));
    drop(foreign);
    unrelated.empty();
}

const TEST: &str =
    "contracts::disposable::witnessed_worker_loss_then_store_exit_requires_a_new_delivery";
const CHILD: &str = "BIOLAB_TEST_ECHO_OWNER";

fn lose_owner() -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", TEST]));
    let mut queue = EchoQueue::create(Path::new("state"), Path::new("slots"), &contract()).unwrap();
    queue.submit(&["lost", "waiting"]).unwrap();
    let mut task = queue.start(&[1]).unwrap().pop().unwrap();
    assert_eq!(queue.issue(&mut task).unwrap().request_id, 1);
    // A testemunha espera pela saída da árvore nativa e pela libertação do
    // perfil. O dono da fila perde-se antes de publicar a interrupção.
    let child = fixture_command("echo_loss.py", "witness").spawn().unwrap();
    let receipt = finish_before(ChildGuard(Some(child)), Duration::from_secs(40));
    witnessed(&receipt);
    assert_eq!(queue.reserved_bytes(), SLOT_BYTES);
    process::exit(76)
}

#[test]
fn witnessed_worker_loss_then_store_exit_requires_a_new_delivery() {
    if std::env::var(CHILD).as_deref() == Ok("1") {
        lose_owner();
    }
    let store = Store::new();
    let child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", TEST])
        .env(CHILD, "1")
        .current_dir(store.queue.parent().unwrap())
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let status = finish_before(ChildGuard(Some(child)), Duration::from_secs(60));
    assert_eq!(status.status.code(), Some(76));
    store.empty();
    let summary = check_publication(&store.pair()).unwrap().unwrap();
    assert_eq!((summary.running, summary.queued), (1, 1));
    let mut queue = store.open();
    let review = queue
        .review(AttemptId {
            job_id: 1,
            attempt: 1,
        })
        .unwrap();
    assert_eq!(queue.jobs()[0].state, State::Interrupted);
    assert_eq!(queue.reserved_bytes(), 0);
    assert!(queue.start(&[1]).is_err());
    queue.retry(&[(&review, EMPTY)]).unwrap();
    let mut active = queue.start(&[1]).unwrap().pop().unwrap();
    let request = queue.issue(&mut active).unwrap();
    assert_eq!(request.request_id, 2);
    let result = confirmed(&queue, &request);
    let receipt = queue.complete(&mut active, EMPTY, exited(&result)).unwrap();
    assert_eq!(receipt.captured_bytes, Some(SLOT_BYTES as u64));
    drop(queue);
    store.empty();
    let summary = check_publication(&store.pair()).unwrap().unwrap();
    assert_eq!(
        (summary.queued, summary.succeeded, summary.total_attempts),
        (1, 1, 2)
    );
}

// O pai de teste só encaminha uma mensagem e conserva a testemunha. Não
// recebe nenhum descritor de armazenamento nem uma guarda do dono da fila.
const ACTIVE_TEST: &str =
    "contracts::disposable::a_live_worker_blocks_retry_after_the_last_storage_guard_is_killed";

fn dispatch_and_wait() -> ! {
    use std::io::Write;
    assert!(std::env::args().skip(1).eq(["--exact", ACTIVE_TEST]));
    let mut store = EchoQueue::create(Path::new("state"), Path::new("slots"), &contract()).unwrap();
    store.submit(&["started", "queued"]).unwrap();
    let mut task = store.start(&[1]).unwrap().pop().unwrap();
    let request = store.issue(&mut task).unwrap();
    let mut frame = Vec::new();
    biolab_core::exchange_io::write_request("1", store.descriptor(), &request, &mut frame).unwrap();
    let mut channel = std::io::stderr().lock();
    channel
        .write_all(&u32::try_from(frame.len()).unwrap().to_be_bytes())
        .unwrap();
    channel.write_all(&frame).unwrap();
    channel.flush().unwrap();
    std::thread::sleep(Duration::from_secs(40));
    process::exit(77)
}

fn receive<T: Send + 'static>(
    stage: &str,
    reader: impl FnOnce() -> std::io::Result<T> + Send + 'static,
) -> T {
    let (send, recv) = std::sync::mpsc::sync_channel(1);
    let worker = std::thread::spawn(move || {
        let _ = send.send(reader());
    });
    let result = recv.recv_timeout(Duration::from_secs(20)).expect(stage);
    worker.join().unwrap();
    result.expect(stage)
}

#[test]
fn a_live_worker_blocks_retry_after_the_last_storage_guard_is_killed() {
    use std::io::{Read, Write};
    if std::env::var(CHILD).as_deref() == Ok("active") {
        dispatch_and_wait();
    }
    let store = Store::new();
    let folder = store.queue.parent().unwrap();
    let mut owner = ChildGuard(Some(
        Command::new(std::env::current_exe().unwrap())
            .args(["--exact", ACTIVE_TEST])
            .env(CHILD, "active")
            .current_dir(folder)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ));
    let owner = owner.0.as_mut().unwrap();
    let mut sent = owner.stderr.take().unwrap();
    let message = receive("pedido do dono", move || {
        let mut size = [0; 4];
        sent.read_exact(&mut size)?;
        let count = u32::from_be_bytes(size) as usize;
        assert!((SLOT_BYTES..=crate::MAX_FRAME_BYTES).contains(&count));
        let mut bytes = vec![0; 4 + count];
        bytes[..4].copy_from_slice(&size);
        sent.read_exact(&mut bytes[4..])?;
        Ok(bytes)
    });
    let mut witness = ChildGuard(Some(
        fixture_command("echo_loss.py", "watch")
            .current_dir(folder)
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ));
    let child = witness.0.as_mut().unwrap();
    let mut channel = child.stdin.take().unwrap();
    let mut signal = child.stderr.take().unwrap();
    channel.write_all(&message).unwrap();
    channel.flush().unwrap();
    let (proof, mut signal) = receive("prontidão da testemunha", move || {
        let mut bytes = [0; 5];
        signal.read_exact(&mut bytes)?;
        Ok((bytes, signal))
    });
    assert_eq!(proof, b"R\0\0\0\x01".as_slice());
    assert!(owner.try_wait().unwrap().is_none());
    assert!(child.try_wait().unwrap().is_none());
    owner.kill().unwrap();
    let status = owner.wait().unwrap();
    assert!(!status.success() && status.code() != Some(77));
    store.empty();
    let id = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    let mut reopened = store.open();
    let review = reopened.review(id).unwrap();
    let interrupted = store.pair();
    assert!(reopened
        .retry(&[(&review, ProcessCleanup::ProcessesRemaining)])
        .is_err());
    assert!(reopened
        .retry(&[(&review, ProcessCleanup::Unconfirmed)])
        .is_err());
    assert_eq!(interrupted, store.pair());
    assert_eq!(reopened.reserved_bytes(), 0);
    drop(reopened);
    assert!(child.try_wait().unwrap().is_none());
    channel.write_all(b"C\0\0\0\x01").unwrap();
    drop(channel);
    let receipt = finish_before(witness, Duration::from_secs(35));
    witnessed(&receipt);
    assert_eq!(signal.read(&mut [0]).unwrap(), 0);
    let mut queue = store.open();
    assert!(queue.retry(&[(&review, EMPTY)]).is_err());
    let latest = queue.review(id).unwrap();
    queue.retry(&[(&latest, EMPTY)]).unwrap();
    let mut next = queue.start(&[1]).unwrap().pop().unwrap();
    let request = queue.issue(&mut next).unwrap();
    assert_eq!(request.request_id, 2);
    let response = confirmed(&queue, &request);
    let result = queue.complete(&mut next, EMPTY, exited(&response)).unwrap();
    assert_eq!(result.state, State::Succeeded);
    assert_eq!(queue.jobs()[1].state, State::Queued);
    drop(queue);
    store.empty();
}

fn assert_allocated(store: &Store, queue: &EchoQueue, expected: usize) {
    assert_eq!(queue.reserved_bytes(), expected);
    #[cfg(windows)]
    {
        let report = measure::sample(&store.root).unwrap();
        assert_eq!(report.len(), expected / SLOT_BYTES);
        assert!(report.iter().all(|row| row.bytes == SLOT_BYTES as u64));
        assert_eq!(
            report.iter().map(|row| row.bytes).sum::<u64>(),
            expected as u64
        );
    }
    // A fila verifica st_blocks em todos os descritores sem nome. Confirmar
    // também no exterior que a raiz nunca publicou uma entrada.
    #[cfg(target_os = "linux")]
    store.empty();
}

#[test]
fn live_capacity_tracks_the_last_reservation_across_release_refill_and_owner_loss() {
    let store = Store::new();
    let mut queue = store.create();
    let keys = (0..=MAX_SLOTS)
        .map(|id| format!("probe-{id}"))
        .collect::<Vec<_>>();
    let ids = queue
        .submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())
        .unwrap();
    let mut running = queue.start(&ids[..MAX_SLOTS]).unwrap();
    assert_allocated(&store, &queue, MAX_RESERVED_BYTES);
    let unchanged = store.pair();
    assert!(queue.start(&ids[MAX_SLOTS..]).is_err());
    assert_eq!(store.pair(), unchanged);
    const MIDDLE: usize = MAX_SLOTS / 2;
    let failed = queue
        .complete(&mut running[MIDDLE], EMPTY, Completion::LaunchFailed)
        .unwrap();
    assert_eq!(failed.state, State::Failed);
    assert_allocated(&store, &queue, MAX_RESERVED_BYTES - SLOT_BYTES);
    let mut replacement = queue.start(&ids[MAX_SLOTS..]).unwrap().pop().unwrap();
    let request = queue.issue(&mut replacement).unwrap();
    assert_eq!(request.payload.len(), SLOT_BYTES);
    assert_allocated(&store, &queue, MAX_RESERVED_BYTES);
    drop(queue);
    store.empty();
    let current = store.open();
    assert_eq!(current.reserved_bytes(), 0);
    assert_eq!(current.jobs()[MIDDLE].state, State::Failed);
    assert_eq!(
        current
            .jobs()
            .iter()
            .filter(|j| j.state == State::Interrupted)
            .count(),
        MAX_SLOTS
    );
    drop(current);
    store.empty();
}
