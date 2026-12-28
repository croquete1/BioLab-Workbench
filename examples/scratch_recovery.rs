//! Ensaio local de armazenamento. Nenhum processo produtor é lançado.
#![forbid(unsafe_code)]
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
#[path = "support/scratch_quota.rs"]
mod quota;
use biolab_core::{
    queue::{
        scratch::{review_reopening, Finish, Publication, ScratchQueue, SLOT_BYTES},
        ProcessCleanup, State,
    },
    workspace::TaskWorkspace,
};
use std::error::Error;
use std::fs;
use std::io::{self, Write};
use std::process::ExitCode;

type Result<T> = std::result::Result<T, Box<dyn Error>>;
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

fn exercise() -> Result<()> {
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
        (None, None) => exercise(),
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
