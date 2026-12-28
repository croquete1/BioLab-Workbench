//! Distingue a versão já visível, a interrupção automática da abertura
//! e a decisão seguinte. A confirmação nunca é lida de um relatório.
use super::{ask, next_page, state, BufRead, State, Write};
use crate::queue::scratch::{DecisionStep, Publication, PublicationChange, RecoveryPlan};
use std::io;

fn confirm_text(
    input: &mut impl BufRead,
    output: &mut impl Write,
    expected: &str,
) -> io::Result<bool> {
    ask(
        input,
        output,
        &format!("Para confirmar, escreva «{expected}»."),
        expected,
    )
}

fn publication(
    plan: &RecoveryPlan,
    input: &mut impl BufRead,
    output: &mut impl Write,
) -> io::Result<bool> {
    let choice = match plan.before().publication {
        Publication::Before => "CONSERVAR ANTERIOR",
        Publication::After => "CONSERVAR NOVA",
        Publication::Settled => return Ok(plan.publication().change.is_none()),
        Publication::Unchecked => return Ok(false),
    };
    writeln!(output, "Gravação por confirmar. A reabertura conserva a versão visível e retira a outra do registo.")?;
    match &plan.publication().change {
        Some(PublicationChange::Append {
            first_job_id,
            last_job_id,
        }) => {
            writeln!(
                output,
                "A versão nova acrescenta as tarefas {first_job_id} a {last_job_id}."
            )?;
        }
        Some(PublicationChange::Transition { from, to, jobs }) => {
            writeln!(output, "Diferenças entre as duas versões")?;
            for (index, item) in jobs.iter().enumerate() {
                if !next_page(index, input, output)? {
                    return Ok(false);
                }
                writeln!(
                    output,
                    "{}/{}  {} → {}/{}  {}",
                    item.job_id,
                    item.before,
                    state(*from),
                    item.job_id,
                    item.after,
                    state(*to)
                )?;
            }
        }
        None => return Ok(false),
    }
    confirm_text(input, output, choice)
}

fn batch(
    plan: &RecoveryPlan,
    input: &mut impl BufRead,
    output: &mut impl Write,
) -> io::Result<bool> {
    let counts = plan.planned();
    writeln!(output, "Confirme cada fase antes da primeira gravação. Uma falha posterior conserva as fases anteriores.")?;
    for (step, verb, count) in [
        (None, "INTERROMPER", plan.before().running),
        (Some(DecisionStep::Abandon), "DESISTIR", counts.abandoned),
        (
            Some(DecisionStep::CancelWaiting),
            "CANCELAR EM ESPERA",
            counts.cancelled_waiting,
        ),
    ] {
        if count == 0 {
            continue;
        }
        let changes = plan.changes().iter().filter(|change| match step {
            None => change.from == State::Running,
            Some(action) => change.step() == Some(action),
        });
        for (index, change) in changes.enumerate() {
            if !next_page(index, input, output)? {
                return Ok(false);
            }
            let (from, to) = match step {
                None => (State::Running, State::Interrupted),
                Some(DecisionStep::Abandon) => (State::Interrupted, State::Cancelled),
                Some(DecisionStep::CancelWaiting) => (State::Queued, State::Cancelled),
                Some(DecisionStep::RetryWatched) => return Ok(false),
            };
            writeln!(
                output,
                "{}/{}  {} → {}",
                change.id.job_id,
                change.id.attempt,
                state(from),
                state(to)
            )?;
        }
        if !confirm_text(input, output, &format!("{verb} {count}"))? {
            return Ok(false);
        }
    }
    Ok(true)
}

/// O chamador verifica o terminal, conserva o plano e só o consome depois
/// da confirmação de todas as páginas, ainda sem ter efetuado uma escrita.
pub fn confirm_scratch(
    plan: &RecoveryPlan,
    input: &mut impl BufRead,
    output: &mut impl Write,
) -> io::Result<bool> {
    let before = plan.before();
    let kind = if before.shared {
        "eco partilhado"
    } else if before.echo {
        "eco"
    } else {
        "escrita e releitura"
    };
    writeln!(output, "BioLab Workbench · Recuperação local · {kind}")?;
    writeln!(
        output,
        "Tarefas {} · Em espera {} · Em curso {} · Interrompidas {} · Tentativas {}",
        before.job_count, before.queued, before.running, before.interrupted, before.total_attempts
    )?;
    writeln!(output, "A decisão atualiza a fila e o registo. Não termina processos nem autoriza execução ou limpeza.")?;
    writeln!(
        output,
        "Confira todas as alterações. Escreva q para desistir sem gravar."
    )?;
    let first = plan.changes().first();
    if plan.retries().next().is_some() {
        return Ok(false);
    }
    if !publication(plan, input, output)? {
        return Ok(false);
    }
    if plan.is_batch() {
        return batch(plan, input, output);
    }
    let Some(first) = first else {
        return Ok(matches!(
            before.publication,
            Publication::Before | Publication::After
        ));
    };
    let cancel = first.to == State::Cancelled;
    if cancel && before.running > 0 {
        writeln!(output, "A primeira alteração da fila interrompe {} tarefa(s). Se o cancelamento falhar, reveja as interrupções antes de decidir.", before.running)?;
    }
    for (index, change) in plan.changes().iter().enumerate() {
        if !next_page(index, input, output)? {
            return Ok(false);
        }
        let via = if cancel && change.from == State::Running {
            " → Interrompida"
        } else {
            ""
        };
        writeln!(
            output,
            "{}/{}  {}{} → {}",
            change.id.job_id,
            change.id.attempt,
            state(change.from),
            via,
            state(change.to)
        )?;
    }
    let verb = if cancel { "CANCELAR" } else { "INTERROMPER" };
    confirm_text(input, output, &format!("{verb} {}", plan.changes().len()))
}
