//! Relatórios limitados aos campos públicos e às transições validadas.
use super::{bounded_report, pending_page, CliError};
use biolab_core::queue::scratch::{
    Publication, PublicationChange, PublicationReview, RecoveryComparison, RecoveryMatch,
    RecoveryPlan, ScratchInspection, ScratchSummary,
};
use std::fmt::Write as _;

fn optional_boolean(value: Option<bool>) -> &'static str {
    match value {
        Some(true) => "true",
        Some(false) => "false",
        None => "null",
    }
}

fn local_fields(compatible: Option<bool>, slots: bool, delivery: Option<bool>) -> String {
    format!(
        concat!(
            r#""local_bindings_match":true,"compiled_artifact_match":{},"#,
            r#""slots_have_entries":{},"delivery_has_entries":{},"#,
        ),
        optional_boolean(compatible),
        slots,
        optional_boolean(delivery),
    )
}

pub(super) fn inspection(value: &ScratchInspection, offset: usize) -> Result<String, CliError> {
    let mut fields = local_fields(
        value.compiled_artifact_match,
        value.slots_have_entries,
        value.delivery_has_entries,
    );
    fields.push_str(&pending_page(&value.pending, offset)?);
    report(value.summary, &fields)
}

pub(super) fn waiting(
    value: &biolab_core::queue::scratch::WaitingInspection,
    offset: usize,
) -> Result<String, CliError> {
    let (end, next) = super::page(value.waiting.len(), offset)?;
    let mut fields = review_fields(&value.publication);
    write!(
        fields,
        r#""offset":{offset},"next_offset":{next},"waiting":["#
    )
    .expect("escrita em memória");
    for (index, id) in value.waiting[offset..end].iter().enumerate() {
        if index != 0 {
            fields.push(',');
        }
        write!(
            fields,
            r#"{{"job_id":{},"attempt":{}}}"#,
            id.job_id, id.attempt
        )
        .expect("escrita em memória");
    }
    fields.push_str("],");
    report(value.publication.summary, &fields)
}

pub(super) fn review(value: PublicationReview) -> Result<String, CliError> {
    report(value.summary, &review_fields(&value))
}

fn review_fields(value: &PublicationReview) -> String {
    let mut fields = match value.local {
        None => String::from(r#""local_bindings_match":null,"#),
        Some(local) => local_fields(
            local.compiled_artifact_match,
            local.slots_have_entries,
            local.delivery_has_entries,
        ),
    };
    fields.push_str(r#""processes_confirmed_empty":false,"change":"#);
    match &value.change {
        None => fields.push_str("null"),
        Some(PublicationChange::Append {
            first_job_id,
            last_job_id,
        }) => {
            write!(
                fields,
                concat!(
                    r#"{{"kind":"append","first_job_id":{},"last_job_id":{},"#,
                    r#""count":{},"to":"queued","attempts":0}}"#,
                ),
                first_job_id,
                last_job_id,
                last_job_id - first_job_id + 1,
            )
            .expect("escrita em memória");
        }
        Some(PublicationChange::Transition { from, to, jobs }) => {
            write!(
                fields,
                r#"{{"kind":"transition","from":"{}","to":"{}","count":{},"jobs":["#,
                from.as_str(),
                to.as_str(),
                jobs.len(),
            )
            .expect("escrita em memória");
            for (index, job) in jobs.iter().enumerate() {
                if index != 0 {
                    fields.push(',');
                }
                write!(
                    fields,
                    r#"{{"job_id":{},"attempts_before":{},"attempts_after":{}}}"#,
                    job.job_id, job.before, job.after,
                )
                .expect("escrita em memória");
            }
            fields.push_str("]}");
        }
    }
    fields.push(',');
    fields
}

pub(crate) fn plan(value: &RecoveryPlan) -> Result<String, CliError> {
    let mut fields = review_fields(value.publication());
    if value.is_batch() {
        let planned = value.planned();
        write!(
            fields,
            r#""batch":true,"interrupt":{},"abandon":{},"cancel_waiting":{},"#,
            value.before().running,
            planned.abandoned,
            planned.cancelled_waiting,
        )
        .expect("escrita em memória");
    }
    fields.push_str(r#""decision_preview":true,"writes_performed":false,"changes":["#);
    for (index, change) in value.changes().iter().enumerate() {
        if index != 0 {
            fields.push(',');
        }
        write!(
            fields,
            r#"{{"job_id":{},"attempt":{},"from":"{}","to":"{}"}}"#,
            change.id.job_id,
            change.id.attempt,
            change.from.as_str(),
            change.to.as_str(),
        )
        .expect("escrita em memória");
    }
    fields.push_str("],");
    report(value.before(), &fields)
}

pub(crate) fn comparison(value: RecoveryComparison) -> Result<String, CliError> {
    use biolab_core::queue::scratch::RecoveryItem;
    let outcome = match value.outcome {
        RecoveryMatch::Unchanged => "unchanged",
        RecoveryMatch::SettledOnly => "settled_only",
        RecoveryMatch::InterruptedOnly => "interrupted_only",
        RecoveryMatch::AfterAbandon => "after_abandon",
        RecoveryMatch::AfterCancelWaiting => "after_cancel_waiting",
        RecoveryMatch::Applied => "applied",
    };
    let mut fields = format!(
        r#""decision_match":"{outcome}","writes_performed":false,"processes_confirmed_empty":false,""#,
    );
    if let Some(items) = value.remaining() {
        if items
            .iter()
            .any(|item| matches!(item, RecoveryItem::RetryWatched(_)))
        {
            fields.push_str(r#""requires_original_witness":true,"#);
        }
        fields.push_str(r#""remaining":["#);
        for (index, item) in items.iter().enumerate() {
            if index != 0 {
                fields.push(',');
            }
            let verb = match item {
                RecoveryItem::Hold(_) => "hold",
                RecoveryItem::Abandon(_) => "abandon",
                RecoveryItem::CancelWaiting(_) => "cancel-waiting",
                RecoveryItem::RetryWatched(_) => "retry-watched",
            };
            let id = item.id();
            write!(
                fields,
                r#"{{"action":"{verb}","job_id":{},"attempt":{}}}"#,
                id.job_id, id.attempt
            )
            .expect("escrita em memória");
        }
        fields.push_str("],");
    }
    report(value.current, &fields)
}

pub(super) fn report(summary: ScratchSummary, fields: &str) -> Result<String, CliError> {
    let scope = if summary.shared {
        "shared_echo"
    } else if summary.echo {
        "scratch_echo"
    } else {
        "scratch_queue"
    };
    let publication = match summary.publication {
        Publication::Unchecked => "unchecked",
        Publication::Before => "before",
        Publication::After => "after",
        Publication::Settled => "settled",
    };
    bounded_report(format!(
        concat!(
            r#"{{"schema_version":1,"scope":"{}","file_version":{},"publication":"{}","#,
            r#""job_count":{},"total_attempts":{},"counts":{{"queued":{},"running":{},"interrupted":{},"#,
            r#""succeeded":{},"failed":{},"cancelled":{}}},{}"identity_verified":false,"#,
            r#""chronology_verified":false,"recovery_verified":false,"cleanup_authorized":false,"#,
            r#""review_verified":false,"execution_authorized":false}}"#,
        ),
        scope,
        summary.version,
        publication,
        summary.job_count,
        summary.total_attempts,
        summary.queued,
        summary.running,
        summary.interrupted,
        summary.succeeded,
        summary.failed,
        summary.cancelled,
        fields,
    ))
}
