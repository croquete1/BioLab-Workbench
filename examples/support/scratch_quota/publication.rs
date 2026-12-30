//! Exercitar as publicações no mesmo tmpfs das reservas. Este ensaio
//! só é chamado depois de validar a montagem privada e o utilizador.
use super::{
    check_recovery_decision_from_file, fs, io, large_source, Finish, MetadataExt, Path,
    RecoveryAction, RecoveryMatch, RecoveryPlan, Result, ScratchError, ScratchQueue, State,
    TaskWorkspace, Write, EMPTY, ENOSPC, FIRST, LARGE_BATCH, MAX_RESERVED_BYTES, SLOT_BYTES,
};
use biolab_core::queue::{
    scratch::{Publication, RecoveryStage},
    Queue, QueueError,
};
use std::os::unix::fs::OpenOptionsExt;

const PAGE: usize = 4096;

// O objeto deixa de ter nome antes da primeira escrita. A única operação
// que reduz a pressão é truncar o próprio descritor ou fechá-lo.
fn leave_free(directory: &Path, free: usize) -> Result<fs::File> {
    let path = directory.join("fill");
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&path)?;
    let own = file.metadata()?;
    let named = fs::symlink_metadata(&path)?;
    if !named.is_file()
        || named.nlink() != 1
        || (own.dev(), own.ino()) != (named.dev(), named.ino())
        || own.dev() != fs::metadata(FIRST)?.dev()
        || own.blksize() != PAGE as u64
        || !free.is_multiple_of(PAGE)
    {
        return Err("ficheiro de teste não confirmado".into());
    }
    fs::remove_file(&path)?;
    for used in (0..=MAX_RESERVED_BYTES).step_by(PAGE) {
        match file.write_all(&[0x5d; PAGE]) {
            Ok(()) => {}
            Err(error) if error.raw_os_error() == Some(ENOSPC) && used >= free => {
                if file.metadata()?.len() != used as u64 {
                    return Err("escrita parcial de teste".into());
                }
                file.set_len((used - free) as u64)?;
                return Ok(file);
            }
            Err(error) => return Err(error.into()),
        }
    }
    Err("o volume excedeu a quota".into())
}

fn refused<T>(result: std::result::Result<T, ScratchError>) -> Result<()> {
    match result {
        Err(ScratchError::Queue(QueueError::Io(error))) if error.raw_os_error() == Some(ENOSPC) => {
            Ok(())
        }
        _ => Err("a publicação não comunicou ENOSPC".into()),
    }
}

fn initial_pair() -> Result<()> {
    let owner = TaskWorkspace::create(Path::new(FIRST), "initial")?;
    let home = owner.path();
    let slots = home.join("slots");
    fs::create_dir(&slots)?;
    let path = home.join("state");
    let entries = fs::read_dir(home)?.count();
    // Cabem o marcador e a primeira imagem. Falta a página do registo.
    let pressure = leave_free(home, 2 * PAGE)?;
    refused(ScratchQueue::create(&path, &slots))?;
    drop(pressure);
    writeln!(
        io::stdout().lock(),
        "ENOSPC com duas páginas livres. Fila visível = {}. Registo visível = {}.",
        path.try_exists()?,
        home.join("state.checkpoint.lock").try_exists()?
    )?;
    if fs::read(home.join("state.lock"))? != b"biolab-queue-lock\t?\n"
        || Queue::open(&path).is_ok()
        || fs::read_dir(home)?.count() != entries + 1
        || path.try_exists()?
        || home.join("state.checkpoint.lock").try_exists()?
        || ScratchQueue::create(&path, &slots).is_ok()
        || ScratchQueue::open(&path, &slots).is_ok()
    {
        return Err("foi publicado um prefixo ou adotado um marcador isolado".into());
    }
    owner.finish()?;
    Ok(())
}

fn before_rename(home: &Path, path: &Path, slots: &Path) -> Result<()> {
    let record = path.with_extension("checkpoint.lock");
    let before = (fs::read(path)?, fs::read(&record)?);
    let entries = fs::read_dir(home)?.count();
    // Uma página para a fila e outra para o registo com as duas imagens.
    if 2 * before.0.len() + 256 > PAGE {
        return Err("a prova não cabe nas páginas previstas".into());
    }
    for available in [SLOT_BYTES, SLOT_BYTES + PAGE] {
        let mut store = ScratchQueue::open(path, slots)?;
        let pressure = leave_free(home, available)?;
        refused(store.start(&[(1, b"reserved")]))?;
        drop(pressure);
        if store.reserved_bytes() != 0
            || store
                .jobs()
                .iter()
                .any(|job| job.attempts != 0 || job.state != State::Queued)
            || before != (fs::read(path)?, fs::read(&record)?)
            || fs::read_dir(home)?.count() != entries
        {
            return Err("recusa anterior à substituição consumiu a tentativa".into());
        }
    }
    Ok(())
}

fn after_rename(home: &Path, path: &Path, slots: &Path) -> Result<()> {
    let record = path.with_extension("checkpoint.lock");
    let mut store = ScratchQueue::open(path, slots)?;
    // Um leitor pode conservar os ficheiros substituídos. Não contar com
    // a devolução das páginas antes de confirmar a terceira publicação.
    let readers = (fs::File::open(path)?, fs::File::open(&record)?);
    let pressure = leave_free(home, SLOT_BYTES + 2 * PAGE)?;
    let result = store.start(&[(1, b"reserved")]);
    let Err(ScratchError::Queue(QueueError::DurabilityUncertain(cause))) = result else {
        return Err("faltou a falha após substituição".into());
    };
    if !matches!(
        cause.get_ref().and_then(|e| e.downcast_ref::<QueueError>()),
        Some(QueueError::Io(e)) if e.raw_os_error() == Some(ENOSPC)
    ) {
        return Err("a falha após substituição não foi ENOSPC".into());
    }
    drop((readers, pressure));
    if store.reserved_bytes() != 0
        || store.jobs()[0].state != State::Running
        || store.submit(&["first"]).is_ok()
    {
        return Err("a abertura incerta ainda permite alterações".into());
    }
    drop(store);
    let review = || RecoveryPlan::prepare(path, slots, RecoveryAction::Interrupt);
    let plan = review()?;
    if plan.before().publication != Publication::After || plan.before().running != 1 {
        return Err("a imagem visível não foi reconhecida".into());
    }
    let before = (fs::read(path)?, fs::read(&record)?);
    let pressure = leave_free(home, 0)?;
    let failure = plan
        .record()
        .err()
        .ok_or("faltou a recusa na estabilização do registo")?;
    if failure.stage != RecoveryStage::Reopening
        || failure.newly_interrupted != 0
        || before != (fs::read(path)?, fs::read(&record)?)
    {
        return Err("a estabilização sem espaço alterou a publicação".into());
    }
    refused::<()>(Err(failure.cause))?;
    drop(pressure);
    let copy = home.join("before.tsv");
    let receipt = review()?.preserve_before(&copy)?.save()?.record()?;
    if receipt.newly_interrupted != 1
        || receipt.after.interrupted != 1
        || receipt.after.total_attempts != 1
        || receipt.after.queued != 1
        || receipt.after.publication != Publication::Settled
        || fs::read(&copy)? != [before.0.as_slice(), b"===\n", before.1.as_slice()].concat()
        || check_recovery_decision_from_file(path, slots, &copy, RecoveryAction::Interrupt)?
            .map(|report| report.outcome)
            != Some(RecoveryMatch::Applied)
    {
        return Err("não se confirmou a imagem observada".into());
    }
    Ok(())
}

fn transitions() -> Result<()> {
    let owner = TaskWorkspace::create(Path::new(FIRST), "transitions")?;
    let home = owner.path();
    let slots = home.join("slots");
    fs::create_dir(&slots)?;
    let path = home.join("state");
    let mut store = ScratchQueue::create(&path, &slots)?;
    store.submit(&["first", "second"])?;
    drop(store);
    before_rename(home, &path, &slots)?;
    writeln!(
        io::stdout().lock(),
        "ENOSPC na fila e no registo. Zero tentativas consumidas."
    )?;
    after_rename(home, &path, &slots)?;
    writeln!(
        io::stdout().lock(),
        "ENOSPC no fecho e na reabertura. Uma interrupção, uma espera, zero reenvios."
    )?;
    owner.finish()?;
    Ok(())
}

fn completion() -> Result<()> {
    let owner = TaskWorkspace::create(Path::new(FIRST), "completion")?;
    let home = owner.path();
    let data = vec![0x5d; SLOT_BYTES];
    let (mut store, attempt) = large_source(home, &data)?;
    let path = home.join("pending");
    let checkpoint = path.with_extension("checkpoint.lock");
    let before = (fs::read(&path)?, fs::read(&checkpoint)?);
    let entries = fs::read_dir(home)?.count();

    // A resposta cabe mesmo sem espaço. Após a libertação do objeto,
    // a nova fila ainda é maior do que o único intervalo devolvido.
    let pressure = leave_free(home, 0)?;
    store.append(&attempt, &data)?;
    refused(store.finish(&attempt, Finish::Verify, EMPTY))?;
    drop(pressure);
    if store.reserved_bytes() != 0
        || store.jobs()[0].state != State::Running
        || !matches!(
            store.finish(&attempt, Finish::Verify, EMPTY),
            Err(ScratchError::Queue(QueueError::ReopenRequired))
        )
        || before != (fs::read(&path)?, fs::read(&checkpoint)?)
        || fs::read_dir(home)?.count() != entries
    {
        return Err("a falha no fecho alterou a fila ou permitiu outra entrega".into());
    }
    drop(store);
    let slots = home.join("private");
    let receipt = RecoveryPlan::prepare(&path, &slots, RecoveryAction::Interrupt)?.record()?;
    if receipt.newly_interrupted != 1
        || receipt.after.interrupted != 1
        || receipt.after.total_attempts != 1
        || receipt.after.queued != LARGE_BATCH - 1
        || receipt.after.publication != Publication::Settled
    {
        return Err("a recuperação perdeu pedidos ou confirmou uma resposta sem registo".into());
    }
    owner.finish()?;
    Ok(())
}

pub(super) fn prove() -> Result<()> {
    initial_pair()?;
    writeln!(
        io::stdout().lock(),
        "Criação sem espaço para o registo. Só permanece o marcador provisório."
    )?;
    transitions()?;
    completion()?;
    writeln!(
        io::stdout().lock(),
        "Resposta completa com ENOSPC na publicação. Uma interrupção e {} pedidos preservados.",
        LARGE_BATCH - 1
    )?;
    Ok(())
}
