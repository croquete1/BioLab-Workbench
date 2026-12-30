//! Associações simultâneas. Os números são locais a uma única fotografia.
use super::{run, tracked_header, TemporaryRoot};
use biolab_core::queue::history::{HistoryError, RecoveryHistory};
use biolab_core::queue::{Queue, TrackedSnapshot};
use std::fs;

fn document(directory: u64, marker: u64) -> String {
    format!(
        "{}1\tprivate-one\tx\trunning\t1\n7\tprivate-two\ty\trunning\t2\n---\n\
        1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n\
        7\t2\tattempt-2-2-3\t7\t{directory}\t7\t{marker}\t12\n",
        tracked_header(2)
    )
}

fn history(
    first: &str,
    second: Option<&str>,
    volume: u64,
    first_file: u64,
    last_file: u64,
) -> String {
    let count = usize::from(second.is_some());
    let prefix = format!("storage\t{volume}\t1\t{volume}\t2\t{volume}\t");
    let mut raw = format!("biolab-recovery-history\t1\t{count}\n{prefix}{first_file}\n{first}");
    if let Some(after) = second {
        raw.push_str(&format!("===\tinterrupt\n{prefix}{last_file}\n{after}"));
    }
    raw
}

fn refused(args: &[&str], raw: &str) {
    let result = run(args, raw.as_bytes());
    assert_eq!(result.status.code(), Some(2), "{args:?}");
    assert!(result.stdout.is_empty());
    assert!(!String::from_utf8_lossy(&result.stderr).contains("private"));
}

#[test]
fn different_names_cannot_cover_the_same_directory_marker_or_crossed_roles() {
    for (directory, marker) in [(9, 12), (11, 10), (10, 12), (11, 9), (10, 9)] {
        let before = document(directory, marker);
        let after = before.replace("running", "interrupted");
        let pair = format!("{before}===\n{after}");
        refused(&["check-tracked-recovery", "1"], &pair);
        refused(&["describe-recovery-diff", "1"], &pair);
        refused(
            &["check-tracked-history", "1"],
            &history(&before, None, 8, 3, 0),
        );
        assert!(TrackedSnapshot::parse(before.as_bytes()).is_err());
    }
    let valid = document(11, 12);
    let pair = format!("{valid}===\n{}", valid.replace("running", "interrupted"));
    assert!(run(&["check-tracked-recovery", "1"], pair.as_bytes())
        .status
        .success());
}

#[test]
fn history_checks_storage_roles_at_each_step_and_distinguishes_devices() {
    let before = document(11, 12);
    let after = before.replace("running", "interrupted");
    for id in 9..=12 {
        for (start, end, invalid) in [(id, 4, 0), (3, id, 1)] {
            let raw = history(&before, Some(&after), 7, start, end);
            assert!(
                matches!(RecoveryHistory::parse(raw.as_bytes()), Err(HistoryError::InvalidSnapshot(step)) if step == invalid)
            );
            refused(&["check-tracked-history", "1"], &raw);
            let other = history(&before, Some(&after), 8, start, end);
            assert!(RecoveryHistory::parse(other.as_bytes()).is_ok());
        }
    }
    for raw in [
        document(1, 12),
        document(11, 1),
        document(2, 12),
        document(11, 2),
    ] {
        let invalid = history(&raw, None, 7, 3, 0);
        refused(&["check-tracked-history", "1"], &invalid);
    }
}

#[test]
fn an_ambiguous_live_document_is_never_rewritten_as_an_interruption() {
    let owner = TemporaryRoot::new();
    let areas = owner.0.join("areas");
    let path = owner.0.join("queue");
    fs::create_dir(&areas).unwrap();
    let queue = Queue::create_tracked(&path, &areas).unwrap();
    drop(queue);
    let lock = path.with_extension("lock");
    let marker = fs::read(&lock).unwrap();
    let raw = document(9, 12);
    fs::write(&path, &raw).unwrap();
    let opened = Queue::open_tracked(&path);
    assert!(opened.is_err());
    assert_eq!(fs::read(&path).unwrap(), raw.as_bytes());
    assert_eq!(fs::read(lock).unwrap(), marker);
    assert_eq!(fs::read_dir(areas).unwrap().count(), 0);
}

fn response(args: &[&str], raw: &str) -> String {
    let result = run(args, raw.as_bytes());
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    assert!(result.stderr.is_empty() && result.stdout.len() <= 65_536);
    let json = String::from_utf8(result.stdout).unwrap();
    for hidden in [
        "private",
        "attempt-",
        "biolab-queue",
        "biolab-tracked-queue",
    ] {
        assert!(!json.contains(hidden));
    }
    for field in [
        "areas_inspected",
        "ownership_verified",
        "chronology_verified",
        "processes_confirmed_empty",
        "recovery_authorized",
        "cleanup_authorized",
        "execution_authorized",
    ] {
        assert!(json.contains(&format!("\"{field}\":false")));
    }
    json
}

#[test]
fn the_diagnostic_groups_roles_without_returning_object_values_or_authority() {
    let review = ["review-tracked-bindings", "1"];
    let normal = response(&review, &document(11, 12));
    assert!(normal.contains(r#""outcome":"distinct_claims""#));
    assert!(normal.contains(r#""storage":null,"offset":0,"next_offset":null,"conflicts":[]"#));
    let raw = document(10, 9);
    let report = response(&review, &raw);
    assert!(report.contains(r#""outcome":"ambiguous_claims","job_count":2,"binding_count":2,"repeated_objects":2,"affected_attempts":2"#));
    assert!(report.contains(concat!(
        r#""conflicts":[{"job_id":1,"attempt":1,"directory_group":2,"marker_group":1},"#,
        r#"{"job_id":7,"attempt":2,"directory_group":1,"marker_group":2}]"#
    )));
    // A substituição bijetiva de todos os números dos objetos não muda o relatório.
    let renamed = raw
        .replace("\t7\t9\t", "\t7\t9876543210\t")
        .replace("\t7\t10\t", "\t7\t1234567890\t");
    assert_eq!(response(&review, &renamed), report);
    refused(&["review-tracked-bindings", "1", "3"], &raw);
    for broken in [
        raw.replace("attempt-2-", "attempt-1-"),
        document(8, 12),
        document(11, 11),
        raw.trim_end().to_owned(),
        raw.replace("\t12\n", "\t012\n"),
        raw.replace("\ty\trunning", "\ty\tqueued"),
    ] {
        refused(&review, &broken);
    }
}

#[test]
fn every_page_checks_the_last_claim_and_keeps_stable_groups_at_capacity() {
    use biolab_core::queue::{MAX_JOBS, MAX_JOB_ID};
    use std::fmt::Write as _;
    let mut raw = tracked_header(MAX_JOBS);
    let mut records = String::from("---\n");
    for i in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - i) as u64;
        writeln!(raw, "{id}\tprivate-{i}\tx\tinterrupted\t1000").unwrap();
        writeln!(
            records,
            "{id}\t1000\tattempt-1-2-{i:x}\t7\t{}\t7\t{}\t12",
            10 + i * 2,
            11 + i * 2
        )
        .unwrap();
    }
    raw.push_str(&records);
    let tail = raw.replace("\t20011\t12\n", "\t12\t12\n");
    let single = response(&["review-tracked-bindings", "1"], &tail);
    assert!(single.contains(r#""repeated_objects":1,"affected_attempts":2"#));
    assert!(single.contains(&format!(
        r#""job_id":{MAX_JOB_ID},"attempt":1000,"directory_group":null,"marker_group":1"#
    )));
    // Todos os marcadores declaram o mesmo objeto. A ordem numérica dos IDs mantém-se.
    let mut all = raw.split_once("---\n").unwrap().0.to_owned();
    all.push_str("---\n");
    for item in records.lines().skip(1) {
        let mut fields = item.split('\t').collect::<Vec<_>>();
        fields[6] = "90000000";
        writeln!(all, "{}", fields.join("\t")).unwrap();
    }
    for (offset, count, next) in [(0, 256, "256"), (9984, 16, "null"), (10000, 0, "null")] {
        let page = response(&["review-tracked-bindings", "1", &offset.to_string()], &all);
        assert!(page.contains(r#""repeated_objects":1,"affected_attempts":10000"#));
        assert!(page.contains(&format!(r#""next_offset":{next}"#)));
        assert_eq!(page.matches(r#""marker_group":1"#).count(), count);
        assert!(!page.contains("90000000"));
    }
    all.pop();
    refused(&["review-tracked-bindings", "1", "0"], &all);
}

#[test]
fn local_inspection_requires_the_original_lock_and_actual_root_without_opening_areas() {
    let owner = TemporaryRoot::new();
    let areas = owner.0.join("areas");
    let path = owner.0.join("queue");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue.submit("private-one", "x").unwrap();
    let file = path.to_str().unwrap();
    let root = areas.to_str().unwrap();
    let args = ["inspect-tracked-bindings", "1", file, root];
    refused(&args, "");
    drop(queue);
    let bytes = fs::read(&path).unwrap();
    let foreign = areas.join("foreign");
    fs::write(&foreign, b"preserve").unwrap();
    let summary = response(&args, "unused");
    assert!(summary
        .contains(r#""storage":{"parent_group":null,"lock_group":null,"document_group":null}"#));
    assert!(!summary.contains(file) && !summary.contains(root));
    refused(
        &[
            "inspect-tracked-bindings",
            "1",
            file,
            owner.0.to_str().unwrap(),
        ],
        "",
    );
    let lock = path.with_extension("lock");
    fs::rename(&lock, owner.0.join("preserve")).unwrap();
    refused(&args, "");
    assert!(!lock.exists());
    assert_eq!(fs::read(&foreign).unwrap(), b"preserve");
    assert_eq!(fs::read(&path).unwrap(), bytes);
}

#[test]
fn a_released_object_can_be_reused_in_a_later_snapshot_but_not_while_retained() {
    let before = document(11, 12).replace("running", "interrupted");
    let released = before
        .replace("\t8\t2\n", "\t8\t1\n")
        .replace(
            "1\tprivate-one\tx\tinterrupted",
            "1\tprivate-one\tx\tqueued",
        )
        .replace("1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n", "");
    for (id, allowed) in [(9, true), (10, true), (11, false), (12, false)] {
        let series = format!(
            "biolab-recovery-history\t1\t1\nstorage\t7\t1\t7\t2\t7\t3\n{before}\
             ===\treconcile\tretry/1/1\nstorage\t7\t1\t7\t2\t7\t{id}\n{released}"
        );
        let parsed = RecoveryHistory::parse(series.as_bytes());
        if allowed {
            assert_eq!(parsed.unwrap().pending(), 1);
            assert!(run(&["check-tracked-history", "1"], series.as_bytes())
                .status
                .success());
        } else {
            assert!(matches!(parsed, Err(HistoryError::InvalidSnapshot(1))));
            refused(&["check-tracked-history", "1"], &series);
        }
    }
}
