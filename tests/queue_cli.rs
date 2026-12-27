//! `describe-queue 1`: descrição só de leitura de um ficheiro de fila recebido por stdin.

use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

struct TemporaryRoot(PathBuf);

impl TemporaryRoot {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        for _ in 0..32 {
            let path = std::env::temp_dir().join(format!(
                "biolab-workspace-cli-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(error) => panic!("temporary root: {error}"),
            }
        }
        panic!("could not create temporary root")
    }
}

impl Drop for TemporaryRoot {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    // Uma escrita pode falhar se o processo rejeitar os argumentos sem ler; não importa aqui.
    let _ = child.stdin.take().unwrap().write_all(input);
    child.wait_with_output().unwrap()
}

#[test]
fn describes_workspace_candidates_without_authorizing_recovery_or_cleanup() {
    let root = TemporaryRoot::new();
    let candidate = root.0.join("attempt-1-a-2");
    fs::create_dir(&candidate).unwrap();
    fs::write(candidate.join("_biolab-owner"), b"unverified token").unwrap();
    fs::write(candidate.join("partial-output"), b"preserve-me").unwrap();
    fs::write(root.0.join("unclassified"), b"leave-me").unwrap();
    let root_arg = root.0.to_str().unwrap();

    let result = run(&["describe-workspaces", "1", root_arg], b"");
    assert_eq!(result.status.code(), Some(0));
    assert!(result.stderr.is_empty());
    let json = String::from_utf8(result.stdout).unwrap();
    assert_eq!(
        json,
        concat!(
            r#"{"schema_version":1,"scope":"possible_workspace_inventory","candidate_count":1,"omitted_candidates":0,"unclassified_entries":1,"candidates":[{"name":"attempt-1-a-2","owner_marker":"present_unverified"}],"snapshot_verified":false,"ownership_verified":false,"processes_confirmed_empty":false,"recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
            "\n"
        )
    );
    assert!(!json.contains(root_arg));
    assert_eq!(
        fs::read(candidate.join("partial-output")).unwrap(),
        b"preserve-me"
    );
    assert_eq!(
        fs::read(candidate.join("_biolab-owner")).unwrap(),
        b"unverified token"
    );
    assert_eq!(fs::read(root.0.join("unclassified")).unwrap(), b"leave-me");
}

#[test]
fn describes_jobs_and_counts_exactly() {
    let input = "biolab-queue\t1\n1\tjob-a\tfixture-adapter\tsucceeded\t1\n2\tjob-b\tfixture-adapter\tinterrupted\t1\n4\tjob-c\tother-adapter\tqueued\t0\n";
    let result = run(&["describe-queue", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(0));
    assert_eq!(
        String::from_utf8(result.stdout).unwrap(),
        concat!(
            r#"{"schema_version":1,"format_valid":true,"jobs":["#,
            r#"{"id":1,"key":"job-a","adapter_id":"fixture-adapter","state":"succeeded","attempts":1},"#,
            r#"{"id":2,"key":"job-b","adapter_id":"fixture-adapter","state":"interrupted","attempts":1},"#,
            r#"{"id":4,"key":"job-c","adapter_id":"other-adapter","state":"queued","attempts":0}],"#,
            r#""counts":{"queued":1,"running":0,"succeeded":1,"failed":0,"cancelled":0,"interrupted":1},"#,
            r#""execution_authorized":false,"review_verified":false}"#,
            "\n"
        )
    );
}

#[test]
fn describes_empty_queue() {
    let result = run(&["describe-queue", "1"], b"biolab-queue\t1\n");
    assert_eq!(result.status.code(), Some(0));
    assert!(String::from_utf8(result.stdout)
        .unwrap()
        .starts_with(r#"{"schema_version":1,"format_valid":true,"jobs":[],"counts":{"queued":0,"#));
}

#[test]
fn describes_maximum_queue_with_all_states_and_sparse_ids() {
    use biolab_core::queue::MAX_JOBS;
    use std::fmt::Write as _;

    let states = [
        "queued",
        "running",
        "succeeded",
        "failed",
        "cancelled",
        "interrupted",
    ];
    let mut input = String::from("biolab-queue\t1\n");
    let mut expected = String::from(r#"{"schema_version":1,"format_valid":true,"jobs":["#);
    for index in 0..MAX_JOBS {
        let id = 2 * index + 1;
        let state = states[index % states.len()];
        let attempts = usize::from(state != "queued");
        writeln!(input, "{id}\tjob-{id}\tx\t{state}\t{attempts}").unwrap();
        if index != 0 {
            expected.push(',');
        }
        write!(
            expected,
            r#"{{"id":{id},"key":"job-{id}","adapter_id":"x","state":"{state}","attempts":{attempts}}}"#
        )
        .unwrap();
    }
    expected.push_str(r#"],"counts":{"#);
    for (index, state) in states.iter().enumerate() {
        if index != 0 {
            expected.push(',');
        }
        let count = MAX_JOBS / states.len() + usize::from(index < MAX_JOBS % states.len());
        write!(expected, r#""{state}":{count}"#).unwrap();
    }
    expected.push_str(r#"},"execution_authorized":false,"review_verified":false}"#);
    expected.push('\n');
    let result = run(&["describe-queue", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(0));
    assert!(result.stderr.is_empty());
    assert_eq!(result.stdout, expected.as_bytes());
}

#[test]
fn checks_reopening_with_only_aggregates_and_no_queue_identifiers() {
    let before = include_str!("fixtures/queue-before-v1.tsv").replace("\r\n", "\n");
    let after = before.replace("\trunning\t", "\tinterrupted\t");
    let command = ["check-queue-recovery", "1"];
    let result = run(&command, format!("{before}---\n{after}").as_bytes());
    assert_eq!(result.status.code(), Some(0));
    assert!(result.stderr.is_empty());
    assert_eq!(
        result.stdout,
        concat!(
            r#"{"schema_version":1,"scope":"declared_queue_reopening_check","outcome":"consistent","#,
            r#""job_count":9,"running_to_interrupted":2,"total_attempts":3007,"#,
            r#""cancelled":2,"failed":1,"snapshot_verified":false,"same_queue_verified":false,"#,
            r#""chronology_verified":false,"recovery_verified":false,"#,
            r#""review_verified":false,"execution_authorized":false}"#,
            "\n"
        )
        .as_bytes()
    );
    for unchanged in [after.as_str(), "biolab-queue\t1\n"] {
        let result = run(&command, format!("{unchanged}---\n{unchanged}").as_bytes());
        assert_eq!(result.status.code(), Some(0));
        assert!(result.stderr.is_empty());
        assert!(String::from_utf8(result.stdout)
            .unwrap()
            .contains(r#""running_to_interrupted":0"#));
    }
}

#[test]
fn reopening_distinguishes_changed_records_from_invalid_transport() {
    let left = "biolab-queue\t1\n3\tprivate-a\tx\trunning\t2\n5\tprivate-b\ty\tfailed\t1\n";
    let right = left.replace("\trunning\t", "\tinterrupted\t");
    let header = "biolab-queue\t1\n";
    let command = ["check-queue-recovery", "1"];
    for different in [
        left.to_owned(),
        header.to_owned(),
        right.replace("private-b", "private-c"),
        right.replace("\ty\t", "\tx\t"),
        right.replace("3\t", "4\t"),
        right.replace("failed", "cancelled"),
        right.replace("interrupted", "queued"),
        right
            .replace("interrupted\t2", "interrupted\t1")
            .replace("failed\t1", "failed\t2"),
        format!("{right}6\tprivate-c\tz\tqueued\t0\n"),
    ] {
        let result = run(&command, format!("{left}---\n{different}").as_bytes());
        assert_eq!(result.status.code(), Some(3));
        assert!(result.stdout.is_empty());
        assert_eq!(
            result.stderr,
            "as filas divergem da reabertura prevista\n".as_bytes()
        );
    }
    for bad in [
        String::new(),
        left.to_owned(),
        format!("---\n{right}"),
        format!("{left}---\n"),
        format!("{left}---\r\n{right}"),
        format!("{left}---\n{right}---\n{header}"),
        format!("{left}---\n{}", right.trim_end()),
        format!("{left}---\n{header}4\tprivate-c\tz\tfailed\t0\n"),
        format!("{left}---\n{header}4\tprivate-c\tz\tqueued\t0\n3\tprivate-d\tz\tqueued\t0\n"),
        format!("{header}{}---\n{header}", "x".repeat(2 * 1024 * 1024)),
    ] {
        let result = run(&command, bad.as_bytes());
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert_eq!(
            result.stderr,
            "par de filas inválido ou demasiado extenso\n".as_bytes()
        );
    }
    let too_large = vec![b'x'; biolab_core::queue::MAX_REOPENING_BYTES as usize + 1];
    let result = run(&command, &too_large);
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
}

#[test]
fn reopening_checks_the_last_record_at_capacity() {
    use biolab_core::queue::{MAX_JOBS, MAX_JOB_ID};
    use std::fmt::Write as _;

    let mut before = String::from("biolab-queue\t1\n");
    let prefix = "k".repeat(59);
    let adapter = "x".repeat(64);
    for index in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - index) as u64;
        writeln!(before, "{id}\t{prefix}{index:05}\t{adapter}\trunning\t1000").unwrap();
    }
    let after = before.replace("\trunning\t", "\tinterrupted\t");
    let mut pair = format!("{before}---\n{after}");
    let command = ["check-queue-recovery", "1"];
    let result = run(&command, pair.as_bytes());
    assert_eq!(result.status.code(), Some(0));
    let report = String::from_utf8(result.stdout).unwrap();
    assert!(report.contains(r#""running_to_interrupted":10000,"total_attempts":10000000"#));
    pair.truncate(pair.len() - 5);
    pair.push_str("999\n");
    let result = run(&command, pair.as_bytes());
    assert_eq!(result.status.code(), Some(3));
    assert!(result.stdout.is_empty());
}

#[test]
fn rejects_invalid_input_versions_and_arguments_without_output() {
    for (args, input) in [
        (vec!["describe-workspaces", "2", "."], &b""[..]),
        (vec!["describe-workspaces", "1"], b""),
        (vec!["describe-workspaces", "1", ".", "extra"], b""),
        (
            vec!["describe-workspaces", "1", "biolab-missing-workspace-root"],
            b"",
        ),
        (vec!["describe-queue", "2"], &b"biolab-queue\t1\n"[..]),
        (vec!["describe-queue"], b"biolab-queue\t1\n"),
        (vec!["describe-queue", "1", "extra"], b"biolab-queue\t1\n"),
        (vec!["describe-queue", "1"], b"biolab-queue\t2\n"),
        (
            vec!["describe-queue", "1"],
            b"biolab-queue\t1\n1\tA\tx\tqueued\t0\n",
        ),
        (vec!["describe-queue", "1"], b""),
        (vec!["describe-queue", "1"], b"biolab-queue\t1"),
        (
            vec!["describe-queue", "1"],
            b"biolab-queue\t1\n1\ta\tx\tqueued\t0",
        ),
    ] {
        let result = run(&args, input);
        assert_eq!(result.status.code(), Some(2), "{args:?}");
        assert!(result.stdout.is_empty());
    }
    let oversized = vec![b'x'; 2 * 1024 * 1024 + 1];
    let result = run(&["describe-queue", "1"], &oversized);
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
}
