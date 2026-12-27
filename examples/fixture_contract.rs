//! Exercício local. Os eventos de processo são simulados e não há dados de utilizador.
#![forbid(unsafe_code)]
#[path = "support/fixture_log.rs"]
mod envelope;
#[path = "../src/exchange_json.rs"]
mod exchange_json;
use biolab_core::{
    exchange::{encode_response, Request, Response, Status},
    queue::{
        fixture::{
            check_recorded_log, record_fixture_batch, CaptureEcho, Completion, FixtureAttempt,
            FixtureContracts, FixtureLog, FixtureReceipt, FixtureSpec,
        },
        ProcessCleanup, Queue, State, TrackedSnapshot,
    },
    recovery::{ReconcileAction, ReconcileRequest},
    workspace::TaskWorkspace,
};
use std::error::Error;
use std::fs;
use std::io::{self, Write};
use std::path::Path;
use std::process::{ExitCode, ExitStatus};

type Result<T> = std::result::Result<T, Box<dyn Error>>;
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;
const DESCRIPTOR: &[u8] = include_bytes!("../tests/fixtures/adapter-descriptor-v1.tsv");

fn simulated_batch(
    queue: &mut Queue,
    areas: &Path,
    attempts: Vec<FixtureAttempt>,
    statuses: &[Option<Status>],
    messages: &mut Vec<(Request, Vec<u8>)>,
) -> Result<Vec<FixtureReceipt>> {
    if attempts.len() != statuses.len() {
        return Err("número de eventos inválido".into());
    }
    let mut attempts = attempts;
    let mut observed = Vec::new();
    let start = messages.len();
    for (attempt, status) in attempts.iter_mut().zip(statuses) {
        let frame;
        let completion = if let Some(status) = status {
            let request = attempt.request(queue)?;
            frame = encode_response(
                request,
                &Response {
                    request_id: request.request_id,
                    status: *status,
                    payload: if *status == Status::Ok {
                        request.payload.clone()
                    } else {
                        Vec::new()
                    },
                },
            );
            messages.push((request.clone(), frame.clone()));
            Completion::Exited {
                exit: ExitStatus::default(),
                frame: Some(&frame),
            }
        } else {
            Completion::Interrupted(ExitStatus::default())
        };
        observed.push(attempt.observe(queue)?.complete(EMPTY, completion)?);
    }
    let receipts = record_fixture_batch(queue, observed)?;
    let originals: Vec<_> = attempts
        .iter()
        .zip(statuses)
        .filter_map(|(attempt, status)| status.map(|_| attempt))
        .collect();
    if !originals.is_empty() {
        let log = envelope::pack(DESCRIPTOR, &messages[start..]);
        check_recorded_log(queue, &originals, "1", &mut log.as_slice())?;
    }
    let selection: Vec<_> = receipts
        .iter()
        .map(|receipt| ReconcileRequest {
            id: receipt.id,
            action: if receipt.state == State::Interrupted {
                ReconcileAction::Retry
            } else {
                ReconcileAction::Finish
            },
        })
        .collect();
    let mut owners: Vec<_> = attempts
        .into_iter()
        .map(FixtureAttempt::into_custody)
        .collect();
    let review = queue.prepare_reconciliation(areas, &mut owners, &selection)?;
    let mut trees = Vec::new();
    for request in &selection {
        trees.push(review.begin_observation(request.id)?.complete(EMPTY));
    }
    review.record(queue, trees)?;
    Ok(receipts)
}

fn exercise(root: &Path) -> Result<(Vec<FixtureReceipt>, FixtureLog)> {
    let mut messages = Vec::new();
    let path = root.join("queue");
    let areas = root.join("areas");
    fs::create_dir(&areas)?;
    let mut queue = Queue::create_tracked(&path, &areas)?;
    let mut contracts = FixtureContracts::new(
        &queue,
        "1",
        include_bytes!("../tests/fixtures/adapter-catalog-v1.tsv"),
    )?;
    let specs = ["echo", "reject", "interrupt"].map(|key| FixtureSpec {
        key,
        descriptor: DESCRIPTOR,
        payload: b"fixture\x00\xff",
        capture: CaptureEcho::File { max_bytes: 9 },
    });
    let ids = contracts.submit(&mut queue, &specs)?;
    let attempts = contracts.start(&mut queue, &areas, &ids)?;
    let mut receipts = simulated_batch(
        &mut queue,
        &areas,
        attempts,
        &[Some(Status::Ok), Some(Status::Rejected), None],
        &mut messages,
    )?;
    drop(queue);
    let mut queue = Queue::open_tracked(&path)?;
    if contracts.submit(&mut queue, &specs)? != ids {
        return Err("submissão divergente".into());
    }
    let retry = contracts.start(&mut queue, &areas, &ids[2..])?;
    receipts.extend(simulated_batch(
        &mut queue,
        &areas,
        retry,
        &[Some(Status::Ok)],
        &mut messages,
    )?);
    let document = TrackedSnapshot::parse(&fs::read(path)?)?;
    if document.binding_count() != 0
        || fs::read_dir(areas)?.next().is_some()
        || !document
            .jobs()
            .iter()
            .map(|job| (job.state, job.attempts))
            .eq([
                (State::Succeeded, 1),
                (State::Failed, 1),
                (State::Succeeded, 2),
            ])
        || !receipts
            .iter()
            .map(|receipt| receipt.captured_bytes)
            .eq([Some(9), None, None, Some(9)])
    {
        return Err("resultado inesperado".into());
    }
    let saved = envelope::pack(DESCRIPTOR, &messages);
    let review = document.check_fixture_log("1", &mut saved.as_slice())?;
    Ok((receipts, review))
}

fn demo() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let json = match (args.next(), args.next()) {
        (None, None) => false,
        (Some(flag), None) if flag == "--attempts" => true,
        _ => return Err("só se admite --attempts".into()),
    };
    let work = TaskWorkspace::create(&std::env::temp_dir(), "contract-demo")?;
    let result = exercise(work.path());
    work.finish()?;
    let (receipts, report) = result?;
    let mut stdout = io::stdout().lock();
    if json {
        writeln!(stdout, "{}", exchange_json::fixture_log_json(report, true))?;
        stdout.flush()?;
        return Ok(());
    }
    writeln!(
        stdout,
        "Simulação local de fixture-echo. Sem processo externo, GPU ou execução científica."
    )?;
    writeln!(
        stdout,
        "Tarefa | Tentativa | Pedido | Estado | Bytes guardados antes da limpeza"
    )?;
    for receipt in receipts {
        writeln!(
            stdout,
            "{} | {} | {} | {} | {}",
            receipt.id.job_id,
            receipt.id.attempt,
            receipt.request_id,
            receipt.state.as_str(),
            receipt
                .captured_bytes
                .map_or_else(|| "—".into(), |n| n.to_string())
        )?;
    }
    writeln!(
        stdout,
        "Três tarefas e quatro tentativas. Fila reaberta e áreas temporárias removidas."
    )?;
    stdout.flush()?;
    Ok(())
}

fn main() -> ExitCode {
    if demo().is_err() {
        let _ = writeln!(io::stderr(), "Não foi possível concluir o exercício local.");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}
