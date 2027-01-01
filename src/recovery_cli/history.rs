//! Capturas privadas e relatórios sem chaves, nomes de pastas ou caminhos.
mod chain;
mod comparison;
mod hold;
use super::optional_number as number;
use super::{
    bounded_report, invalid, page, parse_offset, read_bounded, CliError, CliReply, HistoryOptions,
    USAGE,
};
use biolab_core::queue::history::{
    read_history_file, save_capture_from, save_report_from, Capture, HistoryError, RecoveryHistory,
    MAX_HISTORY_BYTES,
};
use biolab_core::queue::{State, MAX_JOBS};
use biolab_core::recovery_view::{self, Source};
use std::ffi::OsString;
use std::fmt::Write as _;
use std::io::{IsTerminal, Read};
use std::path::PathBuf;

pub(super) enum Request {
    Chain(chain::Request),
    Hold(hold::Request),
    Capture(PathBuf, PathBuf, String),
    Read(Report, Option<(PathBuf, PathBuf)>),
}

pub(super) enum Report {
    Check,
    Compare(comparison::Request),
    Describe(usize),
    Review,
}

const MAX_FIELD_BYTES: usize = "finish/9007199254740991/1000".len();

fn location(raw: Option<OsString>) -> Result<PathBuf, CliError> {
    raw.and_then(HistoryOptions::path)
        .ok_or_else(|| invalid(USAGE))
}

fn selection(args: &mut impl Iterator<Item = OsString>) -> Result<String, CliError> {
    let kind = args.next().ok_or_else(|| invalid(USAGE))?;
    let mut line = match kind.to_str() {
        Some(word @ ("begin" | "interrupt")) => return Ok(word.to_owned()),
        Some(word @ ("cancel" | "reconcile")) => word.to_owned(),
        _ => return Err(invalid(USAGE)),
    };
    for (index, value) in args.enumerate() {
        let field = value.to_str().ok_or_else(|| invalid(USAGE))?;
        // Limitar antes de montar a linha. Um argumento nunca introduz
        // campos ou passos adicionais na captura.
        if index >= MAX_JOBS
            || field.is_empty()
            || field.len() > MAX_FIELD_BYTES
            || !field
                .bytes()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'/')
        {
            return Err(invalid(USAGE));
        }
        line.push('\t');
        line.push_str(field);
    }
    if !line.contains('\t') {
        return Err(invalid(USAGE));
    }
    Ok(line)
}

impl Request {
    pub(super) fn parse(
        command: &str,
        args: &mut impl Iterator<Item = OsString>,
    ) -> Result<Self, CliError> {
        match command {
            "capture-recovery-history" => Ok(Self::Capture(
                location(args.next())?,
                location(args.next())?,
                selection(args)?,
            )),
            "review-recovery-chain" => Ok(Self::Chain(chain::Request::parse(args)?)),
            "check-recovery-hold" => Ok(Self::Hold(hold::Request::parse(args)?)),
            "check-tracked-history" => Ok(Self::Read(Report::Check, None)),
            "compare-recovery-history" => Ok(Self::Read(
                Report::Compare(comparison::Request::parse(args)?),
                None,
            )),
            "describe-recovery-history" => {
                let first = args.next().ok_or_else(|| invalid(USAGE))?;
                let paths = if first == "--archive" {
                    None
                } else {
                    Some((location(Some(first))?, location(args.next())?))
                };
                let offset = args
                    .next()
                    .map(parse_offset)
                    .transpose()?
                    .unwrap_or_default();
                Ok(Self::Read(Report::Describe(offset), paths))
            }
            "review-recovery-history" => {
                let paths = match args.next() {
                    Some(path) => Some((location(Some(path))?, location(args.next())?)),
                    None => None,
                };
                Ok(Self::Read(Report::Review, paths))
            }
            _ => Err(invalid(USAGE)),
        }
    }

    pub(super) fn response(
        self,
        input: &mut impl Read,
        files: HistoryOptions,
    ) -> Result<CliReply, CliError> {
        let mut read = || match &files.input {
            Some(path) => read_history_file(path).map_err(diagnostic),
            None => read_bounded(input, MAX_HISTORY_BYTES),
        };
        let (report, paths) = match self {
            Self::Chain(request) => return request.response(files),
            Self::Hold(request) => return request.response(files),
            Self::Read(report, paths) => (report, paths),
            Self::Capture(path, root, line) => {
                if files.output.is_none() && std::io::stdout().is_terminal() {
                    return Err(invalid("a captura inclui dados locais. Indique --output para criar um ficheiro privado"));
                }
                let previous;
                let capture = if line == "begin" {
                    if files.input.is_some() {
                        return Err(invalid(USAGE));
                    }
                    Capture::Begin
                } else {
                    previous = read()?;
                    Capture::After {
                        previous: &previous,
                        decision: &line,
                    }
                };
                let mut raw = capture.from_path(&path, &root).map_err(diagnostic)?;
                if let Some(destination) = &files.output {
                    save_capture_from(
                        destination,
                        raw.as_bytes(),
                        [Some(&path), files.input.as_deref()],
                    )
                    .map_err(diagnostic)?;
                    return Ok(CliReply::Saved("Histórico guardado e conferido."));
                }
                // O transporte acrescenta exatamente um LF no fim da resposta.
                if raw.pop() != Some('\n') {
                    return Err(invalid("captura incompleta"));
                }
                return Ok(CliReply::Content(raw));
            }
        };
        let history = match &files.input {
            Some(path) => RecoveryHistory::from_file(path).map_err(diagnostic)?,
            None => RecoveryHistory::parse(&read()?).map_err(diagnostic)?,
        };
        let history = match &paths {
            Some((path, root)) => history.inspect_current(path, root).map_err(diagnostic)?,
            None => history,
        };
        let comparison = match &report {
            Report::Compare(request) => Some(request.source().to_owned()),
            _ => None,
        };
        let mut response = match report {
            Report::Check => json(&history, None),
            Report::Compare(request) => request.render(&history),
            Report::Describe(offset) => json(&history, Some(offset)),
            Report::Review => recovery_view::history_html(&history, Source::Local)
                .map_err(|_| invalid("relatório demasiado extenso")),
        }?;
        if let Some(destination) = &files.output {
            response.push('\n');
            save_report_from(
                &history,
                destination,
                &response,
                [
                    comparison
                        .as_deref()
                        .or_else(|| paths.as_ref().map(|(p, _)| p.as_path())),
                    files.input.as_deref(),
                ],
            )
            .map_err(diagnostic)?;
            return Ok(CliReply::Saved("Relatório guardado e conferido."));
        }
        Ok(CliReply::Content(response))
    }
}

fn diagnostic(error: HistoryError) -> CliError {
    if error == HistoryError::PublishedUnconfirmed {
        CliError::Published(error.to_string())
    } else if error.is_conflict() {
        CliError::Divergent(error.to_string())
    } else {
        invalid(error.to_string())
    }
}

fn json(history: &RecoveryHistory, offset: Option<usize>) -> Result<String, CliError> {
    let outcome = if history.steps().is_empty() {
        "baseline"
    } else {
        "consistent"
    };
    let rows = history.attempts();
    let interrupted = rows
        .iter()
        .filter(|row| row.current == State::Interrupted)
        .count();
    let terminal = rows
        .iter()
        .filter(|row| row.released_at.is_none() && row.current.is_terminal())
        .count();
    let mut out = format!(
        concat!(
            r#"{{"schema_version":1,"scope":"tracked_recovery_history","outcome":"{}","#,
            r#""job_count":{},"initial_areas":{},"remaining_areas":{},"running":{},"interrupted":{},"pending_terminal":{},"steps":["#,
        ),
        outcome,
        history.job_count(),
        rows.len(),
        history.pending(),
        history.pending() - interrupted - terminal,
        interrupted,
        terminal
    );
    for (i, step) in history.steps().iter().enumerate() {
        if i != 0 {
            out.push(',');
        }
        write!(out, concat!(
            r#"{{"step":{},"interrupted":{},"cancelled":{},"requeued":{},"terminal_released":{},"remaining_areas":{}}}"#,
        ), i + 1, step.interrupted, step.cancelled, step.requeued, step.terminal_released,
            step.remaining_areas).expect("texto em memória");
    }
    out.push_str("],");
    if let Some(local) = history.local() {
        write!(out,
            r#""local":{{"matching_metadata":{},"attention":{},"former_names_seen":{},"other_unassigned":{},"unclassified_entries":{}}},"#,
            local.matching, local.attention, local.former_names_seen, local.other_unassigned,
            local.unclassified_entries).expect("texto em memória");
    } else {
        out.push_str(r#""local":null,"#);
    }
    if let Some(offset) = offset {
        let (end, next) = page(rows.len(), offset)?;
        write!(
            out,
            r#""offset":{offset},"next_offset":{next},"attempts":["#
        )
        .expect("texto em memória");
        for (i, row) in rows[offset..end].iter().enumerate() {
            if i != 0 {
                out.push(',');
            }
            write!(out, concat!(
                r#"{{"job_id":{},"attempt":{},"initial":"{}","current":"{}","interrupted_at":{},"#,
                r#""cancelled_at":{},"released_at":{},"observation":{}}}"#,
            ), row.job_id, row.attempt, row.initial.as_str(), row.current.as_str(),
                number(row.interrupted_at), number(row.cancelled_at), number(row.released_at),
                row.observation.map_or_else(|| "null".to_owned(), |value| format!(r#""{}""#, value.as_str())))
                .expect("texto em memória");
        }
        out.push_str("],");
    }
    out.push_str(concat!(
        r#""snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"#,
        r#""ownership_verified":false,"processes_confirmed_empty":false,"review_verified":false,"#,
        r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
    ));
    bounded_report(out)
}
