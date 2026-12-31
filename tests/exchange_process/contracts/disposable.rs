//! Provas com um só registo de estado. Apenas o observador conhece o processo.
#[path = "shared.rs"]
mod shared;
#[path = "supervised_recovery.rs"]
mod supervised_recovery;
use super::limits::{probe, BOUNDED};
use super::{State, EMPTY};
use crate::{finish_before, fixture_command, ChildGuard, Invocation};
use biolab_core::exchange::{encode_response, Request, Response, Status};
use biolab_core::queue::fixture::{Completion, Reply};
use biolab_core::queue::scratch::{
    check_publication, describe_document,
    echo::{EchoAttempt, EchoContract, EchoQueue, EchoWatch, WatchChannel},
    Publication, ScratchQueue, MAX_RESERVED_BYTES, MAX_SLOTS, SLOT_BYTES,
};
use biolab_core::queue::{ProcessCleanup, Queue};
use biolab_core::recovery::AttemptId;
use biolab_core::workspace::TaskWorkspace;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{self, Command, Stdio};
use std::time::Duration;

// Os cenários independentes partilham o teto real do processo de teste.
// Cada cenário conserva as suas filas e os seus produtores concorrentes.
pub(super) fn capacity() -> std::sync::MutexGuard<'static, ()> {
    static RUN: std::sync::Mutex<()> = std::sync::Mutex::new(());
    RUN.lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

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
    let _capacity = crate::contracts::disposable::capacity();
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
    let _capacity = crate::contracts::disposable::capacity();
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
    let _capacity = crate::contracts::disposable::capacity();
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
    let _capacity = crate::contracts::disposable::capacity();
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
    let before = store.pair();
    // O enum isolado não pode substituir a testemunha da abertura perdida.
    assert!(queue.retry(&evidence).is_err());
    assert_eq!(store.pair(), before);
    evidence[MAX_SLOTS - 1].1 = ProcessCleanup::Unconfirmed;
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
    let _capacity = crate::contracts::disposable::capacity();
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
const LOST_TEST: &str =
    "contracts::disposable::losing_even_the_exit_witness_allows_abandonment_but_no_retry";
const CHILD: &str = "BIOLAB_TEST_ECHO_OWNER";

fn lose_owner() -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", LOST_TEST]));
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
fn losing_even_the_exit_witness_allows_abandonment_but_no_retry() {
    let _capacity = crate::contracts::disposable::capacity();
    if std::env::var(CHILD).as_deref() == Ok("1") {
        lose_owner();
    }
    let store = Store::new();
    let child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", LOST_TEST])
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
    let interrupted = store.pair();
    assert!(queue.retry(&[(&review, EMPTY)]).is_err());
    assert_eq!(store.pair(), interrupted);
    queue.abandon(&[&review]).unwrap();
    assert!(queue.start(&[1]).is_err());
    assert_eq!(queue.jobs()[0].state, State::Cancelled);
    assert_eq!(queue.jobs()[1].state, State::Queued);
    drop(queue);
    store.empty();
}

// O pai de teste só encaminha uma mensagem e conserva a testemunha. Não
// recebe nenhum descritor de armazenamento nem uma guarda do dono da fila.
const ACTIVE_TEST: &str =
    "contracts::disposable::a_live_worker_blocks_retry_after_the_last_storage_guard_is_killed";

fn dispatch_and_wait(test: &str) -> ! {
    assert!(matches!(
        test,
        TEST | ACTIVE_TEST | supervised_recovery::CASE
    ));
    assert!(std::env::args().skip(1).eq(["--exact", test]));
    let mut store = EchoQueue::open(Path::new("state"), Path::new("slots"), &contract()).unwrap();
    let mut task = store.start(&[1]).unwrap().pop().unwrap();
    let request = store.issue(&mut task).unwrap();
    let mut frame = Vec::new();
    biolab_core::exchange_io::write_request("1", store.descriptor(), &request, &mut frame).unwrap();
    send_frame(&frame)
}

fn send_frame(frame: &[u8]) -> ! {
    use std::io::Write;
    let mut channel = std::io::stderr().lock();
    channel
        .write_all(&u32::try_from(frame.len()).unwrap().to_be_bytes())
        .unwrap();
    channel.write_all(frame).unwrap();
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
    let _capacity = crate::contracts::disposable::capacity();
    witnessed_loss(ACTIVE_TEST, true);
}

#[test]
fn witnessed_worker_loss_then_store_exit_requires_a_new_delivery() {
    let _capacity = crate::contracts::disposable::capacity();
    witnessed_loss(TEST, false);
}

fn start_witness(folder: &Path) -> ChildGuard {
    ChildGuard(Some(
        fixture_command("echo_loss.py", "watch")
            .current_dir(folder)
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ))
}

fn stop_witness(
    watch: &mut EchoWatch<'_>,
    mut channel: std::process::ChildStdin,
    stop: &[u8],
) -> std::process::ExitStatus {
    use std::io::Write;
    assert!(watch.exit_status().unwrap().is_none());
    channel.write_all(stop).unwrap();
    drop(channel);
    let deadline = std::time::Instant::now() + Duration::from_secs(35);
    while watch.exit_status().unwrap().is_none() {
        assert!(std::time::Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(5));
    }
    watch.exit_status().unwrap().unwrap()
}

fn receive_end(
    watch: &mut EchoWatch<'_>,
    signal: WatchChannel,
    channel: std::process::ChildStdin,
    stop: &[u8],
) -> (std::process::ExitStatus, WatchChannel) {
    let status = stop_witness(watch, channel, stop);
    let channels = receive("fim dos dois canais", move || signal.read_end());
    (status, channels)
}

fn send_request(
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
    channel: &mut std::process::ChildStdin,
    signal: WatchChannel,
) -> WatchChannel {
    let request = queue.issue(attempt).unwrap();
    transmit(queue, &request, channel);
    receive("prontidão do lote", move || signal.read_ready())
}

fn transmit(queue: &EchoQueue, request: &Request, channel: &mut std::process::ChildStdin) {
    use std::io::Write;
    channel
        .write_all(&queue.delivery_message(request).unwrap())
        .unwrap();
    channel.flush().unwrap();
}

#[test]
fn late_exit_confirmation_cannot_requeue_an_interrupted_attempt() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = Store::new();
    let mut queue = store.create();
    queue.submit(&["started", "waiting"]).unwrap();
    let mut owner = start_witness(store.queue.parent().unwrap());
    let child = owner.0.as_mut().unwrap();
    let mut input = child.stdin.take().unwrap();
    let (mut watch, signal) = queue.watch_next(1, child).unwrap();
    let expiry =
        std::time::Instant::now() + Duration::from_secs(queue.descriptor().requirements.timeout_s);
    let mut attempt = queue.start(&[1]).unwrap().pop().unwrap();
    let mut notice = send_request(&mut queue, &mut attempt, &mut input, signal);
    watch.ready(&mut notice).unwrap();
    drop(queue);
    let (status, channels) = receive_end(&mut watch, notice, input, b"C\0\0\0\x01");
    assert!(status.success());
    // O filho terminou a tempo. O observador perdeu o prazo para confirmar.
    let mut reopened = store.open();
    let review = reopened.review(attempt.id()).unwrap();
    let before = store.pair();
    std::thread::sleep(expiry.saturating_duration_since(std::time::Instant::now()));
    let confirmed = watch.finish(channels);
    let retried = reopened.retry_watched(&mut [(&review, &mut watch, EMPTY)]);
    assert!(retried.is_err(), "retoma com confirmação tardia");
    assert!(confirmed.is_err());
    assert_eq!(store.pair(), before);
    assert_eq!(reopened.jobs()[0].state, State::Interrupted);
    assert_eq!(reopened.jobs()[1].state, State::Queued);
    reopened.abandon(&[&review]).unwrap();
}

#[test]
fn one_failed_witness_blocks_the_whole_batch_even_after_the_exit_of_both_processes() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = Store::new();
    let mut queue = store.create();
    queue.submit(&["first", "second", "untouched"]).unwrap();
    let folder = store.queue.parent().unwrap();
    let mut first = start_witness(folder);
    let mut second = start_witness(folder);
    let one = first.0.as_mut().unwrap();
    let two = second.0.as_mut().unwrap();
    let mut a = one.stdin.take().unwrap();
    let mut b = two.stdin.take().unwrap();
    let (mut w1, ch1) = queue.watch_next(1, one).unwrap();
    let (mut w2, ch2) = queue.watch_next(2, two).unwrap();
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut ch1 = send_request(&mut queue, &mut attempts[0], &mut a, ch1);
    w1.ready(&mut ch1).unwrap();
    let mut ch2 = send_request(&mut queue, &mut attempts[1], &mut b, ch2);
    w2.ready(&mut ch2).unwrap();
    drop(queue);
    store.empty();
    let (exit, ch1) = receive_end(&mut w1, ch1, a, b"C\0\0\0\x01");
    assert!(exit.success());
    w1.finish(ch1).unwrap();
    // Um pedido de paragem repetido para o primeiro ID invalida a segunda
    // prova. A testemunha tem ainda de recolher o processo e remover o perfil.
    let exit = stop_witness(&mut w2, b, b"C\0\0\0\x01");
    assert_eq!(exit.code(), Some(24));
    let refused = receive("recibo em falta", move || Ok(ch2.read_end().err()));
    assert_eq!(refused.unwrap().kind(), std::io::ErrorKind::UnexpectedEof);
    let mut queue = store.open();
    let r1 = queue.review(attempts[0].id()).unwrap();
    let r2 = queue.review(attempts[1].id()).unwrap();
    let before = store.pair();
    assert!(queue
        .retry_watched(&mut [(&r1, &mut w1, EMPTY), (&r2, &mut w2, EMPTY)])
        .is_err());
    assert_eq!(store.pair(), before);
    queue.retry_watched(&mut [(&r1, &mut w1, EMPTY)]).unwrap();
    assert!(queue.abandon(&[&r2]).is_err());
    let r2 = queue.review(attempts[1].id()).unwrap();
    queue.abandon(&[&r2]).unwrap();
    assert_eq!(
        queue.jobs().iter().map(|j| j.state).collect::<Vec<_>>(),
        [State::Queued, State::Cancelled, State::Queued]
    );
}

#[test]
fn witness_rejects_late_binding_incomplete_channels_and_another_childs_notification() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = Store::new();
    let mut queue = store.create();
    queue.submit(&["first", "other"]).unwrap();
    let folder = store.queue.parent().unwrap();
    let mut initial = start_witness(folder);
    let mut other = start_witness(folder);
    let mut late = start_witness(folder);
    let (mut first_watch, src, mut writer) = {
        let leader = initial.0.as_mut().unwrap();
        let writer = leader.stdin.take().unwrap();
        let (watch, src) = queue.watch_next(1, leader).unwrap();
        (watch, src, writer)
    };
    let other = other.0.as_mut().unwrap();
    let unused = other.stdin.take().unwrap();
    let (mut other_watch, foreign) = queue.watch_next(1, other).unwrap();
    assert!(foreign.read_end().is_err());
    let mut active = queue.start(&[1]).unwrap().pop().unwrap();
    let late = late.0.as_mut().unwrap();
    assert!(queue.watch_next(1, late).is_err());
    drop(late.stderr.take());
    assert!(queue.watch_next(2, late).is_err());
    drop(late.stdin.take());
    let mut notification = send_request(&mut queue, &mut active, &mut writer, src);
    assert!(other_watch.ready(&mut notification).is_err());
    assert!(other_watch.exit_status().is_err());
    drop(unused);
    first_watch.ready(&mut notification).unwrap();
    drop(queue);
    let (status, notification) =
        receive_end(&mut first_watch, notification, writer, b"C\0\0\0\x01");
    assert!(status.success());
    let mut queue = store.open();
    let review = queue.review(active.id()).unwrap();
    assert!(queue
        .retry_watched(&mut [(&review, &mut first_watch, EMPTY)])
        .is_err());
    first_watch.finish(notification).unwrap();
    queue
        .retry_watched(&mut [(&review, &mut first_watch, EMPTY)])
        .unwrap();
    assert_eq!(queue.jobs()[0].state, State::Queued);
    assert_eq!(queue.jobs()[1].attempts, 0);
}

fn kill_storage(owner: &mut std::process::Child, store: &Store) {
    owner.kill().unwrap();
    let status = owner.wait().unwrap();
    assert!(!status.success() && status.code() != Some(77));
    store.empty();
}

fn start_owner(test: &str, folder: &Path) -> (ChildGuard, Vec<u8>) {
    use std::io::Read;
    let mut owner = ChildGuard(Some(
        Command::new(std::env::current_exe().unwrap())
            .args(["--exact", test])
            .env(CHILD, "active")
            .current_dir(folder)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ));
    let mut sent = owner.0.as_mut().unwrap().stderr.take().unwrap();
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
    (owner, message)
}

fn witnessed_loss(test: &str, owner_first: bool) {
    use std::io::Write;
    if std::env::var(CHILD).as_deref() == Ok("active") {
        dispatch_and_wait(test);
    }
    let store = Store::new();
    let folder = store.queue.parent().unwrap();
    let mut initial = store.create();
    initial.submit(&["started", "queued"]).unwrap();
    let mut witness = start_witness(folder);
    let child = witness.0.as_mut().unwrap();
    let mut channel = child.stdin.take().unwrap();
    let (mut watch, signal) = initial.watch_next(1, child).unwrap();
    drop(initial);
    let (mut owner, message) = start_owner(test, folder);
    let owner = owner.0.as_mut().unwrap();
    channel.write_all(&message).unwrap();
    channel.flush().unwrap();
    let mut signal = receive("prontidão da testemunha", move || signal.read_ready());
    assert!(owner.try_wait().unwrap().is_none());
    watch.ready(&mut signal).unwrap();
    assert!(watch.exit_status().unwrap().is_none());
    let id = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    if test == supervised_recovery::CASE {
        kill_storage(owner, &store);
        supervised_recovery::recover(&store, id, watch, signal, channel);
        return;
    }
    let stale = if owner_first {
        kill_storage(owner, &store);
        let mut reopened = store.open();
        let review = reopened.review(id).unwrap();
        let interrupted = store.pair();
        for tree in [
            ProcessCleanup::ProcessesRemaining,
            ProcessCleanup::Unconfirmed,
            EMPTY,
        ] {
            assert!(reopened.retry(&[(&review, tree)]).is_err());
            assert!(reopened
                .retry_watched(&mut [(&review, &mut watch, tree)])
                .is_err());
        }
        assert_eq!(interrupted, store.pair());
        assert_eq!(reopened.reserved_bytes(), 0);
        Some(review)
    } else {
        None
    };
    let (exit, channels) = receive_end(&mut watch, signal, channel, b"C\0\0\0\x01");
    assert!(exit.success());
    watch.finish(channels).unwrap();
    if !owner_first {
        assert!(owner.try_wait().unwrap().is_none());
        kill_storage(owner, &store);
    }
    let mut queue = store.open();
    let before = store.pair();
    if let Some(review) = stale {
        assert!(queue
            .retry_watched(&mut [(&review, &mut watch, EMPTY)])
            .is_err());
    }
    let latest = queue.review(id).unwrap();
    assert!(queue.retry(&[(&latest, EMPTY)]).is_err());
    for tree in [
        ProcessCleanup::Unconfirmed,
        ProcessCleanup::ProcessesRemaining,
    ] {
        assert!(queue
            .retry_watched(&mut [(&latest, &mut watch, tree)])
            .is_err());
    }
    // Mesmo pedido e tentativa, em armazenamento diferente.
    let other = Store::new();
    let mut unrelated = other.create();
    unrelated.submit(&["started", "queued"]).unwrap();
    unrelated.start(&[1]).unwrap();
    drop(unrelated);
    let mut unrelated = other.open();
    let wrong = unrelated.review(id).unwrap();
    assert!(unrelated
        .retry_watched(&mut [(&wrong, &mut watch, EMPTY)])
        .is_err());
    assert_eq!(unrelated.jobs()[0].state, State::Interrupted);
    assert_eq!(store.pair(), before);
    queue
        .retry_watched(&mut [(&latest, &mut watch, EMPTY)])
        .unwrap();
    assert!(watch.exit_status().is_err());
    assert!(queue
        .retry_watched(&mut [(&latest, &mut watch, EMPTY)])
        .is_err());
    finish_recovered_task(&store, queue);
}

fn finish_recovered_task(store: &Store, mut queue: EchoQueue) {
    let mut next = queue.start(&[1]).unwrap().pop().unwrap();
    let request = queue.issue(&mut next).unwrap();
    assert_eq!(request.request_id, 2);
    let response = confirmed(&queue, &request);
    let result = queue.complete(&mut next, EMPTY, exited(&response)).unwrap();
    assert_eq!(result.state, State::Succeeded);
    assert_eq!(result.captured_bytes, Some(SLOT_BYTES as u64));
    assert_eq!(queue.jobs()[1].state, State::Queued);
    drop(queue);
    store.empty();
    let summary = check_publication(&store.pair()).unwrap().unwrap();
    assert_eq!(
        (summary.queued, summary.succeeded, summary.total_attempts),
        (1, 1, 2)
    );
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
    let _capacity = crate::contracts::disposable::capacity();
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
