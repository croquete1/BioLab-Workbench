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
            CaptureEcho, Completion, FixtureCustodian, FixtureError, FixtureLog, FixtureReceipt,
            FixtureSpec,
        },
        history::{read_history_file, RecoveryHistory},
        ProcessCleanup, Queue, RecoveryError, State, TrackedSnapshot,
    },
    recovery::{AttemptId, BatchError, ReconcileAction, ReconcileRequest, ReleaseError},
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

type Messages = Vec<(Request, Vec<u8>)>;

fn simulated_batch(
    owner: &mut FixtureCustodian,
    queue: &mut Queue,
    ids: &[AttemptId],
    statuses: &[Option<Status>],
    messages: &mut Messages,
) -> Result<Vec<FixtureReceipt>> {
    if ids.len() != statuses.len() {
        return Err("número de eventos inválido".into());
    }
    let start = messages.len();
    let mut observed = Vec::new();
    let mut complete = Vec::new();
    for (&id, &status) in ids.iter().zip(statuses) {
        let dispatch = owner.dispatch(queue, id)?;
        let frame;
        let completion = if let Some(status) = status {
            let request = dispatch.request();
            frame = encode_response(
                request,
                &Response {
                    request_id: request.request_id,
                    status,
                    payload: if status == Status::Ok {
                        request.payload.clone()
                    } else {
                        Vec::new()
                    },
                },
            );
            messages.push((request.clone(), frame.clone()));
            complete.push(id);
            Completion::Exited {
                exit: ExitStatus::default(),
                frame: Some(&frame),
            }
        } else {
            Completion::Interrupted(ExitStatus::default())
        };
        observed.push(dispatch.complete(EMPTY, completion));
    }
    let receipts = owner.record(queue, observed)?;
    if !complete.is_empty() {
        let log = envelope::pack(DESCRIPTOR, &messages[start..]);
        owner.check_log(queue, &complete, "1", &mut log.as_slice())?;
    }
    Ok(receipts)
}

fn reconcile(
    owner: &mut FixtureCustodian,
    queue: &mut Queue,
    selection: &[ReconcileRequest],
    history: Option<&Path>,
    observed: ProcessCleanup,
) -> Result<()> {
    let batch = owner.prepare(queue, selection)?;
    let batch = match history {
        Some(path) => batch.with_history(None, path)?,
        None => batch,
    };
    let mut trees = Vec::new();
    for request in selection {
        let pending = batch.begin_observation(request.id)?;
        trees.push(pending.complete(observed));
    }
    batch.record(queue, trees)?;
    if owner.refresh(queue)? != 0 {
        return Err("ficaram guardas por confirmar".into());
    }
    Ok(())
}

fn after_loss(
    owner: &mut FixtureCustodian,
    mut queue: Queue,
    path: &Path,
    areas: &Path,
    selection: &[ReconcileRequest],
) -> Result<Queue> {
    let id = selection.last().ok_or("falta a tentativa")?.id;
    let lost = owner.dispatch(&queue, id)?;
    drop(lost);
    if !matches!(owner.dispatch(&queue, id), Err(FixtureError::Sealed)) {
        return Err("foi possível repetir a entrega".into());
    }
    drop(queue);
    queue = Queue::open_tracked(path)?;
    let before = fs::read(path)?;
    let report = owner.inspect(&queue)?;
    let history = path.with_extension("history.tsv");
    let batch = owner
        .prepare(&queue, selection)?
        .with_history(None, &history)?;
    let mut trees = Vec::new();
    for request in selection {
        let pending = batch.begin_observation(request.id)?;
        trees.push(pending.complete(if request.id == id {
            ProcessCleanup::Unconfirmed
        } else {
            EMPTY
        }));
    }
    if !matches!(
        batch.record(&mut queue, trees),
        Err(BatchError::Release(ReleaseError::Observation(
            RecoveryError::CleanupUnconfirmed
        )))
    ) || history.try_exists()?
        || fs::read(path)? != before
        || report != owner.inspect(&queue)?
    {
        return Err("a falta de observação não preservou o lote".into());
    }
    // Só existem os ecos simulados neste processo. Nenhum trabalhador foi criado.
    reconcile(owner, &mut queue, selection, Some(&history), EMPTY)?;
    drop(queue);
    let bytes = read_history_file(&history)?;
    let proof = RecoveryHistory::parse(&bytes)?.inspect_current(path, areas)?;
    if proof.steps().len() != 1
        || proof.steps()[0].requeued != 1
        || proof.steps()[0].terminal_released != 2
        || proof.pending() != 0
    {
        return Err("histórico divergente".into());
    }
    Ok(Queue::open_tracked(path)?)
}

fn exercise(root: &Path, loss: bool) -> Result<(Vec<FixtureReceipt>, FixtureLog)> {
    let mut messages = Vec::new();
    let path = root.join("queue");
    let areas = root.join("areas");
    fs::create_dir(&areas)?;
    let mut queue = Queue::create_tracked(&path, &areas)?;
    let mut owner = FixtureCustodian::new(
        &queue,
        &areas,
        "1",
        include_bytes!("../tests/fixtures/adapter-catalog-v1.tsv"),
    )?;
    let specs = ["echo", "reject", "interrupt"].map(|key| FixtureSpec {
        key,
        descriptor: DESCRIPTOR,
        payload: b"fixture\x00\xff",
        capture: CaptureEcho::File { max_bytes: 9 },
    });
    let ids = owner.submit(&mut queue, &specs)?;
    let attempts = owner.start(&mut queue, &ids)?;
    let selection: Vec<_> = attempts
        .iter()
        .map(|&id| ReconcileRequest {
            id,
            action: if id.job_id == ids[2] {
                ReconcileAction::Retry
            } else {
                ReconcileAction::Finish
            },
        })
        .collect();
    let outcomes = [Some(Status::Ok), Some(Status::Rejected), None];
    let count = if loss { 2 } else { 3 };
    let mut receipts = simulated_batch(
        &mut owner,
        &mut queue,
        &attempts[..count],
        &outcomes[..count],
        &mut messages,
    )?;
    if loss {
        queue = after_loss(&mut owner, queue, &path, &areas, &selection)?;
    } else {
        reconcile(&mut owner, &mut queue, &selection, None, EMPTY)?;
        drop(queue);
        queue = Queue::open_tracked(&path)?;
    }
    if owner.submit(&mut queue, &specs)? != ids {
        return Err("submissão divergente".into());
    }
    let retry = owner.start(&mut queue, &ids[2..])?;
    receipts.extend(simulated_batch(
        &mut owner,
        &mut queue,
        &retry,
        &[Some(Status::Ok)],
        &mut messages,
    )?);
    reconcile(
        &mut owner,
        &mut queue,
        &[ReconcileRequest {
            id: retry[0],
            action: ReconcileAction::Finish,
        }],
        None,
        EMPTY,
    )?;
    let document = TrackedSnapshot::parse(&fs::read(path)?)?;
    let expected: &[Option<u64>] = if loss {
        &[Some(9), None, Some(9)]
    } else {
        &[Some(9), None, None, Some(9)]
    };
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
            .eq(expected.iter().copied())
    {
        return Err("resultado inesperado".into());
    }
    let saved = envelope::pack(DESCRIPTOR, &messages);
    let review = document.check_fixture_log("1", &mut saved.as_slice())?;
    Ok((receipts, review))
}

fn demo() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let (json, loss) = match (args.next(), args.next()) {
        (None, None) => (false, false),
        (Some(flag), None) if flag == "--attempts" => (true, false),
        (Some(flag), None) if flag == "--custody" => (false, true),
        _ => return Err("só se admite --attempts ou --custody".into()),
    };
    let work = TaskWorkspace::create(&std::env::temp_dir(), "contract-demo")?;
    let result = exercise(work.path(), loss);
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
    if loss {
        writeln!(
            stdout,
            "Observador perdido na tentativa 3/1. Sem recibo nem segunda entrega."
        )?;
        writeln!(
            stdout,
            "Sem confirmação de saída, a fila e as áreas ficaram intactas."
        )?;
        writeln!(
            stdout,
            "Histórico confirmado. Duas áreas terminais libertadas e uma retoma."
        )?;
    }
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
