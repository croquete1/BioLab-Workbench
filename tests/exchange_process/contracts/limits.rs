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
use std::time::Duration;

const BOUNDED: &[u8] = include_bytes!("../../fixtures/adapter-bounded-v1.tsv");
const TIMED_OUT: i32 = 20;
const UNCONFIRMED: i32 = 21;
const EXCEEDED: i32 = 22;
const NONZERO: i32 = 23;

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

fn probe(descriptor: &AdapterDescriptor, request: &Request, mode: &str) -> Invocation {
    let scratch = TaskWorkspace::create(&std::env::temp_dir(), "probe").unwrap();
    let marker = fs::read_dir(scratch.path())
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .file_name();
    let mut child = ChildGuard(Some(
        fixture_command("echo_probe.py", mode)
            .current_dir(scratch.path())
            .spawn()
            .unwrap(),
    ));
    let mut input = child.0.as_mut().unwrap().stdin.take().unwrap();
    write_request("1", descriptor, request, &mut input).unwrap();
    drop(input);
    let result = finish_before(child, Duration::from_secs(30));
    assert!(!result.stdout_over_limit);
    let remaining: Vec<_> = fs::read_dir(scratch.path())
        .unwrap()
        .map(|e| e.unwrap().file_name())
        .collect();
    assert_eq!(remaining, [marker]);
    scratch.finish().unwrap();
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
