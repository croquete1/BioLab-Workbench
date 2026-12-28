//! Decisão assistida pelo operador. A CLI nunca interpreta um relatório ou
//! dados da fila como instruções para alterar estados.
pub(super) mod scratch;
#[cfg(test)]
mod tests;

use super::{
    history_options::HistoryOptions, invalid, read_bounded, write_diagnostic, CliError,
    SCHEMA_VERSION, USAGE,
};
use biolab_core::queue::{
    check_tracked_cancellation, history::parse_attempt, ChangeError, ChangeReview, QueueChange,
    QueueError, MAX_JOBS, MAX_TRACKED_PAIR_BYTES,
};
use biolab_core::recovery_view::{self, terminal::confirm, Source};
use std::ffi::OsString;
use std::io::{BufRead, Read, Write};
use std::path::PathBuf;

const AFTER_WRITE: u8 = 5;

enum Selection {
    Interrupt,
    Cancel(Vec<(u64, u32)>),
}

struct Request {
    files: HistoryOptions,
    path: PathBuf,
    root: PathBuf,
    selection: Selection,
}

fn attempts(args: impl Iterator<Item = OsString>) -> Option<Vec<(u64, u32)>> {
    let mut ids = Vec::new();
    for arg in args {
        if ids.len() == MAX_JOBS {
            return None;
        }
        ids.push(parse_attempt(arg.to_str()?)?);
    }
    (!ids.is_empty()).then_some(ids)
}

impl Request {
    fn parse(mut args: impl Iterator<Item = OsString>) -> Option<Self> {
        if args.next()? != SCHEMA_VERSION {
            return None;
        }
        let mut args = args.peekable();
        let files = HistoryOptions::parse(&mut args)?;
        if files.input.is_some() && files.output.is_none() {
            return None;
        }
        let path = PathBuf::from(args.next().filter(|s| !s.is_empty())?);
        let root = PathBuf::from(args.next().filter(|s| !s.is_empty())?);
        let selection = match args.next()?.to_str()? {
            "interrupt" if args.next().is_none() => Selection::Interrupt,
            "cancel" => Selection::Cancel(attempts(args)?),
            _ => return None,
        };
        Some(Self {
            files,
            path,
            root,
            selection,
        })
    }

    fn prepare(&self) -> Result<ChangeReview, ChangeError> {
        let change = match &self.selection {
            Selection::Interrupt => QueueChange::InterruptRunning,
            Selection::Cancel(ids) => QueueChange::CancelInterrupted(ids),
        };
        let review = ChangeReview::prepare(&self.path, &self.root, change)?;
        match &self.files.output {
            Some(output) => review.with_history(self.files.input.as_deref(), output),
            None => Ok(review),
        }
    }
}

pub(super) fn check(
    mut args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
) -> Result<String, CliError> {
    if args.next().is_none_or(|value| value != SCHEMA_VERSION) {
        return Err(invalid(USAGE));
    }
    let selection = attempts(args).ok_or_else(|| invalid(USAGE))?;
    let pair = read_bounded(input, MAX_TRACKED_PAIR_BYTES)?;
    let summary = check_tracked_cancellation(&pair, &selection)
        .map_err(|_| invalid("par de filas ou seleção de tentativas inválidos"))?
        .ok_or_else(|| {
            CliError::Divergent("as filas divergem do cancelamento previsto".to_owned())
        })?;
    Ok(format!(
        concat!(
            r#"{{"schema_version":1,"scope":"tracked_cancellation_check","outcome":"consistent","#,
            r#""job_count":{},"interrupted_to_cancelled":{},"remaining_interrupted":{},"registered_areas":{},"#,
            r#""snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"#,
            r#""review_verified":false,"processes_confirmed_empty":false,"#,
            r#""cleanup_authorized":false,"execution_authorized":false}}"#,
        ),
        summary.job_count,
        summary.interrupted_to_cancelled,
        summary.remaining_interrupted,
        summary.registered_areas
    ))
}

pub(super) fn preview(args: impl Iterator<Item = OsString>) -> Result<String, CliError> {
    let review = Request::parse(args)
        .filter(|request| request.files.output.is_none())
        .ok_or_else(|| invalid(USAGE))?
        .prepare()
        .map_err(|error| invalid(error.to_string()))?;
    recovery_view::change_html(&review, Source::Local)
        .map_err(|_| invalid("não foi possível produzir a pré-visualização"))
}

fn failure(errors: &mut impl Write, code: u8, message: &str) -> u8 {
    if write_diagnostic(errors, message).is_err() && code != AFTER_WRITE {
        return 1;
    }
    code
}

fn report_change_error(errors: &mut impl Write, error: ChangeError) -> u8 {
    let code = match error {
        ChangeError::PublishedUnconfirmed(_) | ChangeError::PublishedWithoutHistory(_) => {
            AFTER_WRITE
        }
        ChangeError::History(error) if error.is_conflict() => 3,
        ChangeError::Changed
        | ChangeError::Queue(QueueError::Locked | QueueError::DocumentChanged) => 3,
        ChangeError::Queue(QueueError::Io(_)) => 1,
        _ => 2,
    };
    failure(errors, code, &error.to_string())
}

pub(super) fn record(
    args: impl Iterator<Item = OsString>,
    terminal: bool,
    input: &mut impl BufRead,
    output: &mut impl Write,
    errors: &mut impl Write,
) -> u8 {
    let Some(request) = Request::parse(args) else {
        return failure(errors, 2, USAGE);
    };
    if !terminal {
        return failure(
            errors,
            2,
            "a decisão exige entrada e saída num terminal interativo",
        );
    }
    let review = match request.prepare() {
        Ok(review) => review,
        Err(error) => return report_change_error(errors, error),
    };
    if request.files.output.is_some() {
        let detail = if request.files.input.is_none() {
            "Sem --input, a fotografia inicial só ficará guardada se a captura for publicada."
        } else {
            "O ficheiro anterior será conservado."
        };
        if writeln!(output, "A confirmação também guarda uma captura privada com chaves e identidades locais. {detail}").is_err() {
            return failure(errors, 1, "falha no terminal antes de gravar");
        }
    }
    match confirm(&review, input, output) {
        Ok(true) => {}
        Ok(false) => return failure(errors, 4, "decisão abandonada sem gravar"),
        Err(_) => return failure(errors, 1, "falha no terminal antes de gravar"),
    }
    let count = review.count();
    if let Err(error) = review.record() {
        return report_change_error(errors, error);
    }
    let receipt = if request.files.output.is_some() {
        " Histórico guardado e conferido."
    } else {
        ""
    };
    if writeln!(
        output,
        "Alterações gravadas e conferidas na fila · {count}. Áreas preservadas.{receipt}"
    )
    .and_then(|_| output.flush())
    .is_err()
    {
        return failure(
            errors,
            AFTER_WRITE,
            "alterações já gravadas. Confira a fila antes de repetir",
        );
    }
    0
}
