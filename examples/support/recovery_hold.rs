//! Ensaio numa árvore nova da própria demonstração. Nenhum nome vem
//! do terminal. As duas saídas podem ser conferidas aqui porque a árvore
//! pertence ao exercício, não faz parte da verificação administrativa.
use super::{decide, ChangeReview, Error, Path, Queue, QueueChange};
use biolab_core::{
    queue::{
        check_tracked_cancellation, check_tracked_reopening,
        history::{check_recovery_hold, save_capture, Capture},
    },
    recovery::CustodiedAttempt,
};
use std::fs;

fn record(
    review: ChangeReview,
    path: &Path,
    prior: &Path,
    next: &Path,
) -> Result<bool, Box<dyn Error>> {
    let before = fs::read(path)?;
    let reviewed = review.with_history(Some(prior), next)?;
    if decide(&reviewed)? {
        reviewed.record()?;
        return Ok(true);
    }
    if next.try_exists()? || fs::read(path)? != before {
        return Err("a desistência alterou a fila ou a captura".into());
    }
    Ok(false)
}

pub(super) fn practice(
    path: &Path,
    areas: &Path,
    queue: Queue,
    mut owners: Vec<CustodiedAttempt>,
) -> Result<String, Box<dyn Error>> {
    const CANCEL: &[(u64, u32)] = &[(2, 1)];
    owners[1]
        .begin_output(&queue, "item", 8)?
        .append(&queue, b"par")?;
    let initial = path.with_extension("before.tsv");
    let middle = path.with_extension("interrupt.tsv");
    let last = path.with_extension("cancel.tsv");
    let observed = queue.inspect_areas(areas)?;
    let [a, b] = observed.areas.as_slice() else {
        return Err("faltam as áreas da demonstração".into());
    };
    let outputs = || -> Result<(), Box<dyn Error>> {
        if fs::read(areas.join(&a.name).join("item"))? != b"fixture"
            || fs::read(areas.join(&b.name).join("item"))? != b"par"
        {
            return Err("saída inesperada".into());
        }
        Ok(())
    };
    let before = fs::read(path)?;
    save_capture(
        &initial,
        Capture::Begin.from_queue(&queue, areas)?.as_bytes(),
    )?;
    drop(owners);
    drop(queue);
    outputs()?;

    let interrupt = ChangeReview::prepare(path, areas, QueueChange::InterruptRunning)?;
    if !record(interrupt, path, &initial, &middle)? {
        outputs()?;
        return Ok("Sem gravação. Fila e ambas as saídas conferidas.".into());
    }
    let interrupted = fs::read(path)?;
    let pair = [before.as_slice(), b"===\n", &interrupted].concat();
    check_tracked_reopening(&pair)?.ok_or("interrupções divergentes")?;
    check_recovery_hold(&initial, &middle, path, areas, &[])?;
    outputs()?;

    let cancel = ChangeReview::prepare(path, areas, QueueChange::CancelInterrupted(CANCEL))?;
    if !record(cancel, path, &middle, &last)? {
        outputs()?;
        return Ok("Duas interrupções registadas. Nenhum cancelamento.".into());
    }
    let pair = [interrupted.as_slice(), b"===\n", &fs::read(path)?].concat();
    check_tracked_cancellation(&pair, CANCEL)?.ok_or("cancelamento divergente")?;
    let hold = check_recovery_hold(&initial, &last, path, areas, CANCEL)?;
    outputs()?;
    if (
        hold.newly_interrupted,
        hold.newly_cancelled,
        hold.retained_bindings,
    ) != (2, 1, 2)
    {
        return Err("associações divergentes".into());
    }
    Ok("1/1 interrompida. Só 2/1 cancelada. Mantidas as duas associações, a saída completa e o prefixo até à limpeza da demonstração.".into())
}
