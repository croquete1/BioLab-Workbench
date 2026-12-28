//! Percurso do supervisor fixo até ao consumidor de recursos. Os dados
//! sintéticos de inventário são separados da máquina em que o teste corre.
use super::super::{confirmed, exited, frame, probe, Store, BOUNDED};
use super::{create, data, live, open, prepare, EMPTY, SLOT_BYTES};
use crate::contracts::envelope::pack;
use crate::{finish_fixture, fixture_python, local_command, ChildGuard, Invocation};
use biolab_core::exchange::{Request, Status};
use biolab_core::queue::fixture::{Completion, LogReviewError};
use biolab_core::queue::scratch::echo::{DeliveryChoice, EchoOutcomes, EchoReply, EchoReviewError};
use biolab_core::queue::State;
use std::fs;
use std::io::{self, Read, Write};
use std::path::Path;
use std::process::Command;

fn run(command: &mut Command, payload: &[u8]) -> Invocation {
    let mut child = ChildGuard(Some(command.spawn().unwrap()));
    let mut input = child.0.as_mut().unwrap().stdin.take().unwrap();
    let data = payload.to_vec();
    let writing = std::thread::spawn(move || input.write_all(&data));
    let result = finish_fixture(child);
    let written = writing.join().unwrap();
    if result.status.success() {
        written.unwrap();
    }
    assert!(!result.stdout_over_limit);
    result
}

fn core() -> Command {
    local_command(Path::new(env!("CARGO_BIN_EXE_biolab-core")))
}

fn resources(store: &Store, report: &str, format: &str) -> String {
    let catalog = run(core().args(["describe-adapter-catalog", "1"]), BOUNDED);
    assert!(catalog.status.success());
    let path = store.queue.with_extension("catalog.json");
    fs::write(&path, catalog.stdout).unwrap();
    let compared = run(
        local_command(fixture_python())
            .current_dir(env!("CARGO_MANIFEST_DIR"))
            .args([
                "-B",
                "-E",
                "-s",
                "-S",
                "-X",
                "utf8",
                "-W",
                "error",
                "-m",
                "scripts.adapter_catalog",
                "--catalog",
            ])
            .arg(&path)
            .args([
                "--deliveries",
                "-",
                "--format",
                format,
                "--inventory-kind",
                "process",
                "--inventory",
                "tests/fixtures/catalog-observation-2.json",
            ]),
        report.as_bytes(),
    );
    assert!(compared.status.success(), "diagnóstico {}", compared.status);
    String::from_utf8(compared.stdout).unwrap()
}

#[test]
fn observed_echo_and_cancellation_reach_the_inventory_with_distinct_native_results() {
    let store = prepare(false);
    let mut queue = create(&store);
    let mut active = queue.start(&[1, 2, 3]).unwrap();
    assert!(queue.delivery_report(&[&active[0]]).is_err());
    let mut returned = live::deliver(&store, &mut queue, &mut active[0], DeliveryChoice::Cancel);
    assert_eq!(returned.state, State::Cancelled);
    // Alterar a cópia externa do recibo não altera a observação do dono.
    returned.state = State::Succeeded;
    let second = live::succeed(&store, &mut queue, &mut active[1]);
    assert_eq!(returned.state, second.state);
    let before = store.pair();
    let report = queue.delivery_report(&[&active[1], &active[0]]).unwrap();
    let rows = report.rows();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0].state, State::Succeeded);
    assert_eq!(rows[0].reply, EchoReply::Valid(Status::Ok));
    assert_eq!(rows[0].captured_bytes, Some(SLOT_BYTES as u64));
    assert_eq!(rows[0].supervisor_exit, Some(0));
    assert_eq!(
        (rows[1].state, rows[1].supervisor_exit),
        (State::Cancelled, Some(25))
    );
    assert_eq!(rows[1].reply, EchoReply::NotExpected);
    assert_eq!(rows[1].captured_bytes, None);
    assert!(
        rows.iter()
            .all(|row| row.observation.unwrap().as_secs()
                < report.descriptor().requirements.timeout_s)
    );
    for selection in [
        &[][..],
        &[&active[0], &active[0]],
        &[&active[0], &active[2]],
    ] {
        assert!(queue.delivery_report(selection).is_err());
    }
    let json = report.to_json();
    assert!(
        !json.contains("joint-") && !json.contains("state.lock") && !json.contains("payload\":")
    );
    let compared = resources(&store, &json, "json");
    assert!(compared.contains(r#""below_request":["memory_max_bytes"]"#));
    assert!(compared.contains(r#""memory_max_bytes":-33554432"#));
    assert!(compared.contains(r#""cpu_quota_per_period":{"denominator":2,"numerator":1}"#));
    assert!(compared.contains(r#""states":{"cancelled":1,"failed":0,"succeeded":1}"#));
    assert!(compared.contains(r#""execution_authorized":false"#));
    let text = resources(&store, &json, "text");
    assert!(text.contains("2 | 1 | 1001 | concluída | eco | 0"));
    assert!(text.contains("1 | 1 | 1 | cancelada | sem resposta prevista | 25"));
    assert!(text.contains("33 554 432 bytes abaixo do pedido"));
    assert_eq!(store.pair(), before);
    assert_eq!(queue.reserved_bytes(), SLOT_BYTES);
    println!("{text}");
    drop(queue);
    let mut next = open(&store);
    assert!(next.delivery_report(&[&active[0]]).is_err());
    assert_eq!(next.jobs()[2].state, State::Interrupted);
}

#[test]
fn equal_ids_and_payloads_do_not_let_another_queue_supply_a_delivery() {
    let first = prepare(false);
    let second = prepare(false);
    let mut queue = create(&first);
    let mut other = create(&second);
    let mut a = queue.start(&[1, 2]).unwrap();
    let mut b = other.start(&[1]).unwrap();
    live::succeed(&first, &mut queue, &mut a[0]);
    live::succeed(&second, &mut other, &mut b[0]);
    live::succeed(&first, &mut queue, &mut a[1]);
    let before = first.pair();
    assert!(queue.delivery_report(&[&b[0]]).is_err());
    assert!(queue.delivery_report(&[&a[1], &b[0]]).is_err());
    assert!(queue.delivery_report(&[&a[0], &a[1]]).is_ok());
    assert_eq!(first.pair(), before);
    let marker = data(&first).join("unrelated");
    fs::write(&marker, b"keep").unwrap();
    assert!(queue.delivery_report(&[&a[0]]).is_err());
    assert_eq!(fs::read(&marker).unwrap(), b"keep");
    assert_eq!(first.pair(), before);
}

fn recorded() -> (Store, Vec<(Request, Vec<u8>)>) {
    let store = Store::new();
    let mut queue = store.create();
    queue.submit(&["secret-one", "secret-two"]).unwrap();
    let mut active = queue.start(&[1, 2]).unwrap();
    let mut pairs = Vec::new();
    for attempt in &mut active {
        let request = queue.issue(attempt).unwrap();
        let reply = confirmed(&queue, &request);
        let receipt = queue.complete(attempt, EMPTY, exited(&reply)).unwrap();
        assert_eq!(receipt.state, State::Succeeded);
        pairs.push((request, reply.stdout));
    }
    assert!(queue.delivery_report(&[&active[0]]).is_err());
    pairs.reverse();
    drop(queue);
    (store, pairs)
}

fn check(store: &Store, bytes: &[u8]) -> Invocation {
    check_at(store, &store.root, bytes)
}

fn check_at(store: &Store, root: &Path, bytes: &[u8]) -> Invocation {
    run(
        core()
            .args(["check-echo-log", "1"])
            .arg(&store.queue)
            .arg(root),
        bytes,
    )
}

#[test]
fn rejected_reply_and_valid_echo_with_late_exit_failure_both_keep_the_terminal_failure() {
    let store = Store::new();
    let mut queue = store.create();
    queue.submit(&["refused", "late"]).unwrap();
    let mut active = queue.start(&[1, 2]).unwrap();
    let first = queue.issue(&mut active[0]).unwrap();
    let refusal = probe(queue.descriptor(), &first, "reject");
    assert!(refusal.status.success());
    let rejected = queue
        .complete(&mut active[0], EMPTY, exited(&refusal))
        .unwrap();
    assert_eq!(rejected.state, State::Failed);
    let second = queue.issue(&mut active[1]).unwrap();
    let error = probe(queue.descriptor(), &second, "exit-nonzero");
    assert!(!error.status.success());
    // Esta resposta sintética válida acompanha uma saída nativa de falha.
    let echo = frame(&second);
    let failed = queue
        .complete(
            &mut active[1],
            EMPTY,
            Completion::Exited {
                exit: error.status,
                frame: Some(&echo),
            },
        )
        .unwrap();
    assert_eq!(failed.state, State::Failed);
    drop(queue);
    let before = store.pair();
    let bytes = pack(BOUNDED, &[(first, refusal.stdout), (second, echo)]);
    let report = check(&store, &bytes);
    assert!(report.status.success());
    let text = resources(&store, &String::from_utf8(report.stdout).unwrap(), "text");
    assert!(text.contains("1 | 1 | 1 | falhou | recusa | — | — | —"));
    assert!(text.contains("2 | 1 | 1001 | falhou | eco | — | — | —"));
    assert_eq!(store.pair(), before);
}

#[test]
fn a_shared_queue_rejects_an_ok_pair_after_cancellation_or_failed_launch() {
    let store = prepare(false);
    let mut queue = create(&store);
    let mut active = queue.start(&[1, 2, 3]).unwrap();
    live::succeed(&store, &mut queue, &mut active[0]);
    live::deliver(&store, &mut queue, &mut active[1], DeliveryChoice::Cancel);
    let failed = queue
        .complete(&mut active[2], EMPTY, Completion::LaunchFailed)
        .unwrap();
    assert_eq!(failed.state, State::Failed);
    assert!(queue.delivery_report(&[&active[0], &active[2]]).is_err());
    // Estes pares de teste têm os mesmos IDs e os mesmos bytes do perfil.
    // A primeira linha pode ser compatível sem atestar a origem do ficheiro.
    let (_source, mut pairs) = recorded();
    pairs.reverse();
    let valid = pack(BOUNDED, &pairs[..1]);
    let before = store.pair();
    let blocked = check_at(&store, data(&store), &valid);
    assert!(!blocked.status.success() && blocked.stdout.is_empty());
    drop(queue);
    let saved = check_at(&store, data(&store), &valid);
    assert!(saved.status.success());
    let json = String::from_utf8(saved.stdout).unwrap();
    assert!(json.contains(r#""shared":true"#) && json.contains(r#""original_verified":false"#));
    for id in [1001, 2001] {
        pairs[1].0.request_id = id;
        pairs[1].1 = frame(&pairs[1].0);
        let invalid = pack(BOUNDED, &pairs);
        let result = check_at(&store, data(&store), &invalid);
        assert_eq!(result.status.code(), Some(3));
        assert!(result.stdout.is_empty());
        assert!(matches!(
            EchoOutcomes::check_saved(&store.queue, data(&store), "1", &mut invalid.as_slice()),
            Err(EchoReviewError::Log(LogReviewError::WrongState(2)))
        ));
    }
    assert_eq!(store.pair(), before);
}

#[test]
fn saved_native_pairs_match_the_cli_without_inventing_a_supervisor_exit_or_duration() {
    let (store, pairs) = recorded();
    let before = store.pair();
    let bytes = pack(BOUNDED, &pairs);
    let saved =
        EchoOutcomes::check_saved(&store.queue, &store.root, "1", &mut bytes.as_slice()).unwrap();
    assert_eq!(saved.rows().len(), 2);
    assert_eq!(saved.rows()[0].request_id, 1001);
    assert_eq!(saved.rows()[1].request_id, 1);
    for row in saved.rows() {
        assert_eq!(row.reply, EchoReply::Valid(Status::Ok));
        assert_eq!(
            (row.supervisor_exit, row.captured_bytes, row.observation),
            (None, None, None)
        );
    }
    let cli = check(&store, &bytes);
    assert!(cli.status.success());
    let text = String::from_utf8(cli.stdout).unwrap();
    assert_eq!(text.trim_end(), saved.to_json());
    assert!(!text.contains("secret-") && !text.contains("single-queue"));
    let compared = resources(&store, &text, "json");
    assert!(compared.contains(r#""source":"saved_pairs""#));
    assert!(compared.contains(r#""observation_ns":null"#));
    assert!(compared.contains(r#""native_exit_verified":false"#));
    assert!(compared
        .contains(r#""deadline_minus_observation_ns":[{"difference":null,"request_id":1001}"#));
    assert_eq!(store.pair(), before);
}

#[test]
fn a_consistent_last_echo_still_requires_the_fixed_input_version_and_compiled_contract() {
    let (store, pairs) = recorded();
    let before = store.pair();
    let mut changed = pairs.clone();
    changed[1].0.payload[SLOT_BYTES - 1] ^= 1;
    changed[1].1 = frame(&changed[1].0);
    let mut stale = pairs.clone();
    stale[1].0.request_id += 1;
    stale[1].1 = frame(&stale[1].0);
    let declared = std::str::from_utf8(BOUNDED).unwrap();
    let shifted = declared.replace("memory_mib\t128", "memory_mib\t129");
    let other = declared.replace("artifact_sha256\t7", "artifact_sha256\t8");
    assert_ne!(other, declared);
    for bytes in [
        pack(BOUNDED, &changed),
        pack(BOUNDED, &stale),
        pack(shifted.as_bytes(), &pairs),
        pack(other.as_bytes(), &pairs),
    ] {
        let refused = check(&store, &bytes);
        assert_eq!(refused.status.code(), Some(3));
        assert!(refused.stdout.is_empty());
    }
    let mut truncated = pack(BOUNDED, &pairs);
    truncated.pop();
    let refused = check(&store, &truncated);
    assert_eq!(refused.status.code(), Some(2));
    assert!(refused.stdout.is_empty());
    assert_eq!(store.pair(), before);
}

struct ChangeOnRead<'a> {
    store: &'a Store,
    bytes: &'a [u8],
    after: Option<Vec<u8>>,
}

impl Read for ChangeOnRead<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if self.after.is_none() {
            let mut queue = self.store.open();
            queue.submit(&["unrelated"]).unwrap();
            drop(queue);
            self.after = Some(self.store.pair());
        }
        self.bytes.read(out)
    }
}

#[test]
fn reading_external_pairs_does_not_lock_the_owner_or_mix_two_publications() {
    let (store, pairs) = recorded();
    let bytes = pack(BOUNDED, &pairs);
    let mut input = ChangeOnRead {
        store: &store,
        bytes: &bytes,
        after: None,
    };
    assert!(matches!(
        EchoOutcomes::check_saved(&store.queue, &store.root, "1", &mut input),
        Err(EchoReviewError::Queue(_))
    ));
    assert_eq!(input.after.unwrap(), store.pair());
    let mut changed = pairs;
    changed[1].0.payload[0] ^= 1;
    changed[1].1 = frame(&changed[1].0);
    let wrong = pack(BOUNDED, &changed);
    assert!(matches!(
        EchoOutcomes::check_saved(&store.queue, &store.root, "1", &mut wrong.as_slice()),
        Err(EchoReviewError::Log(LogReviewError::DifferentOriginal(2)))
    ));
}
