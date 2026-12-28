//! Diagnóstico sem alteração da fila. A entrada é local e a raiz é
//! sempre indicada localmente pelo operador, nunca pelo documento.
mod bindings;
mod history;
pub(super) mod scratch;

use super::{
    append_queue_json, append_workspace_inventory_json, history_options::HistoryOptions, invalid,
    read_bounded, CliError, CliReply, USAGE,
};
use biolab_core::{queue, recovery_view, workspace, SCHEMA_VERSION};
use std::ffi::OsString;
use std::fmt::Write as _;
use std::io::Read;
use std::path::PathBuf;

const MAX_REPORT_BYTES: usize = 65_536;
fn reopening_mismatch() -> CliError {
    CliError::Divergent("as filas divergem da reabertura prevista".to_owned())
}

#[derive(Clone, Copy)]
enum Format {
    Legacy,
    Tracked,
}

enum Request {
    History(history::Request, HistoryOptions),
    Jobs(Format),
    InspectQueue(PathBuf, usize),
    CheckLocalQueue(PathBuf),
    ReviewBindings(usize),
    InspectBindings(PathBuf, PathBuf, usize),
    ScratchDocument,
    ScratchPublication,
    ReviewScratchPublication,
    InspectScratchPublication(PathBuf, PathBuf),
    InspectScratch(PathBuf, PathBuf, usize),
    InspectWaiting(PathBuf, PathBuf, usize),
    CheckScratchRecovery(PathBuf, PathBuf),
    Check(Format),
    Diff(usize),
    Inventory(PathBuf),
    Areas(PathBuf, usize),
    Html { root: PathBuf, pair: bool },
}

fn parse(command: &str, mut args: impl Iterator<Item = OsString>) -> Result<Request, CliError> {
    let version = args.next().ok_or_else(|| invalid(USAGE))?;
    let mut args = args.peekable();
    let root = |value: Option<OsString>| {
        value
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .ok_or_else(|| invalid(USAGE))
    };
    let offset = |value: Option<OsString>| {
        value
            .map(parse_offset)
            .transpose()
            .map(Option::unwrap_or_default)
    };
    let request = match command {
        "capture-recovery-history"
        | "compare-recovery-history"
        | "review-recovery-chain"
        | "check-recovery-hold"
        | "check-tracked-history"
        | "describe-recovery-history"
        | "review-recovery-history" => {
            let files = HistoryOptions::parse(&mut args).ok_or_else(|| invalid(USAGE))?;
            Request::History(history::Request::parse(command, &mut args)?, files)
        }
        "describe-queue" => Request::Jobs(Format::Legacy),
        "inspect-queue" => Request::InspectQueue(root(args.next())?, offset(args.next())?),
        "check-local-queue-recovery" => Request::CheckLocalQueue(root(args.next())?),
        "describe-scratch-queue" => Request::ScratchDocument,
        "check-scratch-publication" => Request::ScratchPublication,
        "review-scratch-publication" => Request::ReviewScratchPublication,
        "inspect-scratch-publication" => {
            Request::InspectScratchPublication(root(args.next())?, root(args.next())?)
        }
        "inspect-scratch" => {
            let path = root(args.next())?;
            let directory = root(args.next())?;
            if args.next_if(|flag| flag == "--waiting").is_some() {
                Request::InspectWaiting(path, directory, offset(args.next())?)
            } else {
                Request::InspectScratch(path, directory, offset(args.next())?)
            }
        }
        "check-scratch-recovery" => {
            Request::CheckScratchRecovery(root(args.next())?, root(args.next())?)
        }
        "describe-tracked-queue" => Request::Jobs(Format::Tracked),
        "review-tracked-bindings" => Request::ReviewBindings(offset(args.next())?),
        "inspect-tracked-bindings" => {
            Request::InspectBindings(root(args.next())?, root(args.next())?, offset(args.next())?)
        }
        "check-queue-recovery" => Request::Check(Format::Legacy),
        "check-tracked-recovery" => Request::Check(Format::Tracked),
        "describe-workspaces" => Request::Inventory(root(args.next())?),
        "describe-recovery" => Request::Areas(root(args.next())?, offset(args.next())?),
        "describe-recovery-diff" => Request::Diff(offset(args.next())?),
        "review-recovery" => {
            let root = root(args.next())?;
            let pair = match args.next() {
                Some(flag) if flag == "--pair" => true,
                None => false,
                _ => return Err(invalid(USAGE)),
            };
            Request::Html { root, pair }
        }
        _ => return Err(invalid(USAGE)),
    };
    if args.next().is_some() {
        return Err(invalid(USAGE));
    }
    let version = version
        .to_str()
        .ok_or_else(|| invalid("argumentos com codificação inválida"))?;
    if version != SCHEMA_VERSION {
        return Err(invalid("versão de contrato não suportada"));
    }
    Ok(request)
}

pub(super) fn response(
    command: &str,
    args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
) -> Result<CliReply, CliError> {
    let mut output = String::new();
    let unavailable = |_| invalid("raiz de áreas inválida ou inventário inconclusivo");
    let inconclusive = |_| invalid("fila transitória indisponível ou verificação inconclusiva");
    let simple_error = |_| invalid("fila simples indisponível ou verificação inconclusiva");
    match parse(command, args)? {
        Request::History(request, files) => return request.response(input, files),
        Request::ReviewBindings(offset) => {
            let bytes = read_bounded(input, queue::MAX_TRACKED_BYTES)?;
            let review = queue::review_tracked_bindings(&bytes)
                .map_err(|_| invalid("fila com áreas inválida ou demasiado extensa"))?;
            bindings::report(review, offset)
        }
        Request::InspectBindings(path, root, offset) => {
            let review = queue::inspect_tracked_bindings(&path, &root)
                .map_err(|_| invalid("fila com áreas indisponível ou observação inconclusiva"))?;
            bindings::report(review, offset)
        }
        Request::InspectQueue(path, offset) => {
            let review = queue::Queue::review_reopening(&path).map_err(simple_error)?;
            simple_preview(&review, offset)
        }
        Request::CheckLocalQueue(path) => {
            let before = read_bounded(input, queue::MAX_FILE_BYTES as usize)?;
            let summary = queue::Queue::check_local_reopening(&path, &before)
                .map_err(simple_error)?
                .ok_or_else(reopening_mismatch)?;
            Ok(reopening_report("local_queue_reopening_check", summary))
        }
        Request::ScratchDocument => {
            let bytes = read_bounded(input, queue::scratch::MAX_DOCUMENT_BYTES)?;
            let report = queue::scratch::describe_document(&bytes)
                .map_err(|_| invalid("fila transitória inválida ou demasiado extensa"))?;
            scratch::report(report, "")
        }
        request @ (Request::ScratchPublication | Request::ReviewScratchPublication) => {
            let bytes = read_bounded(input, queue::scratch::MAX_PUBLICATION_BYTES)?;
            let report = queue::scratch::review_publication(&bytes)
                .map_err(|_| invalid("registo ou fila transitória inválidos"))?
                .ok_or_else(|| {
                    CliError::Divergent("a fila diverge do registo de publicação".to_owned())
                })?;
            if matches!(request, Request::ReviewScratchPublication) {
                scratch::review(report)
            } else {
                scratch::report(report.summary, "")
            }
        }
        Request::InspectScratchPublication(path, root) => {
            let report =
                queue::scratch::review_local_publication(&path, &root).map_err(inconclusive)?;
            scratch::review(report)
        }
        Request::InspectScratch(path, root, offset) => {
            let report = queue::scratch::inspect_local(&path, &root).map_err(inconclusive)?;
            scratch::inspection(&report, offset)
        }
        Request::InspectWaiting(path, root, offset) => {
            let report = queue::scratch::inspect_waiting(&path, &root).map_err(inconclusive)?;
            scratch::waiting(&report, offset)
        }
        Request::CheckScratchRecovery(path, root) => {
            let previous = read_bounded(input, queue::scratch::MAX_PUBLICATION_BYTES)?;
            let summary = queue::scratch::check_local_reopening(&path, &root, &previous)
                .map_err(inconclusive)?
                .ok_or_else(reopening_mismatch)?;
            Ok(reopening_report("scratch_queue_reopening_check", summary))
        }
        Request::Jobs(Format::Legacy) => {
            let bytes = read_bounded(input, queue::MAX_FILE_BYTES as usize)?;
            let jobs = queue::parse_document(&bytes).map_err(|error| invalid(error.to_string()))?;
            append_queue_json(&mut output, &jobs);
            Ok(output)
        }
        Request::Jobs(Format::Tracked) => {
            append_queue_json(&mut output, read_tracked(input)?.jobs());
            Ok(output)
        }
        Request::Check(format) => check_reopening(input, matches!(format, Format::Tracked)),
        Request::Diff(offset) => {
            let bytes = read_bounded(input, queue::MAX_TRACKED_PAIR_BYTES)?;
            let diff = queue::describe_tracked_reopening(&bytes)
                .map_err(|_| invalid("par de filas inválido ou demasiado extenso"))?;
            describe_diff(&diff, offset)
        }
        Request::Inventory(root) => {
            let inventory = workspace::inspect_workspace_root(&root).map_err(unavailable)?;
            append_workspace_inventory_json(&mut output, &inventory);
            bounded_report(output)
        }
        Request::Areas(root, offset) => {
            let report = read_tracked(input)?
                .inspect_areas(&root)
                .map_err(unavailable)?;
            append_report(&mut output, report, offset)?;
            bounded_report(output)
        }
        Request::Html { root, pair } => {
            let snapshot = if pair {
                let bytes = read_bounded(input, queue::MAX_TRACKED_PAIR_BYTES)?;
                queue::TrackedSnapshot::parse_reopening(&bytes)
                    .map_err(|_| invalid("par de filas inválido ou demasiado extenso"))?
                    .ok_or_else(reopening_mismatch)?
            } else {
                read_tracked(input)?
            };
            recovery_view::html(&snapshot, &root, recovery_view::Source::Local).map_err(unavailable)
        }
    }
    .map(CliReply::Content)
}

fn simple_preview(review: &queue::ReopeningReview, offset: usize) -> Result<String, CliError> {
    let summary = review.summary();
    let pending = review.pending();
    let head = review
        .jobs()
        .iter()
        .find(|job| job.state == queue::State::Queued);
    let fifo = head.map_or_else(
        || "null".to_owned(),
        |job| {
            format!(
                r#"{{"job_id":{},"attempts":{},"attempt_limit_reached":{}}}"#,
                job.id,
                job.attempts,
                job.attempt_limit_reached(),
            )
        },
    );
    bounded_report(format!(
        concat!(
            r#"{{"schema_version":1,"scope":"queue_reopening_preview","file_version":1,"#,
            r#""job_count":{},"total_attempts":{},"running_to_interrupted":{},"#,
            r#""already_interrupted":{},"failed":{},"cancelled":{},"fifo_head":{},{}"#,
            r#""recovery_verified":false,"processes_confirmed_empty":false,"#,
            r#""cleanup_authorized":false,"review_verified":false,"execution_authorized":false}}"#,
        ),
        summary.job_count,
        summary.total_attempts,
        summary.running_to_interrupted,
        pending.len() - summary.running_to_interrupted,
        summary.failed,
        summary.cancelled,
        fifo,
        pending_page(&pending, offset)?,
    ))
}

fn pending_page(pending: &[queue::PendingAttempt], offset: usize) -> Result<String, CliError> {
    let (end, next) = page(pending.len(), offset)?;
    let mut fields = format!(r#""offset":{offset},"next_offset":{next},"pending":["#);
    for (i, item) in pending[offset..end].iter().enumerate() {
        if i != 0 {
            fields.push(',');
        }
        write!(
            fields,
            r#"{{"job_id":{},"attempt":{},"state":"{}","attempt_limit_reached":{}}}"#,
            item.job_id,
            item.attempt,
            item.state.as_str(),
            item.attempt_limit_reached,
        )
        .expect("escrita em memória");
    }
    fields.push_str("],");
    Ok(fields)
}

fn read_tracked(input: &mut impl Read) -> Result<queue::TrackedSnapshot, CliError> {
    let bytes = read_bounded(input, queue::MAX_TRACKED_BYTES)?;
    queue::TrackedSnapshot::parse(&bytes)
        .map_err(|_| invalid("fila com áreas inválida ou demasiado extensa"))
}

fn parse_offset(raw: OsString) -> Result<usize, CliError> {
    let invalid_position = || invalid("posição de leitura inválida");
    let text = raw.to_str().ok_or_else(invalid_position)?;
    let value = text.parse::<usize>().map_err(|_| invalid_position())?;
    if value.to_string() != text || value > queue::MAX_JOBS + workspace::MAX_WORKSPACE_SCAN_ENTRIES
    {
        return Err(invalid_position());
    }
    Ok(value)
}

fn check_reopening(input: &mut impl Read, tracked: bool) -> Result<String, CliError> {
    let summary = if tracked {
        queue::check_tracked_reopening(&read_bounded(input, queue::MAX_TRACKED_PAIR_BYTES)?)
    } else {
        queue::check_reopening(&read_bounded(input, queue::MAX_REOPENING_BYTES as usize)?)
    }
    .map_err(|_| invalid("par de filas inválido ou demasiado extenso"))?
    .ok_or_else(reopening_mismatch)?;
    let scope = if tracked {
        "tracked_queue_reopening_check"
    } else {
        "declared_queue_reopening_check"
    };
    Ok(reopening_report(scope, summary))
}

fn reopening_report(scope: &str, summary: queue::ReopeningSummary) -> String {
    format!(
        concat!(
            r#"{{"schema_version":1,"scope":"{}","outcome":"consistent","#,
            r#""job_count":{},"running_to_interrupted":{},"total_attempts":{},"#,
            r#""cancelled":{},"failed":{},"snapshot_verified":false,"same_queue_verified":false,"#,
            r#""chronology_verified":false,"recovery_verified":false,"#,
            r#""review_verified":false,"execution_authorized":false}}"#,
        ),
        scope,
        summary.job_count,
        summary.running_to_interrupted,
        summary.total_attempts,
        summary.cancelled,
        summary.failed,
    )
}

fn bounded_report(output: String) -> Result<String, CliError> {
    if output.len() + 1 > MAX_REPORT_BYTES {
        return Err(invalid("relatório demasiado extenso"));
    }
    Ok(output)
}

fn optional_number(value: Option<usize>) -> String {
    value.map_or_else(|| "null".to_owned(), |n| n.to_string())
}

fn page(total: usize, offset: usize) -> Result<(usize, String), CliError> {
    page_with_limit(total, offset, workspace::MAX_REPORTED_WORKSPACE_CANDIDATES)
}

fn page_with_limit(total: usize, offset: usize, limit: usize) -> Result<(usize, String), CliError> {
    if offset > total {
        return Err(invalid("posição de leitura fora do relatório"));
    }
    let end = total.min(offset + limit);
    let next = optional_number((end < total).then_some(end));
    Ok((end, next))
}

fn describe_diff(diff: &queue::ReopeningDifferences, offset: usize) -> Result<String, CliError> {
    let total = diff.changes.len();
    let (end, next) = page(total, offset)?;
    let outcome = if diff.is_consistent() {
        "consistent"
    } else {
        "divergent"
    };
    let mut output = format!(
        concat!(
            r#"{{"schema_version":1,"scope":"tracked_reopening_differences","outcome":"{}","#,
            r#""before_jobs":{},"after_jobs":{},"root_changed":{},"total":{},"offset":{},"next_offset":{},"changes":["#
        ),
        outcome, diff.before_jobs, diff.after_jobs, diff.root_changed, total, offset, next
    );
    for (index, change) in diff.changes[offset..end].iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        write!(output, r#"{{"job_id":{},"fields":["#, change.job_id).expect("formatação de texto");
        append_fields(&mut output, &change.fields);
        output.push_str("]}");
    }
    output.push_str(concat!(
        r#"],"snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"#,
        r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#
    ));
    bounded_report(output)
}

fn append_fields(output: &mut String, fields: &[queue::ChangedField]) {
    for (i, field) in fields.iter().enumerate() {
        if i != 0 {
            output.push(',');
        }
        write!(output, r#""{}""#, field.as_str()).expect("formatação de texto");
    }
}

fn append_report(
    output: &mut String,
    report: queue::RecoveryReport,
    offset: usize,
) -> Result<(), CliError> {
    let total = report.areas.len();
    let (end, next) = page(total, offset)?;
    write!(output, concat!(
        r#"{{"schema_version":1,"scope":"tracked_area_review","job_count":{},"running":{},"interrupted":{},"#,
        r#""pending_terminal":{},"matching_metadata":{},"unassigned":{},"unclassified_entries":{},"#,
        r#""total":{},"offset":{},"next_offset":{},"areas":["#),
        report.job_count, report.running, report.interrupted, report.pending_terminal,
        report.matching_metadata, report.unassigned, report.unclassified_entries, total, offset, next
    ).expect("formatar numa String não falha");
    for (index, area) in report.areas[offset..end].iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        // Os dois caminhos de entrada limitam os nomes a identificadores ASCII e hífenes.
        write!(
            output,
            r#"{{"name":"{}","status":"{}","attempt":"#,
            area.name,
            area.status.as_str()
        )
        .expect("formatar numa String não falha");
        if let Some(info) = &area.attempt {
            write!(
                output,
                r#"{{"job_id":{},"number":{},"state":"{}"}}"#,
                info.job_id,
                info.attempt,
                info.state.as_str()
            )
            .expect("formatar numa String não falha");
        } else {
            output.push_str("null");
        }
        output.push('}');
    }
    output.push_str(concat!(
        r#"],"snapshot_verified":false,"ownership_verified":false,"processes_confirmed_empty":false,"#,
        r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#
    ));
    Ok(())
}
