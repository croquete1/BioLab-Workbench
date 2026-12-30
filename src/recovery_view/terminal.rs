//! Diálogo para rever uma alteração. O chamador verifica se a entrada e
//! a saída são terminais e decide se deve gravar a alteração.
mod scratch;
use super::{observation, state, ChangeReview, State};
pub use scratch::confirm_scratch;
use std::io::{self, BufRead, Read, Write};

pub const PAGE_SIZE: usize = 20;
const MAX_REPLY: u64 = 64;

fn ask(
    input: &mut impl BufRead,
    output: &mut impl Write,
    prompt: &str,
    expected: &str,
) -> io::Result<bool> {
    write!(output, "{prompt} ")?;
    output.flush()?;
    let mut line = Vec::new();
    input.take(MAX_REPLY).read_until(b'\n', &mut line)?;
    // EOF sem terminador, dados a mais e linhas parciais nunca confirmam.
    let actual = line
        .strip_suffix(b"\r\n")
        .or_else(|| line.strip_suffix(b"\n"));
    Ok(actual == Some(expected.as_bytes()))
}

fn next_page(shown: usize, input: &mut impl BufRead, output: &mut impl Write) -> io::Result<bool> {
    if shown == 0 || !shown.is_multiple_of(PAGE_SIZE) {
        return Ok(true);
    }
    ask(
        input,
        output,
        "Prima Enter para ver as próximas tentativas.",
        "",
    )
}

/// Mostra as tentativas e exige a frase completa no fim da última página.
/// A resposta não autentica o operador nem observa processos.
pub fn confirm(
    review: &ChangeReview,
    input: &mut impl BufRead,
    output: &mut impl Write,
) -> io::Result<bool> {
    let report = review.report();
    writeln!(output, "BioLab Workbench · Revisão local da fila")?;
    writeln!(
        output,
        "Tarefas {} · Em curso {} · Interrompidas {} · Seleção {}",
        report.job_count,
        report.running,
        report.interrupted,
        review.count()
    )?;
    writeln!(
        output,
        "Só o estado será alterado. Os processos e os ficheiros das áreas ficam intactos."
    )?;
    writeln!(
        output,
        "Confira a tarefa, a tentativa e o estado proposto. Escreva q para desistir."
    )?;
    let mut shown = 0;
    for (job, area) in review.selected() {
        if !next_page(shown, input, output)? {
            return Ok(false);
        }
        writeln!(
            output,
            "{}/{}  {} → {}  ·  {}",
            job.job_id,
            job.attempt,
            state(job.state),
            state(review.destination()),
            observation(area.status)
        )?;
        shown += 1;
    }
    if shown == 0 || shown != review.count() {
        return Ok(false);
    }
    let verb = if review.destination() == State::Interrupted {
        "INTERROMPER"
    } else {
        "CANCELAR"
    };
    let expected = format!("{verb} {shown}");
    ask(
        input,
        output,
        &format!("Para gravar os estados na fila, escreva «{expected}»."),
        &expected,
    )
}
