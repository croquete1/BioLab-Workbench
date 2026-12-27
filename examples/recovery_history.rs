//! Exercício descartável com sete áreas sintéticas. Nenhum produtor externo,
//! caminho de entrada, tarefa científica ou direito de limpeza sobre dados reais.
#![forbid(unsafe_code)]

use biolab_core::{
    queue::{
        history::{read_history_file, save_capture, Capture, RecoveryHistory},
        ProcessCleanup, Queue, TrackedSnapshot,
    },
    recovery::{AttemptId, CustodyCondition, ReconcileAction, ReconcileRequest},
    recovery_view::{comparison_html, history_html, inspection_html, Source},
    workspace::{OutputPlan, Quota, TaskWorkspace},
};
use std::error::Error;
use std::fs;
use std::io::{self, IsTerminal, Write};
use std::path::Path;
use std::process::ExitCode;

enum Mode {
    History,
    Archive,
    Compare,
    Inspect,
}

fn exercise(root: &Path, mode: Mode) -> Result<String, Box<dyn Error>> {
    let path = root.join("queue");
    let areas = root.join("areas");
    fs::create_dir(&areas)?;
    let mut queue = Queue::create_tracked(&path, &areas)?;
    let keys = [
        "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
    ];
    queue.submit_batch(&keys.map(|key| (key, "fixture")))?;
    let quota = Quota {
        max_total_bytes: 8,
        max_files: 1,
        max_entries: 2,
    };
    let mut requests = Vec::new();
    for job in &queue.jobs()[..7] {
        requests.push((job.clone(), OutputPlan::new(&["item"], quota)?));
    }
    let mut owners = queue.start_custodied_batch(&areas, requests)?;
    let [a, b, c, ..] = owners.as_mut_slice() else {
        return Err("número de áreas inesperado".into());
    };
    a.write_output(&queue, "item", b"fixture")?;
    let mut partial = b.begin_output(&queue, "item", 7)?;
    partial.append(&queue, b"p")?;
    drop(partial);
    queue.succeed(5)?;
    queue.fail(6)?;
    let selected = queue.inspect_areas(&areas)?.areas[0].name.clone();
    let former = fs::read_dir(&areas)?
        .collect::<Result<Vec<_>, _>>()?
        .into_iter()
        .find(|entry| entry.file_name() == selected.as_str())
        .ok_or("área da demonstração não encontrada")?
        .path();
    let initial = Capture::Begin.from_queue(&queue, &areas)?;
    drop(queue);
    let mut queue = Queue::open_tracked(&path)?;
    let interrupted = Capture::After {
        previous: initial.as_bytes(),
        decision: "interrupt",
    }
    .from_queue(&queue, &areas)?;
    let current = TrackedSnapshot::parse(&fs::read(&path)?)?;
    queue.cancel_reviewed(&current, &[2, 4])?;
    let cancelled = Capture::After {
        previous: interrupted.as_bytes(),
        decision: "cancel\t2/1\t4/1",
    }
    .from_queue(&queue, &areas)?;

    // Não há processos na demonstração. Perder a confirmação da terceira
    // área deixa um registo ainda pendente e uma pasta não localizada.
    let empty = ProcessCleanup::ConfirmedEmpty;
    drop(queue.release_custodied(c.recovery(&queue)?, empty)?);
    drop(owners.remove(2));
    owners.reverse();
    let report = queue.inspect_custody(&areas, &owners)?;
    if report.attempts[2].condition != CustodyCondition::NoGuard {
        return Err("a tentativa sem guarda deve continuar visível".into());
    }
    let previous = root.join("before.tsv");
    let result = root.join("after.tsv");
    save_capture(&previous, cancelled.as_bytes())?;
    let select = |job_id, action| ReconcileRequest {
        id: AttemptId { job_id, attempt: 1 },
        action,
    };
    let choices = [
        select(1, ReconcileAction::Retry),
        select(2, ReconcileAction::Finish),
        select(5, ReconcileAction::Finish),
        select(6, ReconcileAction::Finish),
    ];
    let batch = queue
        .prepare_reconciliation(&areas, &mut owners, &choices)?
        .with_history(Some(&previous), &result)?;
    let observations = choices
        .iter()
        .map(|choice| {
            batch
                .begin_observation(choice.id)
                .map(|pending| pending.complete(empty))
        })
        .collect::<Result<Vec<_>, _>>()?;
    batch.record(&mut queue, observations)?;
    drop(owners);
    drop(queue);
    if matches!(mode, Mode::Compare) {
        let diff = RecoveryHistory::from_file(&previous)?.compare_current(&path, &areas)?;
        return Ok(comparison_html(&diff, Source::Synthetic)?);
    }
    let history = String::from_utf8(read_history_file(&result)?)?;
    if matches!(mode, Mode::Archive) {
        return Ok(history);
    }
    // Nova pasta do próprio exemplo. O nome reaparece após a publicação.
    fs::create_dir(former)?;
    let extra = TaskWorkspace::create(&areas, "attempt")?;
    let html = if matches!(mode, Mode::Inspect) {
        let report = RecoveryHistory::from_file(&previous)?.inspect_comparison(&path, &areas)?;
        inspection_html(&report, Source::Synthetic)?
    } else {
        let inspected =
            RecoveryHistory::parse(history.as_bytes())?.inspect_current(&path, &areas)?;
        history_html(&inspected, Source::Synthetic)?
    };
    extra.finish()?;
    Ok(html)
}

fn demo() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args_os().skip(1);
    let mode = match (args.next(), args.next()) {
        (None, None) => Mode::History,
        (Some(arg), None) if arg == "--archive" && !io::stdout().is_terminal() => Mode::Archive,
        (Some(arg), None) if arg == "--compare" => Mode::Compare,
        (Some(arg), None) if arg == "--inspect" => Mode::Inspect,
        _ => return Err("opção inválida".into()),
    };
    let work = TaskWorkspace::create(&std::env::temp_dir(), "history-demo")?;
    let report = exercise(work.path(), mode);
    work.finish()?;
    let mut out = io::stdout().lock();
    out.write_all(report?.as_bytes())?;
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
