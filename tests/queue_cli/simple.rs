use super::{run, TemporaryRoot};
use biolab_core::queue::{Queue, HEADER, MAX_FILE_BYTES, MAX_JOBS};
use std::fmt::Write as _;
use std::fs;
use std::path::Path;
use std::process::Output;

fn inspect(path: &Path, offset: &str) -> Output {
    run(&["inspect-queue", "1", path.to_str().unwrap(), offset], b"")
}

fn check(path: &Path, before: &[u8]) -> Output {
    run(
        &["check-local-queue-recovery", "1", path.to_str().unwrap()],
        before,
    )
}

fn assert_refusal(reply: Output, code: i32) {
    assert_eq!(reply.status.code(), Some(code));
    assert!(reply.stdout.is_empty());
    let message = String::from_utf8(reply.stderr).unwrap();
    assert!(!message.is_empty());
    assert!(!message.contains("private"));
}

#[test]
fn preview_reports_the_real_fifo_and_interruptions_without_disclosing_keys() {
    let root = TemporaryRoot::new();
    let path = root.0.join("private.tsv");
    drop(Queue::open(&path).unwrap());
    let before = format!(
        "{HEADER}\n1\tprivate\tfixture\trunning\t1\n4\tb\tfixture\tinterrupted\t1000\n9\tc\tfixture\tqueued\t1000\n10\td\tfixture\tqueued\t0\n13\te\tfixture\tfailed\t2\n18\tf\tfixture\tcancelled\t0\n"
    );
    fs::write(&path, &before).unwrap();
    let reply = run(&["inspect-queue", "1", path.to_str().unwrap()], b"");
    assert!(reply.status.success());
    assert!(reply.stderr.is_empty());
    assert_eq!(
        String::from_utf8(reply.stdout).unwrap(),
        concat!(
            r#"{"schema_version":1,"scope":"queue_reopening_preview","file_version":1,"#,
            r#""job_count":6,"total_attempts":2003,"running_to_interrupted":1,"#,
            r#""already_interrupted":1,"failed":1,"cancelled":1,"#,
            r#""fifo_head":{"job_id":9,"attempts":1000,"attempt_limit_reached":true},"#,
            r#""offset":0,"next_offset":null,"pending":["#,
            r#"{"job_id":1,"attempt":1,"state":"running","attempt_limit_reached":false},"#,
            r#"{"job_id":4,"attempt":1000,"state":"interrupted","attempt_limit_reached":true}],"#,
            r#""recovery_verified":false,"processes_confirmed_empty":false,"#,
            r#""cleanup_authorized":false,"review_verified":false,"execution_authorized":false}"#,
            "\n"
        )
    );
    assert_refusal(inspect(&path, "3"), 2);
    assert_refusal(check(&path, before.as_bytes()), 3);
    assert_eq!(fs::read(&path).unwrap(), before.as_bytes());
    drop(Queue::review_reopening(&path).unwrap().reopen().unwrap());
    let after = before.replace("running", "interrupted");
    let checked = check(&path, before.as_bytes());
    assert!(checked.status.success());
    let json = String::from_utf8(checked.stdout).unwrap();
    assert!(json.contains(r#""scope":"local_queue_reopening_check","outcome":"consistent""#));
    assert!(json.contains(r#""same_queue_verified":false"#));
    assert!(!json.contains("private"));
    assert_eq!(fs::read_to_string(&path).unwrap(), after);
}

#[test]
fn missing_busy_incompatible_and_invalid_inputs_leave_no_new_files() {
    let root = TemporaryRoot::new();
    let path = root.0.join("private.tsv");
    let before = format!("{HEADER}\n");
    for exists in [false, true] {
        if exists {
            fs::write(&path, &before).unwrap();
        }
        assert_refusal(inspect(&path, "0"), 2);
        assert_refusal(check(&path, before.as_bytes()), 2);
        assert_eq!(fs::read_dir(&root.0).unwrap().count(), usize::from(exists));
    }
    let queue = Queue::open(&path).unwrap();
    assert_refusal(inspect(&path, "0"), 2);
    assert_refusal(check(&path, before.as_bytes()), 2);
    drop(queue);
    assert_refusal(check(&path, b"incomplete"), 2);
    assert_refusal(check(&path, &vec![b'x'; MAX_FILE_BYTES as usize + 1]), 2);
    assert_eq!(fs::read(&path).unwrap(), before.as_bytes());
    let areas = root.0.join("areas");
    fs::create_dir(&areas).unwrap();
    let tracked = root.0.join("private-tracked");
    drop(Queue::create_tracked(&tracked, &areas).unwrap());
    let snapshot = fs::read(&tracked).unwrap();
    assert_refusal(inspect(&tracked, "0"), 2);
    assert_refusal(check(&tracked, before.as_bytes()), 2);
    assert_eq!(fs::read(&tracked).unwrap(), snapshot);
    assert_eq!(fs::read_dir(areas).unwrap().count(), 0);
}

#[test]
fn paged_review_still_checks_the_last_of_ten_thousand_jobs() {
    let root = TemporaryRoot::new();
    let path = root.0.join("private.tsv");
    drop(Queue::open(&path).unwrap());
    let mut before = format!("{HEADER}\n");
    for id in 1..=MAX_JOBS {
        writeln!(before, "{id}\tprivate-{id}\tfixture\trunning\t1").unwrap();
    }
    fs::write(&path, &before).unwrap();
    for (offset, next, count) in [
        ("0", "256", 256),
        ("9984", "null", 16),
        ("10000", "null", 0),
    ] {
        let reply = inspect(&path, offset);
        assert!(reply.status.success());
        assert!(reply.stdout.len() <= 65_536);
        let json = String::from_utf8(reply.stdout).unwrap();
        assert!(json.contains(r#""running_to_interrupted":10000"#));
        assert!(json.contains(r#""fifo_head":null"#));
        assert!(json.contains(&format!(r#""offset":{offset},"next_offset":{next},"#)));
        assert_eq!(json.matches(r#""job_id":"#).count(), count);
        assert!(!json.contains("private"));
    }
    assert_eq!(fs::read(&path).unwrap(), before.as_bytes());
    drop(Queue::open(&path).unwrap());
    assert!(check(&path, before.as_bytes()).status.success());
    let other = before.replace("private-10000", "private-10001");
    assert_ne!(other, before);
    assert_refusal(check(&path, other.as_bytes()), 3);
    let invalid = format!("{before}truncated");
    fs::write(&path, &invalid).unwrap();
    assert_refusal(inspect(&path, "0"), 2);
    assert_eq!(fs::read_to_string(&path).unwrap(), invalid);
}
