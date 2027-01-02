//! Conferir a fotografia final sem pressupor uma operação conhecida.
use super::{diagnostic, invalid, location, parse_offset, CliError, RecoveryHistory, Source};
use crate::recovery_cli::{append_fields, bounded_report, page_with_limit};
use biolab_core::queue::history::{
    HistoryComparison, InspectedJob, JobPosition, PreviousName, RecoveryInspection,
};
use biolab_core::recovery_view;
use std::ffi::OsString;
use std::fmt::Write as _;
use std::path::PathBuf;

// Cada linha inclui as duas posições e até nove categorias, sob o mesmo teto de 64 KiB.
const CHANGES_PER_PAGE: usize = 128;

enum Target {
    Current(PathBuf, PathBuf),
    Archive(PathBuf),
    Inspect(PathBuf, PathBuf),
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
        } else if first == "--inspect" {
            Target::Inspect(location(args.next())?, location(args.next())?)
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

    pub(super) fn source(&self) -> &std::path::Path {
        match &self.target {
            Target::Archive(path) | Target::Current(path, _) | Target::Inspect(path, _) => path,
        }
    }

    pub(super) fn render(self, history: &RecoveryHistory) -> Result<String, CliError> {
        let comparison = match self.target {
            Target::Archive(path) => {
                let other = RecoveryHistory::from_file(&path).map_err(diagnostic)?;
                history.compare_last(&other)
            }
            Target::Current(path, root) => history.compare_current(&path, &root),
            Target::Inspect(path, root) => {
                let report = history
                    .inspect_comparison(&path, &root)
                    .map_err(diagnostic)?;
                return match self.output {
                    Output::Json(offset) => json(&report.comparison, Some(&report), offset),
                    Output::Html => recovery_view::inspection_html(&report, Source::Local)
                        .map_err(|_| invalid("relatório demasiado extenso")),
                };
            }
        }
        .map_err(diagnostic)?;
        match self.output {
            Output::Json(offset) => json(&comparison, None, offset),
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

fn append_summary(out: &mut String, report: &RecoveryInspection) {
    let local = report.local;
    write!(out, concat!(
        r#""queue_changes":{},"matching_metadata":{},"pending_attention":{},"#,
        r#""former_names_seen":{},"reassigned_names":{},"other_unassigned":{},"unclassified_entries":{},"#
    ), report.comparison.changes.len(), local.matching, local.attention,
       local.former_names_seen, report.reassigned_names, local.other_unassigned,
       local.unclassified_entries).expect("texto em memória");
}

fn append_inspection(out: &mut String, job: &InspectedJob) {
    out.push_str(r#","area":"#);
    if let Some(area) = job.area {
        write!(out, r#""{}""#, area.as_str()).expect("texto em memória");
    } else {
        out.push_str("null");
    }
    out.push_str(r#","previous_name":"#);
    match job.previous_name {
        None => out.push_str("null"),
        Some(PreviousName::Unassigned) => out.push_str(r#"{"status":"unassigned"}"#),
        Some(PreviousName::Reassigned(id)) => write!(
            out,
            r#"{{"status":"reassigned","job_id":{},"attempt":{}}}"#,
            id.job_id, id.attempt
        )
        .expect("texto em memória"),
    }
}

fn json(
    diff: &HistoryComparison,
    inspection: Option<&RecoveryInspection>,
    offset: usize,
) -> Result<String, CliError> {
    let (scope, key, count) = match inspection {
        Some(report) => ("tracked_recovery_inspection", "jobs", report.jobs.len()),
        None => ("tracked_history_comparison", "changes", diff.changes.len()),
    };
    let (end, next) = page_with_limit(count, offset, CHANGES_PER_PAGE)?;
    let mut out = format!(
        concat!(
            r#"{{"schema_version":1,"scope":"{}","outcome":"{}","#,
            r#""before_jobs":{},"after_jobs":{},"before_areas":{},"after_areas":{},"#,
            r#""compared_with_current":{},"document_identity_changed":{},"total":{},"offset":{},"next_offset":{},"#
        ),
        scope,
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
    if let Some(report) = inspection {
        append_summary(&mut out, report);
    }
    write!(out, r#""{key}":["#).expect("texto em memória");
    for i in offset..end {
        let inspected = inspection.map(|report| &report.jobs[i]);
        let row = inspected.map_or_else(|| &diff.changes[i], |job| &job.record);
        if i != offset {
            out.push(',');
        }
        write!(out, r#"{{"job_id":{},"before":"#, row.job_id).expect("texto em memória");
        append_position(&mut out, row.before);
        out.push_str(r#","after":"#);
        append_position(&mut out, row.after);
        out.push_str(r#","fields":["#);
        append_fields(&mut out, &row.fields);
        out.push(']');
        if let Some(job) = inspected {
            append_inspection(&mut out, job);
        }
        out.push('}');
    }
    out.push_str(concat!(
        r#"],"endpoints_only":true,"snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"#,
        r#""ownership_verified":false,"processes_confirmed_empty":false,"review_verified":false,"#,
        r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
    ));
    bounded_report(out)
}
