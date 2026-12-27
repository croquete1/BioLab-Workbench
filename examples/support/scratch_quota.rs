//! Só para o volume de teste descartável, não para o diretório do utilizador.
use super::{fs, io, Finish, Result, ScratchQueue, State, TaskWorkspace, Write, EMPTY, SLOT_BYTES};
use biolab_core::queue::scratch::{ScratchError, MAX_RESERVED_BYTES, MAX_SLOTS};
use biolab_core::workspace::WorkspaceError;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

const VOLUME: &str = "/scratch";
const FIRST: &str = "/scratch/a";
const SECOND: &str = "/scratch/b";
const ENOSPC: i32 = 28;

fn validate_mount() -> Result<()> {
    if MAX_RESERVED_BYTES != 2 * 1024 * 1024 || MAX_SLOTS != 32 || SLOT_BYTES != 65_536 {
        return Err("tamanho inesperado".into());
    }
    let table = fs::read_to_string("/proc/self/mountinfo")?;
    let mut mounts = table.lines().filter(|line| {
        line.split_ascii_whitespace()
            .nth(4)
            .is_some_and(|p| p == VOLUME || p.starts_with("/scratch/"))
    });
    let entry = mounts.next().ok_or("volume ausente")?;
    let (front, tail) = entry.split_once(" - ").ok_or("montagem inválida")?;
    let mut head = front.split_ascii_whitespace().skip(3);
    if mounts.next().is_some()
        || head.next() != Some("/")
        || head.nth(1) != Some("rw,nosuid,nodev,noexec,relatime")
        || tail != "tmpfs tmpfs rw,size=2048k,mode=700,uid=65534,gid=65534"
    {
        return Err("não é o volume descartável limitado".into());
    }
    let status = fs::read_to_string("/proc/self/status")?;
    for required in [
        "Uid:\t65534\t65534\t65534\t65534",
        "CapEff:\t0000000000000000",
        "NoNewPrivs:\t1",
    ] {
        if !status.lines().any(|line| line == required) {
            return Err("ambiente inesperado".into());
        }
    }
    let volume = fs::symlink_metadata(VOLUME)?;
    for directory in [VOLUME, FIRST, SECOND] {
        let meta = fs::symlink_metadata(directory)?;
        if !meta.is_dir()
            || meta.dev() != volume.dev()
            || meta.uid() != 65534
            || meta.mode() & 0o7777 != 0o700
        {
            return Err("raiz inválida".into());
        }
    }
    if fs::read_dir(VOLUME)?.count() != 2 {
        return Err("entrada estranha".into());
    }
    Ok(())
}

fn expect_full(store: &mut ScratchQueue, batch: &[(u64, &[u8])]) -> Result<()> {
    match store.start(batch) {
        Err(ScratchError::Storage(WorkspaceError::Io(error)))
            if error.raw_os_error() == Some(ENOSPC) =>
        {
            Ok(())
        }
        _ => Err("não se observou ENOSPC".into()),
    }
}

pub(super) fn prove() -> Result<()> {
    validate_mount()?;
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "quota-proof")?;
    let path = owner.path().join("other-queue");
    let mut a = ScratchQueue::create(&owner.path().join("queue"), Path::new(FIRST))?;
    let mut b = ScratchQueue::create(&path, Path::new(SECOND))?;
    let data = vec![0x5d; SLOT_BYTES];
    a.submit(&["held"])?;
    let held = a.start(&[(1, &data)])?;
    let keys: Vec<_> = (0..MAX_SLOTS).map(|id| format!("k-{id}")).collect();
    let ids = b.submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())?;
    let wanted: Vec<_> = ids.iter().map(|&id| (id, b"quota".as_slice())).collect();
    let before = fs::read(&path)?;
    // A primeira fila ocupa uma fração. A segunda perde a última reserva.
    expect_full(&mut b, &wanted)?;
    if b.reserved_bytes() != 0 || fs::read(&path)? != before {
        return Err("publicação parcial".into());
    }
    let live = b.start(&wanted[..MAX_SLOTS - 1])?;
    let last = &wanted[MAX_SLOTS - 1..];
    let full = fs::read(&path)?;
    expect_full(&mut b, last)?;
    if a.reserved_bytes() + b.reserved_bytes() != MAX_RESERVED_BYTES || fs::read(&path)? != full {
        return Err("orçamento ou fila alterados".into());
    }
    // A capacidade reservada tem de ser utilizável mesmo sem páginas livres.
    a.append(&held[0], &data)?;
    if a.finish(&held[0], Finish::Verify, EMPTY)? != Some(SLOT_BYTES) {
        return Err("escrita não confirmada".into());
    }
    let last_ref = b.start(last)?;
    if b.reserved_bytes() != MAX_RESERVED_BYTES {
        return Err("libertação incompleta".into());
    }
    drop((a, b, live, last_ref));
    let mut b = ScratchQueue::open(&path, Path::new(SECOND))?;
    let reviews = b
        .jobs()
        .iter()
        .map(|job| biolab_core::recovery::AttemptId {
            job_id: job.id,
            attempt: job.attempts,
        })
        .collect::<Vec<_>>()
        .into_iter()
        .map(|id| b.review(id))
        .collect::<std::result::Result<Vec<_>, _>>()?;
    b.retry(&reviews.iter().map(|r| (r, EMPTY)).collect::<Vec<_>>())?;
    let again = b.start(&wanted)?;
    for item in &again {
        b.finish(item, Finish::Cancelled, EMPTY)?;
    }
    if b.reserved_bytes() != 0
        || b.jobs()
            .iter()
            .any(|j| j.attempts != 2 || j.state != State::Cancelled)
    {
        return Err("falha após reabertura".into());
    }
    drop(b);
    owner.finish()?;
    writeln!(io::stdout().lock(),"tmpfs de {MAX_RESERVED_BYTES} bytes. Duas recusas ENOSPC, fila preservada e {MAX_SLOTS} reservas reutilizadas.")?;
    Ok(())
}
