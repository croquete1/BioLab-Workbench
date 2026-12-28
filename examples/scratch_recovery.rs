//! Ensaio local de armazenamento. Nenhum processo produtor é lançado.
#![forbid(unsafe_code)]
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
#[path = "support/scratch_quota.rs"]
mod quota;
use biolab_core::{
    queue::{
        scratch::{
            check_recovery_decision_from_file, review_reopening, Finish, Publication,
            RecoveryAction, RecoveryItem, RecoveryMatch, RecoveryPlan, ScratchQueue, SLOT_BYTES,
        },
        ProcessCleanup, State,
    },
    recovery::AttemptId,
    recovery_view::terminal::confirm_scratch,
    workspace::TaskWorkspace,
};
use std::error::Error;
use std::fs;
use std::io::{self, IsTerminal, Write};
use std::path::Path;
use std::process::ExitCode;

type Result<T> = std::result::Result<T, Box<dyn Error>>;
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

fn confirmed(
    path: &Path,
    root: &Path,
    action: RecoveryAction<'_>,
    destination: &str,
    input: &mut impl io::BufRead,
    output: &mut impl Write,
) -> Result<bool> {
    let saved = path.with_file_name(destination);
    let queued = fs::read(path)?;
    let checkpoint = path.with_extension("checkpoint.lock");
    let recorded = fs::read(&checkpoint)?;
    let capture = RecoveryPlan::prepare(path, root, action)?.preserve_before(&saved)?;
    writeln!(
        output,
        "O exercício guarda a cópia privada antes da decisão e remove-a no fim."
    )?;
    if !confirm_scratch(capture.plan(), input, output)? {
        if saved.try_exists()? || fs::read(path)? != queued || fs::read(checkpoint)? != recorded {
            return Err("os ficheiros mudaram durante a desistência".into());
        }
        return Ok(false);
    }
    let ready = capture.save()?;
    if fs::read(path)? != queued || fs::read(checkpoint)? != recorded {
        return Err("a cópia alterou a fila".into());
    }
    let receipt = ready.record()?;
    let checked = check_recovery_decision_from_file(path, root, &saved, action)?
        .ok_or("publicação divergente")?;
    if checked.outcome != RecoveryMatch::Applied
        || checked.current != receipt.after
        || checked
            .remaining()
            .is_some_and(|remaining| !remaining.is_empty())
    {
        return Err("recibo divergente".into());
    }
    writeln!(
        output,
        "Gravação e releitura confirmadas. Tarefas alteradas {}",
        receipt.changed
    )?;
    Ok(true)
}

fn practice_batch() -> Result<()> {
    if !(io::stdin().is_terminal() && io::stdout().is_terminal()) {
        return Err("a prática exige um terminal".into());
    }
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "batch-demo")?;
    let root = owner.path().join("slots");
    let path = owner.path().join("queue");
    fs::create_dir(&root)?;
    let mut store = ScratchQueue::create(&path, &root)?;
    let ids = store.submit(&["keep", "abandon", "cancel", "other"])?;
    let running = store.start(&[(ids[0], b"one"), (ids[1], b"two")])?;
    let items = [
        RecoveryItem::Hold(running[0].id()),
        RecoveryItem::Abandon(running[1].id()),
        RecoveryItem::CancelWaiting(AttemptId {
            job_id: ids[2],
            attempt: 0,
        }),
    ];
    let other = store.jobs()[3].clone();
    drop(store);
    let mut output = io::stdout().lock();
    writeln!(
        output,
        "Lote privado sem trabalhadores. A quarta tarefa fica fora da decisão."
    )?;
    let applied = confirmed(
        &path,
        &root,
        RecoveryAction::Resolve(&items),
        "lote.tsv",
        &mut io::stdin().lock(),
        &mut output,
    )?;
    if applied {
        let queue = ScratchQueue::open(&path, &root)?;
        if queue.jobs().last() != Some(&other)
            || !queue
                .jobs()
                .iter()
                .map(|job| (job.attempts, job.state))
                .eq([
                    (1, State::Interrupted),
                    (1, State::Cancelled),
                    (0, State::Cancelled),
                    (0, State::Queued),
                ])
        {
            return Err("decisão de lote divergente".into());
        }
        writeln!(
            output,
            "1/1 interrompida. 2/1 e 3/0 canceladas. 4/0 continua em espera."
        )?;
    } else {
        writeln!(output, "Sem gravação. Os dois ficheiros ficaram intactos.")?;
    }
    if fs::read_dir(&root)?.next().is_some() {
        return Err("entrada inesperada na área".into());
    }
    owner.finish()?;
    output.flush()?;
    Ok(())
}

fn practice(path: &Path, root: &Path, unknown: AttemptId) -> Result<bool> {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    writeln!(
        output,
        "Exercício com três tarefas privadas e sem trabalhadores externos."
    )?;
    writeln!(output, "A primeira terminou. Depois das duas confirmações, o exercício repete a escrita local da segunda e verifica o cancelamento da terceira.")?;
    for (action, destination, stopped) in [
        (
            RecoveryAction::Interrupt,
            "interrupcao.tsv",
            "Sem gravação.",
        ),
        (
            RecoveryAction::Abandon(&[unknown]),
            "desistencia.tsv",
            "Sem novos cancelamentos.",
        ),
    ] {
        if !confirmed(path, root, action, destination, &mut input, &mut output)? {
            writeln!(output, "{stopped}")?;
            output.flush()?;
            return Ok(false);
        }
    }
    Ok(true)
}

fn exercise(interactive: bool) -> Result<()> {
    if interactive && !(io::stdin().is_terminal() && io::stdout().is_terminal()) {
        return Err("a prática exige um terminal".into());
    }
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-demo")?;
    let root = owner.path().join("slots");
    let path = owner.path().join("queue");
    fs::create_dir(&root)?;
    let mut store = ScratchQueue::create(&path, &root)?;
    let ids = store.submit(&["finished", "stopped", "unknown"])?;
    let data = vec![0x54; SLOT_BYTES];
    let refs = store.start(&[(ids[0], &data), (ids[1], b"two"), (ids[2], b"three")])?;
    let reserved = store.reserved_bytes();
    store.append(&refs[0], &data)?;
    store.finish(&refs[0], Finish::Verify, EMPTY)?;
    store.append(&refs[1], b"tw")?;
    // Perda da memória do dono. Os testes cobrem também terminação sem Drop.
    let stopped = refs[1].id();
    let unknown = refs[2].id();
    drop(refs);
    drop(store);
    if fs::read_dir(&root)?.next().is_some() {
        return Err("ficou uma entrada sem guarda".into());
    }
    let review = review_reopening(&path, &root)?;
    if review.publication().summary.publication != Publication::Settled
        || !review
            .pending()
            .iter()
            .map(|item| (item.job_id, item.attempt, item.state))
            .eq([stopped, unknown].map(|id| (id.job_id, id.attempt, State::Running)))
    {
        return Err("a publicação diverge das duas tentativas observadas".into());
    }
    let mut store = if interactive {
        drop(review);
        if !practice(&path, &root, unknown)? {
            owner.finish()?;
            return Ok(());
        }
        ScratchQueue::open(&path, &root)?
    } else {
        let mut store = ScratchQueue::open_reviewed(review)?;
        if store
            .jobs()
            .iter()
            .filter(|j| j.state == State::Interrupted)
            .count()
            != 2
        {
            return Err("interrupções inesperadas".into());
        }
        let third = store.review(unknown)?;
        if store
            .retry(&[(&third, ProcessCleanup::Unconfirmed)])
            .is_ok()
        {
            return Err("retoma sem prova".into());
        }
        store.abandon(&[&third])?;
        store
    };
    // Toda a escrita foi feita neste processo, sem filhos.
    let second = store.review(stopped)?;
    store.retry(&[(&second, EMPTY)])?;
    let next = store.start(&[(ids[1], b"two")])?;
    store.append(&next[0], b"two")?;
    store.finish(&next[0], Finish::Verify, EMPTY)?;
    drop(store);
    let store = ScratchQueue::open(&path, &root)?;
    let rows: Vec<_> = store
        .jobs()
        .iter()
        .map(|j| (j.id, j.attempts, j.state))
        .collect();
    if rows
        != [
            (1, 1, State::Succeeded),
            (2, 2, State::Succeeded),
            (3, 1, State::Cancelled),
        ]
    {
        return Err("decisões divergentes".into());
    }
    drop(store);
    owner.finish()?;
    let mut out = io::stdout().lock();
    writeln!(
        out,
        "Reserva inicial de {reserved} bytes. Duas interrupções, uma retoma e uma desistência."
    )?;
    writeln!(out, "Tarefa | Tentativas | Estado")?;
    for (id, attempts, state) in rows {
        writeln!(out, "{id} | {attempts} | {}", state.as_str())?;
    }
    out.flush()?;
    Ok(())
}

fn run() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    match (args.next(), args.next()) {
        (None, None) => exercise(false),
        (Some(arg), None) if arg == "--practice" => exercise(true),
        (Some(arg), None) if arg == "--practice-batch" => practice_batch(),
        #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
        (Some(arg), None) if arg == "--prove-tmpfs" => quota::prove(),
        _ => Err("argumentos inválidos".into()),
    }
}

fn main() -> ExitCode {
    if run().is_err() {
        let _ = writeln!(
            io::stderr(),
            "Não foi possível confirmar o ensaio de armazenamento."
        );
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}
