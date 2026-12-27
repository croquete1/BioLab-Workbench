//! Exercício local. Os eventos de processo são simulados e não há dados de utilizador.
#![forbid(unsafe_code)]
use biolab_core::{
    exchange::{encode_response, Response, Status},
    queue::{
        fixture::{
            record_fixture_batch, CaptureEcho, Completion, FixtureAttempt, FixtureContracts,
            FixtureReceipt, FixtureSpec,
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

fn simulated_batch(
    queue: &mut Queue,
    areas: &Path,
    attempts: Vec<FixtureAttempt>,
    statuses: &[Option<Status>],
) -> Result<Vec<FixtureReceipt>> {
    if attempts.len() != statuses.len() {
        return Err("número de eventos inválido".into());
    }
    let mut attempts = attempts;
    let mut observed = Vec::new();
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

fn exercise(root: &Path) -> Result<Vec<FixtureReceipt>> {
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
        descriptor: include_bytes!("../tests/fixtures/adapter-descriptor-v1.tsv"),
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
    Ok(receipts)
}

fn demo() -> Result<()> {
    if std::env::args_os().len() != 1 {
        return Err("a demonstração não aceita argumentos".into());
    }
    let work = TaskWorkspace::create(&std::env::temp_dir(), "contract-demo")?;
    let result = exercise(work.path());
    work.finish()?;
    let receipts = result?;
    let mut stdout = io::stdout().lock();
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
