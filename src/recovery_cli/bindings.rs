//! Os grupos são ordinais locais ao relatório. Não há nomes, caminhos,
//! chaves ou números do sistema de ficheiros na saída.
use super::{bounded_report, optional_number as number, page, CliError};
use biolab_core::queue::BindingReview;
use std::fmt::Write as _;

pub(super) fn report(review: BindingReview, offset: usize) -> Result<String, CliError> {
    let (end, next) = page(review.conflicts.len(), offset)?;
    let outcome = if review.repeated_objects == 0 {
        "distinct_claims"
    } else {
        "ambiguous_claims"
    };
    let storage = match review.storage {
        None => "null".to_owned(),
        Some(ids) => format!(
            r#"{{"parent_group":{},"lock_group":{},"document_group":{}}}"#,
            number(ids.parent_group),
            number(ids.lock_group),
            number(ids.document_group)
        ),
    };
    let mut output = format!(
        concat!(
            r#"{{"schema_version":1,"scope":"tracked_binding_review","outcome":"{}","#,
            r#""job_count":{},"binding_count":{},"repeated_objects":{},"affected_attempts":{},"#,
            r#""storage":{},"offset":{},"next_offset":{},"conflicts":["#,
        ),
        outcome,
        review.job_count,
        review.binding_count,
        review.repeated_objects,
        review.conflicts.len(),
        storage,
        offset,
        next
    );
    for (index, row) in review.conflicts[offset..end].iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        write!(
            output,
            r#"{{"job_id":{},"attempt":{},"directory_group":{},"marker_group":{}}}"#,
            row.job_id,
            row.attempt,
            number(row.directory_group),
            number(row.marker_group)
        )
        .expect("texto em memória");
    }
    output.push_str(concat!(
        r#"],"areas_inspected":false,"ownership_verified":false,"chronology_verified":false,"#,
        r#""processes_confirmed_empty":false,"recovery_authorized":false,"#,
        r#""cleanup_authorized":false,"execution_authorized":false}"#,
    ));
    bounded_report(output)
}
