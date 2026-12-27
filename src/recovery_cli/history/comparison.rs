//! Conferir a fotografia final sem pressupor uma operação conhecida.
use super::{diagnostic, invalid, location, parse_offset, CliError, RecoveryHistory, Source};
use crate::recovery_cli::{append_fields, bounded_report, page_with_limit};
use biolab_core::queue::history::{HistoryComparison, JobPosition};
use biolab_core::recovery_view;
use std::ffi::OsString;
use std::fmt::Write as _;
use std::path::PathBuf;

// Cada linha inclui as duas posições e até nove categorias, sob o mesmo teto de 64 KiB.
const CHANGES_PER_PAGE: usize = 128;

enum Target {
    Current(PathBuf, PathBuf),
    Archive(PathBuf),
}

enum Output {
    Json(usize),
    Html,
}

pub(in crate::recovery_cli) struct Request {
    target: Target,
    output: Output,
}

impl Request {
    pub(super) fn parse(args: &mut impl Iterator<Item = OsString>) -> Result<Self, CliError> {
        let first = args.next().ok_or_else(|| invalid(super::USAGE))?;
        let target = if first == "--against" {
            Target::Archive(location(args.next())?)
        } else {
            Target::Current(location(Some(first))?, location(args.next())?)
        };
        let output = match args.next() {
            None => Output::Json(0),
            Some(flag) if flag == "--html" => Output::Html,
            Some(offset) => Output::Json(parse_offset(offset)?),
        };
        Ok(Self { target, output })
    }

    pub(super) fn render(self, history: &RecoveryHistory) -> Result<String, CliError> {
        let comparison = match self.target {
            Target::Archive(path) => {
                let other = RecoveryHistory::from_file(&path).map_err(diagnostic)?;
                history.compare_last(&other)
            }
            Target::Current(path, root) => history.compare_current(&path, &root),
        }
        .map_err(diagnostic)?;
        match self.output {
            Output::Json(offset) => json(comparison, offset),
            Output::Html => recovery_view::comparison_html(&comparison, Source::Local)
                .map_err(|_| invalid("relatório demasiado extenso")),
        }
    }
}

fn append_position(out: &mut String, position: Option<JobPosition>) {
    if let Some(position) = position {
        write!(
            out,
            r#"{{"state":"{}","attempt":{}}}"#,
            position.state.as_str(),
            position.attempt
        )
        .expect("texto em memória");
    } else {
        out.push_str("null");
    }
}

fn json(diff: HistoryComparison, offset: usize) -> Result<String, CliError> {
    let count = diff.changes.len();
    let (end, next) = page_with_limit(count, offset, CHANGES_PER_PAGE)?;
    let mut out = format!(
        concat!(
            r#"{{"schema_version":1,"scope":"tracked_history_comparison","outcome":"{}","#,
            r#""before_jobs":{},"after_jobs":{},"before_areas":{},"after_areas":{},"#,
            r#""compared_with_current":{},"document_identity_changed":{},"total":{},"offset":{},"next_offset":{},"changes":["#
        ),
        diff.kind.as_str(),
        diff.before_jobs,
        diff.after_jobs,
        diff.before_areas,
        diff.after_areas,
        diff.compared_with_current,
        diff.document_identity_changed,
        count,
        offset,
        next
    );
    for (i, row) in diff.changes[offset..end].iter().enumerate() {
        if i != 0 {
            out.push(',');
        }
        write!(out, r#"{{"job_id":{},"before":"#, row.job_id).expect("texto em memória");
        append_position(&mut out, row.before);
        out.push_str(r#","after":"#);
        append_position(&mut out, row.after);
        out.push_str(r#","fields":["#);
        append_fields(&mut out, &row.fields);
        out.push_str("]}");
    }
    out.push_str(concat!(
        r#"],"endpoints_only":true,"snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"#,
        r#""ownership_verified":false,"processes_confirmed_empty":false,"review_verified":false,"#,
        r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
    ));
    bounded_report(out)
}
