//! Exercita a API real sem produtor ou processo externo. Só o HTML sai
//! deste exemplo. A árvore temporária inteira pertence à demonstração.
#![forbid(unsafe_code)]

use biolab_core::{
    queue::{ProcessCleanup, Queue, TrackedSnapshot},
    recovery_view::{self, Source},
    workspace::{OutputPlan, Quota, TaskWorkspace},
};
use std::error::Error;
use std::fs;
use std::io::{self, Write};
use std::path::Path;
use std::process::ExitCode;

fn review(root: &Path) -> Result<String, Box<dyn Error>> {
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
    let _reopened = Queue::open_tracked(&path)?;
    pair.extend_from_slice(b"===\n");
    pair.extend(fs::read(&path)?);
    let snapshot = TrackedSnapshot::parse_reopening(&pair)?.ok_or("reabertura inesperada")?;
    let html = recovery_view::html(&snapshot, &areas, Source::Synthetic)?;
    unassigned.finish()?;
    Ok(html)
}

fn demo() -> Result<(), Box<dyn Error>> {
    if std::env::args_os().len() != 1 {
        return Err("a demonstração não recebe argumentos".into());
    }
    let work = TaskWorkspace::create(&std::env::temp_dir(), "review-demo")?;
    let report = review(work.path());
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
