//! Processo de teste fixo com as duas extremidades do contrato e limites do SO.
use super::{observe, spec, FixtureContracts, FixtureSpec, Queue, Site, State, EMPTY};
use crate::{finish_before, fixture_command, ChildGuard, Invocation};
use biolab_core::{
    adapter::AdapterDescriptor,
    exchange::{Request, Status, MAX_PAYLOAD_BYTES},
    exchange_io::write_request,
    queue::{
        fixture::{record_fixture_batch, Completion, FixtureAttempt, Reply},
        ProcessCleanup, TrackedSnapshot,
    },
    workspace::TaskWorkspace,
};
use std::fs;
use std::io::{Read, Write};
use std::process::Stdio;
use std::sync::mpsc;
use std::time::Duration;

pub(super) const BOUNDED: &[u8] = include_bytes!("../../fixtures/adapter-bounded-v1.tsv");
const TIMED_OUT: i32 = 20;
const UNCONFIRMED: i32 = 21;
const EXCEEDED: i32 = 22;
const NONZERO: i32 = 23;
const REFUSED: i32 = 24;
const CANCELLED: i32 = 25;

fn in_clean_scratch(scratch: &TaskWorkspace, probe: impl FnOnce() -> Invocation) -> Invocation {
    let marker = fs::read_dir(scratch.path())
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .file_name();
    let result = probe();
    let remaining: Vec<_> = fs::read_dir(scratch.path())
        .unwrap()
        .map(|e| e.unwrap().file_name())
        .collect();
    assert_eq!(remaining, [marker]);
    result
}

#[test]
fn the_same_memory_request_fits_alone_but_is_denied_across_the_two_live_processes() {
    let scratch = TaskWorkspace::create(&std::env::temp_dir(), "aggregate-memory").unwrap();
    let report = in_clean_scratch(&scratch, || {
        let child = fixture_command("echo_quota.py", "prove")
            .current_dir(scratch.path())
            .stdin(Stdio::null())
            .spawn()
            .unwrap();
        finish_before(ChildGuard(Some(child)), Duration::from_secs(20))
    });
    assert!(
        report.status.success(),
        "quota de memória: {:?}",
        report.status
    );
    assert!(!report.stdout_over_limit && report.stdout.is_empty());
    scratch.finish().unwrap();
}

fn start<'a>(
    payloads: impl IntoIterator<Item = (&'a str, &'a [u8])>,
) -> (Site, Queue, FixtureContracts, Vec<FixtureAttempt>) {
    let (site, mut queue, _) = Site::new();
    let mut contracts = FixtureContracts::new(&queue, "1", BOUNDED).unwrap();
    let specs: Vec<_> = payloads
        .into_iter()
        .map(|(key, payload)| FixtureSpec {
            descriptor: BOUNDED,
            ..spec(key, payload)
        })
        .collect();
    let ids = contracts.submit(&mut queue, &specs).unwrap();
    let attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
    (site, queue, contracts, attempts)
}

pub(super) fn probe(descriptor: &AdapterDescriptor, request: &Request, mode: &str) -> Invocation {
    let scratch = TaskWorkspace::create(&std::env::temp_dir(), "probe").unwrap();
    let result = in_clean_scratch(&scratch, || {
        probe_in(descriptor, request, mode, scratch.path())
    });
    scratch.finish().unwrap();
    result
}

pub(super) fn probe_in(
    descriptor: &AdapterDescriptor,
    request: &Request,
    mode: &str,
    folder: &std::path::Path,
) -> Invocation {
    let mut child = ChildGuard(Some(
        fixture_command("echo_probe.py", mode)
            .current_dir(folder)
            .spawn()
            .unwrap(),
    ));
    let mut input = child.0.as_mut().unwrap().stdin.take().unwrap();
    write_request("1", descriptor, request, &mut input).unwrap();
    drop(input);
    let result = finish_before(child, Duration::from_secs(30));
    assert!(!result.stdout_over_limit);
    result
}

fn invoke(queue: &Queue, attempt: &FixtureAttempt, mode: &str) -> Invocation {
    probe(attempt.descriptor(), attempt.request(queue).unwrap(), mode)
}

#[test]
fn concurrent_limited_workers_only_publish_the_confirmed_echo() {
    let binary = vec![0xab; MAX_PAYLOAD_BYTES];
    let (site, mut queue, _, mut attempts) =
        start([("echo", binary.as_slice()), ("reject", b"private")]);
    let results = std::thread::scope(|scope| {
        let first = scope.spawn(|| invoke(&queue, &attempts[0], "echo"));
        let second = scope.spawn(|| invoke(&queue, &attempts[1], "reject"));
        [first.join().unwrap(), second.join().unwrap()]
    });
    for result in &results {
        assert!(
            result.status.success(),
            "observação da sonda: {}",
            result.status
        );
    }
    let observations = attempts
        .iter_mut()
        .zip(&results)
        .map(|(attempt, result)| observe(&queue, attempt, result))
        .collect();
    let recorded = record_fixture_batch(&mut queue, observations).unwrap();
    assert_eq!(recorded[0].state, State::Succeeded);
    assert_eq!(recorded[1].state, State::Failed);
    assert_eq!(recorded[1].reply, Reply::Valid(Status::Rejected));
    let echoes = site.echoes();
    assert_eq!(fs::read(&echoes[0]).unwrap(), binary);
    assert!(!echoes[1].exists());
    site.clean(&mut queue, attempts);
}

#[test]
fn supervised_overflow_and_late_error_release_no_bytes() {
    let (site, mut queue, _, mut attempts) = start([("long", b"one".as_slice()), ("late", b"two")]);
    let mut observations = Vec::new();
    for (attempt, (mode, expected)) in attempts
        .iter_mut()
        .zip([("overflow", EXCEEDED), ("exit-nonzero", NONZERO)])
    {
        let result = invoke(&queue, attempt, mode);
        assert_eq!(result.status.code(), Some(expected));
        assert!(result.stdout.is_empty());
        observations.push(
            attempt
                .observe(&queue)
                .unwrap()
                .complete(
                    EMPTY,
                    Completion::Exited {
                        exit: result.status,
                        frame: None,
                    },
                )
                .unwrap(),
        );
    }
    let receipts = record_fixture_batch(&mut queue, observations).unwrap();
    assert!(receipts
        .iter()
        .all(|r| r.state == State::Failed && r.reply == Reply::Missing));
    assert!(site.echoes().iter().all(|path| !path.exists()));
    site.clean(&mut queue, attempts);
}

#[test]
fn deadline_reaps_the_worker_before_recovery_and_next_attempt() {
    let (site, mut queue, mut contracts, mut attempts) = start([("deadline", b"again".as_slice())]);
    let mut first = attempts.pop().unwrap();
    let watchdog = invoke(&queue, &first, "timeout");
    assert_eq!(watchdog.status.code(), Some(TIMED_OUT));
    assert!(watchdog.stdout.is_empty());
    let pending = first
        .observe(&queue)
        .unwrap()
        .complete(EMPTY, Completion::Interrupted(watchdog.status))
        .unwrap();
    let stopped = record_fixture_batch(&mut queue, vec![pending]).unwrap()[0];
    assert_eq!(stopped.state, State::Interrupted);
    let mut owner = first.into_custody();
    queue
        .recover_custodied(vec![(owner.recovery(&queue).unwrap(), EMPTY)])
        .unwrap();
    let mut retry = contracts.start(&mut queue, &site.areas, &[1]).unwrap();
    let response = invoke(&queue, &retry[0], "echo");
    let observation = observe(&queue, &mut retry[0], &response);
    let receipt = record_fixture_batch(&mut queue, vec![observation]).unwrap()[0];
    assert_eq!(receipt.state, State::Succeeded);
    assert_eq!(receipt.id.attempt, 2);
    assert_ne!(receipt.request_id, stopped.request_id);
    assert_eq!(fs::read(&site.echoes()[0]).unwrap(), b"again");
    site.clean(&mut queue, retry);
}

#[test]
fn lost_final_confirmation_preserves_the_pending_area_after_reopening() {
    let (site, mut queue, _, mut attempts) = start([("uncertain", b"data".as_slice())]);
    let visible = site.bytes();
    let result = invoke(&queue, &attempts[0], "lost");
    assert_eq!(result.status.code(), Some(UNCONFIRMED));
    assert!(result.stdout.is_empty());
    let pending = attempts[0].observe(&queue).unwrap();
    assert!(pending
        .complete(
            ProcessCleanup::Unconfirmed,
            Completion::Exited {
                exit: result.status,
                frame: None
            }
        )
        .is_err());
    assert_eq!(site.bytes(), visible);
    assert!(!site.echoes()[0].exists());
    drop(attempts);
    drop(queue);
    queue = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    let after = TrackedSnapshot::parse(&site.bytes()).unwrap();
    queue.cancel_reviewed(&after, &[1]).unwrap();
    let report = queue.inspect_areas(&site.areas).unwrap();
    assert_eq!(report.pending_terminal, 1);
    assert_eq!(report.matching_metadata, 1);
    // Só a pasta exterior de teste, proprietária de todos os dados fictícios,
    // recolhe os dados ao sair. A fila não confirmou remoção nem retoma.
}

// O diálogo de controlo é separado do pipe da resposta. Esperar que o
// trabalhador confirme o pedido antes de decidir sobre a tentativa.
fn stop_while_reply_is_partial(
    queue: &Queue,
    attempt: &FixtureAttempt,
    previous: Option<u32>,
) -> Invocation {
    let request = attempt.request(queue).unwrap();
    let number = u32::try_from(request.request_id).unwrap();
    let mut frame = Vec::new();
    write_request("1", attempt.descriptor(), request, &mut frame).unwrap();
    let scratch = TaskWorkspace::create(&std::env::temp_dir(), "stop").unwrap();
    let mut guard = ChildGuard(Some(
        fixture_command("echo_probe.py", "cancel")
            .current_dir(scratch.path())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ));
    let process = guard.0.as_mut().unwrap();
    let mut control = process.stderr.take().unwrap();
    let (send, receive) = mpsc::sync_channel(1);
    let ready = std::thread::spawn(move || {
        let mut bytes = [0; 5];
        let message = control.read_exact(&mut bytes).map(|_| bytes);
        let _ = send.send(message);
        control
    });
    let mut input = process.stdin.take().unwrap();
    input
        .write_all(&u32::try_from(frame.len()).unwrap().to_be_bytes())
        .unwrap();
    input.write_all(&frame).unwrap();
    let reply = receive
        .recv_timeout(Duration::from_secs(20))
        .unwrap()
        .unwrap();
    assert_eq!(reply[0], b'R');
    assert_eq!(reply[1..], number.to_be_bytes());
    assert!(process.try_wait().unwrap().is_none());
    let id = attempt.id();
    let adapter = &attempt.descriptor().adapter_id;
    assert!(queue
        .check_process_cancellation(id.job_id, id.attempt - 1, adapter)
        .is_err());
    queue
        .check_process_cancellation(id.job_id, id.attempt, adapter)
        .unwrap();
    assert_eq!(queue.get(id.job_id).unwrap().state, State::Running);
    let mut command = vec![b'C'];
    command.extend_from_slice(&previous.unwrap_or(number).to_be_bytes());
    input.write_all(&command).unwrap();
    drop(input);
    let end = finish_before(guard, Duration::from_secs(30));
    assert!(!end.stdout_over_limit && end.stdout.is_empty());
    assert_eq!(ready.join().unwrap().read(&mut [0]).unwrap(), 0);
    assert_eq!(fs::read_dir(scratch.path()).unwrap().count(), 1);
    scratch.finish().unwrap();
    end
}

#[test]
fn live_stop_discards_partial_reply_and_does_not_change_the_other_attempt() {
    let bytes = vec![b'x'; MAX_PAYLOAD_BYTES];
    let (site, mut queue, _, mut attempts) =
        start([("active", bytes.as_slice()), ("next", b"unrelated")]);
    let before = site.bytes();
    let stopped = stop_while_reply_is_partial(&queue, &attempts[0], None);
    assert_eq!(stopped.status.code(), Some(CANCELLED));
    assert_eq!(site.bytes(), before);
    let pending = attempts[0]
        .observe(&queue)
        .unwrap()
        .complete(EMPTY, Completion::Cancelled(stopped.status))
        .unwrap();
    let receipt = record_fixture_batch(&mut queue, vec![pending]).unwrap()[0];
    assert_eq!(receipt.state, State::Cancelled);
    assert_eq!(receipt.reply, Reply::NotExpected);
    assert!(receipt.captured_bytes.is_none());
    assert!(site.echoes().iter().all(|path| !path.exists()));
    assert_eq!(queue.get(2).unwrap().state, State::Running);
    let result = invoke(&queue, &attempts[1], "echo");
    let accepted = observe(&queue, &mut attempts[1], &result);
    record_fixture_batch(&mut queue, vec![accepted]).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Cancelled);
    assert_eq!(queue.get(2).unwrap().state, State::Succeeded);
    assert_eq!(fs::read(&site.echoes()[1]).unwrap(), b"unrelated");
    site.clean(&mut queue, attempts);
}

#[test]
fn old_stop_cannot_acknowledge_the_partial_reply_of_a_new_attempt() {
    let (site, mut queue, mut contracts, mut attempts) = start([("again", b"test".as_slice())]);
    let first = attempts.pop().unwrap();
    let old_number = u32::try_from(first.request(&queue).unwrap().request_id).unwrap();
    // Esta primeira tentativa nunca foi entregue a um processo.
    queue.interrupt(1).unwrap();
    let mut owner = first.into_custody();
    queue
        .recover_custodied(vec![(owner.recovery(&queue).unwrap(), EMPTY)])
        .unwrap();
    let mut retry = contracts.start(&mut queue, &site.areas, &[1]).unwrap();
    assert_eq!(retry[0].id().attempt, 2);
    let before = site.bytes();
    let result = stop_while_reply_is_partial(&queue, &retry[0], Some(old_number));
    assert_eq!(result.status.code(), Some(REFUSED));
    let pending = retry[0].observe(&queue).unwrap();
    assert!(pending
        .complete(
            ProcessCleanup::Unconfirmed,
            Completion::Cancelled(result.status)
        )
        .is_err());
    assert_eq!(site.bytes(), before);
    assert_eq!(queue.get(1).unwrap().state, State::Running);
    assert!(!site.echoes()[0].exists());
    drop(queue);
    let queue = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    assert_eq!(
        queue.inspect_areas(&site.areas).unwrap().matching_metadata,
        1
    );
}

#[test]
fn confined_echo_proves_the_contract_and_releases_the_private_reservation() {
    let _capacity = crate::contracts::disposable::capacity();
    use biolab_core::exchange::parse_response;
    use biolab_core::queue::fixture::CaptureEcho;
    use biolab_core::queue::scratch::{Finish, ScratchQueue, SLOT_BYTES};

    let (site, mut queue, _) = Site::new();
    let mut plans = FixtureContracts::new(&queue, "1", BOUNDED).unwrap();
    let data: Vec<_> = (0..=u8::MAX).cycle().take(SLOT_BYTES).collect();
    let contract = FixtureSpec {
        key: "isolated",
        payload: &data,
        descriptor: BOUNDED,
        capture: CaptureEcho::MetadataOnly,
    };
    let jobs = plans.submit(&mut queue, &[contract]).unwrap();

    // O escritor é exterior ao trabalhador. O modo com áreas conserva
    // apenas os metadados. O eco completo só passa pela reserva transitória.
    let workspace = TaskWorkspace::create(&std::env::temp_dir(), "isolated-host").unwrap();
    let root = workspace.path().join("slots");
    fs::create_dir(&root).unwrap();
    let path = workspace.path().join("scratch");
    let mut writer = ScratchQueue::create(&path, &root).unwrap();
    let refs = writer.submit(&[contract.key]).unwrap();
    let slots = writer.start(&[(refs[0], &data)]).unwrap();
    let mut attempts = plans.start(&mut queue, &site.areas, &jobs).unwrap();
    let result = invoke(&queue, &attempts[0], "confined");
    assert!(
        result.status.success(),
        "prova nativa incompleta: {}",
        result.status
    );
    let request = attempts[0].request(&queue).unwrap();
    let reply = parse_response("1", request, &result.stdout).unwrap();
    assert_eq!(reply.status, Status::Ok);
    for chunk in reply.payload.chunks(2047) {
        writer.append(&slots[0], chunk).unwrap();
    }
    assert!(writer
        .finish(&slots[0], Finish::Verify, ProcessCleanup::Unconfirmed)
        .is_err());
    assert_eq!(writer.reserved_bytes(), SLOT_BYTES);
    assert_eq!(
        writer.finish(&slots[0], Finish::Verify, EMPTY).unwrap(),
        Some(MAX_PAYLOAD_BYTES)
    );
    assert_eq!(writer.reserved_bytes(), 0);
    drop(writer);
    assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
    let evidence = observe(&queue, &mut attempts[0], &result);
    let receipt = record_fixture_batch(&mut queue, vec![evidence]).unwrap();
    assert_eq!(receipt[0].state, State::Succeeded);
    assert!(site.echoes().iter().all(|path| !path.exists()));
    site.clean(&mut queue, attempts);
    assert_eq!(
        ScratchQueue::open(&path, &root).unwrap().jobs()[0].state,
        State::Succeeded
    );
    workspace.finish().unwrap();
}
