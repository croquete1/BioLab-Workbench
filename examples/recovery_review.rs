//! Exercita a API real sem produtor ou processo externo. A árvore temporária
//! inteira pertence à demonstração. Nenhum modo recebe um caminho do operador.
#![forbid(unsafe_code)]

use biolab_core::{
    queue::{ChangeReview, ProcessCleanup, Queue, QueueChange, State, TrackedSnapshot},
    recovery_view::{self, terminal::confirm, Source},
    workspace::{OutputPlan, Quota, TaskWorkspace},
};
use std::error::Error;
use std::fs;
use std::io::{self, IsTerminal, Write};
use std::path::Path;
use std::process::ExitCode;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Report,
    Preview,
    Practice,
}

fn decide(review: &ChangeReview) -> io::Result<bool> {
    let mut out = io::stdout().lock();
    writeln!(
        out,
        "Demonstração sintética · A fila temporária pertence a este exercício."
    )?;
    confirm(review, &mut io::stdin().lock(), &mut out)
}

fn review(root: &Path, mode: Mode) -> Result<String, Box<dyn Error>> {
    let path = root.join("queue");
    let areas = root.join("areas");
    fs::create_dir(&areas)?;
    let mut queue = Queue::create_tracked(&path, &areas)?;
    queue.submit_batch(&[
        ("a", "fixture"),
        ("b", "fixture"),
        ("c", "fixture"),
        ("d", "fixture"),
        ("e", "fixture"),
    ])?;
    let quota = Quota {
        max_total_bytes: 8,
        max_files: 1,
        max_entries: 2,
    };
    let mut requests = Vec::new();
    for job in queue.jobs().iter().take(4) {
        requests.push((job.clone(), OutputPlan::new(&["item"], quota)?));
    }
    let mut owners = queue.start_custodied_batch(&areas, requests)?;
    owners[0].write_output(&queue, "item", b"fixture")?;
    queue.cancel(2)?;
    queue.interrupt(3)?;
    // Nenhum processo foi iniciado. A prova de libertação não chega à fila.
    let pending = owners[2].recovery(&queue)?;
    drop(queue.release_custodied(pending, ProcessCleanup::ConfirmedEmpty)?);
    let mut pair = fs::read(&path)?;
    drop(owners);
    drop(queue);
    let unassigned = TaskWorkspace::create(&areas, "attempt")?;
    let interruption = ChangeReview::prepare(&path, &areas, QueueChange::InterruptRunning)?;
    if mode == Mode::Practice && !decide(&interruption)? {
        return Ok("Exercício terminado sem registar interrupções.".into());
    }
    interruption.record()?;
    pair.extend_from_slice(b"===\n");
    pair.extend(fs::read(&path)?);
    let snapshot = TrackedSnapshot::parse_reopening(&pair)?.ok_or("reabertura inesperada")?;
    if mode == Mode::Report {
        let html = recovery_view::html(&snapshot, &areas, Source::Synthetic)?;
        unassigned.finish()?;
        return Ok(html);
    }
    let change = ChangeReview::prepare(
        &path,
        &areas,
        QueueChange::CancelInterrupted(&[(1, 1), (4, 1)]),
    )?;
    if mode == Mode::Preview {
        let html = recovery_view::change_html(&change, Source::Synthetic)?;
        unassigned.finish()?;
        return Ok(html);
    }
    if !decide(&change)? {
        return Ok("Interrupções registadas. Exercício terminado sem novos cancelamentos.".into());
    }
    let first = change
        .selected()
        .next()
        .ok_or("área em falta")?
        .1
        .name
        .clone();
    change.record()?;
    let after = TrackedSnapshot::parse(&fs::read(&path)?)?;
    let states = after.jobs().iter().map(|job| job.state).collect::<Vec<_>>();
    if states
        != [
            State::Cancelled,
            State::Cancelled,
            State::Interrupted,
            State::Cancelled,
            State::Queued,
        ]
        || after.binding_count() != 4
        || fs::read(areas.join(first).join("item"))? != b"fixture"
    {
        return Err("verificação final falhou".into());
    }
    unassigned.finish()?;
    Ok("Exercício concluído. Tarefas 1 e 4 canceladas. A saída da tarefa 1 ficou intacta até à limpeza da demonstração.".into())
}

fn demo() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args_os().skip(1);
    let mode = match (args.next(), args.next()) {
        (None, None) => Mode::Report,
        (Some(arg), None) if arg == "--preview" => Mode::Preview,
        (Some(arg), None)
            if arg == "--practice" && io::stdin().is_terminal() && io::stdout().is_terminal() =>
        {
            Mode::Practice
        }
        _ => return Err("opção inválida".into()),
    };
    let work = TaskWorkspace::create(&std::env::temp_dir(), "review-demo")?;
    let report = review(work.path(), mode);
    work.finish()?;
    let mut out = io::stdout().lock();
    writeln!(out, "{}", report?)?;
    out.flush()?;
    Ok(())
}

fn main() -> ExitCode {
    if demo().is_err() {
        let _ = writeln!(
            io::stderr(),
            "Não foi possível concluir a demonstração local."
        );
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}
