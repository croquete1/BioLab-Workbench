//! Mostrar a primeira diferença e as tentativas afetadas sem incluir chaves,
//! valores de armazenamento, nomes ou argumentos de decisões.
use super::{
    bounded_report, diagnostic, invalid, location, number, parse_offset, CliError, CliReply,
    HistoryOptions, USAGE,
};
use crate::recovery_cli::page_with_limit;
use biolab_core::queue::history::{review_recovery_chain, AttemptHistory, ChainRelation};
use std::ffi::OsString;
use std::fmt::Write as _;
use std::path::PathBuf;

// Duas séries de eventos por tentativa, dentro do limite de 64 KiB.
const ATTEMPTS_PER_PAGE: usize = 128;

pub(in crate::recovery_cli) struct Request {
    reference: PathBuf,
    offset: usize,
}

impl Request {
    pub(super) fn parse(args: &mut impl Iterator<Item = OsString>) -> Result<Self, CliError> {
        if args.next().is_none_or(|value| value != "--since") {
            return Err(invalid(USAGE));
        }
        let reference = location(args.next())?;
        let offset = args
            .next()
            .map(parse_offset)
            .transpose()?
            .unwrap_or_default();
        Ok(Self { reference, offset })
    }

    pub(super) fn response(self, files: HistoryOptions) -> Result<CliReply, CliError> {
        let (Some(evidence), None) = (files.input, files.output) else {
            return Err(invalid(USAGE));
        };
        let report = review_recovery_chain(&self.reference, &evidence).map_err(diagnostic)?;
        let rows = report.changes.as_deref().unwrap_or_default();
        let offset = self.offset;
        let (end, next) = page_with_limit(rows.len(), offset, ATTEMPTS_PER_PAGE)?;
        let first = match report.relation {
            ChainRelation::Identical => None,
            ChainRelation::DifferentInitial => Some(0),
            _ => report.common_steps.map(|steps| steps + 1),
        };
        let mut output = format!(
            concat!(
                r#"{{"schema_version":1,"scope":"tracked_history_chain","outcome":"{}","#,
                r#""last_snapshot":"{}","reference_steps":{},"evidence_steps":{},"#,
                r#""common_steps":{},"first_difference":{},"#,
                r#""changed_attempts":{},"offset":{},"next_offset":{},"changes":["#,
            ),
            report.relation.as_str(),
            report.last_snapshot.as_str(),
            report.reference_steps,
            report.evidence_steps,
            number(report.common_steps),
            number(first),
            number(report.changes.as_ref().map(Vec::len)),
            offset,
            next
        );
        for (index, row) in rows[offset..end].iter().enumerate() {
            if index != 0 {
                output.push(',');
            }
            write!(
                output,
                r#"{{"job_id":{},"attempt":{},"reference":"#,
                row.reference.job_id, row.reference.attempt
            )
            .expect("texto em memória");
            events(&mut output, &row.reference);
            output.push_str(r#","evidence":"#);
            events(&mut output, &row.evidence);
            output.push('}');
        }
        output.push_str(concat!(
            r#"],"live_queue_checked":false,"areas_inspected":false,"chronology_verified":false,"#,
            r#""ownership_verified":false,"processes_confirmed_empty":false,"recovery_authorized":false,"#,
            r#""cleanup_authorized":false,"execution_authorized":false}"#,
        ));
        bounded_report(output).map(CliReply::Content)
    }
}

fn events(out: &mut String, row: &AttemptHistory) {
    write!(
        out,
        r#"{{"state":"{}","interrupted_at":{},"cancelled_at":{},"released_at":{}}}"#,
        row.current.as_str(),
        number(row.interrupted_at),
        number(row.cancelled_at),
        number(row.released_at)
    )
    .expect("texto em memória");
}
