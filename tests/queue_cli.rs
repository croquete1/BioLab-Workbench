//! Diagnósticos locais e recusa de confirmação administrativa por stdin redirecionado.

#[path = "queue_cli/bindings.rs"]
mod bindings;
#[path = "queue_cli/changes.rs"]
mod changes;
#[path = "queue_cli/fixture_log.rs"]
mod fixture_log;
#[path = "queue_cli/history.rs"]
mod history;
#[path = "queue_cli/hold.rs"]
mod hold;
#[path = "queue_cli/scratch.rs"]
mod scratch;
#[path = "queue_cli/simple.rs"]
mod simple;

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
fn tracked_review_pages_the_full_scan_and_omits_private_fields() {
    use biolab_core::queue::Queue;
    use biolab_core::workspace::{OutputPlan, Quota};
    let root = TemporaryRoot::new();
    let areas = root.0.join("areas");
    fs::create_dir(&areas).unwrap();
    let path = root.0.join("tracked");
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    let id = queue.submit("private-key", "private-adapter").unwrap();
    let job = queue.get(id).unwrap().clone();
    let plan = OutputPlan::new(
        &[],
        Quota {
            max_total_bytes: 0,
            max_files: 0,
            max_entries: 1,
        },
    )
    .unwrap();
    let _owner = queue.start_custodied(&job, &areas, plan).unwrap();
    let name = queue.inspect_areas(&areas).unwrap().areas[0].name.clone();
    let input = fs::read(&path).unwrap();
    let arg = areas.to_str().unwrap();
    let result = run(&["describe-recovery", "1", arg], &input);
    assert!(result.status.success());
    let json = String::from_utf8(result.stdout).unwrap();
    assert_eq!(
        json,
        format!(
            concat!(
                r#"{{"schema_version":1,"scope":"tracked_area_review","job_count":1,"running":1,"interrupted":0,"#,
                r#""pending_terminal":0,"matching_metadata":1,"unassigned":0,"unclassified_entries":0,"total":1,"#,
                r#""offset":0,"next_offset":null,"areas":[{{"name":"{}","status":"metadata_match_unverified","#,
                r#""attempt":{{"job_id":1,"number":1,"state":"running"}}}}],"snapshot_verified":false,"#,
                r#""ownership_verified":false,"processes_confirmed_empty":false,"recovery_authorized":false,"#,
                r#""cleanup_authorized":false,"execution_authorized":false}}"#,
                "\n"
            ),
            name
        )
    );
    let jobs = run(&["describe-tracked-queue", "1"], &input);
    assert!(jobs.status.success());
    assert_eq!(
        jobs.stdout,
        run(
            &["describe-queue", "1"],
            b"biolab-queue\t1\n1\tprivate-key\tprivate-adapter\trunning\t1\n"
        )
        .stdout
    );
    for i in 0..257 {
        fs::create_dir(areas.join(format!("extra-{i:03}-1-a-2"))).unwrap();
    }
    let first = run(&["describe-recovery", "1", arg], &input);
    assert!(first.status.success());
    let first = String::from_utf8(first.stdout).unwrap();
    assert_eq!(first.matches(r#""status":"#).count(), 256);
    assert!(first.contains(r#""total":258,"offset":0,"next_offset":256"#));
    let last = run(&["describe-recovery", "1", arg, "256"], &input);
    let last = String::from_utf8(last.stdout).unwrap();
    assert_eq!(last.matches(r#""attempt":null"#).count(), 2);
    assert!(last.contains(r#""next_offset":null"#));
    assert!(last.contains("extra-256-1-a-2"));
    for args in [
        vec!["describe-recovery", "1", arg, "259"],
        vec!["describe-recovery", "1", root.0.to_str().unwrap()],
    ] {
        let result = run(&args, &input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(!String::from_utf8(result.stderr)
            .unwrap()
            .contains(root.0.to_str().unwrap()));
    }
    assert_eq!(fs::read(path).unwrap(), input);
}

fn tracked_header(count: usize) -> String {
    let platform = if cfg!(windows) { "windows" } else { "unix" };
    format!("biolab-tracked-queue\t1\t{platform}\t7\t8\t{count}\nbiolab-queue\t1\n")
}

#[test]
fn tracked_reopening_distinguishes_swapped_bindings_from_corrupt_records() {
    use biolab_core::queue::TrackedSnapshot;
    let before = format!("{}1\ta\tx\trunning\t1\n7\tb\ty\trunning\t2\n---\n1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n7\t2\tattempt-2-2-3\t7\t11\t7\t12\t13\n", tracked_header(2));
    let after = before.replace("running", "interrupted");
    let check = |right: &str| {
        run(
            &["check-tracked-recovery", "1"],
            format!("{before}===\n{right}").as_bytes(),
        )
    };
    let result = check(&after);
    assert!(result.status.success());
    assert!(String::from_utf8(result.stdout)
        .unwrap()
        .contains(r#""running_to_interrupted":2"#));
    for divergence in [
        before.clone(),
        after.replace("\t7\t8\t", "\t7\t18\t"),
        after
            .replace("attempt-1-", "swap-")
            .replace("attempt-2-", "attempt-1-")
            .replace("swap-", "attempt-2-"),
        after.replace("\t12\t13\n", "\t12\t14\n"),
        after.replace("\tb\ty\t", "\tc\ty\t"),
    ] {
        let result = check(&divergence);
        assert_eq!(result.status.code(), Some(3));
        assert!(result.stdout.is_empty());
    }
    for invalid in [
        after.replace("attempt-2-2-3", "attempt-1-2-3"),
        after.replace("attempt-2-2-3", "../attempt-2-2-3"),
        after.replace("attempt-2-2-3", "attempt-02-2-3"),
        after.replace("attempt-2-2-3", "attempt-2-2-3\\a"),
        after.replace("\t7\t12\t13\n", "\t8\t12\t13\n"),
        after.replace("\t12\t13\n", "\t12\t0\n"),
        after.replace("\t11\t7\t12\t", "\t11\t7\t11\t"),
        after.replace("\n7\t2\tattempt", "\n7\t1\tattempt"),
        after.replace("\n7\t2\tattempt", "\n6\t2\tattempt"),
        after.replace("\n7\t2\tattempt", "\n1\t2\tattempt"),
        after.replace("interrupted", "queued"),
        after.replace("\t8\t2\n", "\t8\t1\n"),
        after.replace("\t8\t2\n", "\t8\t3\n"),
        after.replace("\t8\t2\n", "\t8\t02\n"),
        after.replace("\t7\t8\t", "\t7\t18446744073709551616\t"),
        after.trim_end().to_owned(),
        format!("{after}\n"),
    ] {
        assert!(TrackedSnapshot::parse(invalid.as_bytes()).is_err());
        let result = check(&invalid);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
    for end in 0..before.len() {
        assert!(TrackedSnapshot::parse(&before.as_bytes()[..end]).is_err());
    }
}

#[test]
fn tracked_reopening_checks_the_last_binding_at_capacity() {
    use biolab_core::queue::{MAX_JOBS, MAX_JOB_ID, MAX_TRACKED_BYTES};
    use std::fmt::Write as _;
    let mut before = tracked_header(MAX_JOBS);
    let mut records = String::new();
    let prefix = "k".repeat(59);
    let adapter = "x".repeat(64);
    for i in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - i) as u64;
        writeln!(before, "{id}\t{prefix}{i:05}\t{adapter}\trunning\t1000").unwrap();
        writeln!(
            records,
            "{id}\t1000\tattempt-ffffffff-ffffffffffffffffffffffffffffffff-{i:x}\t7\t{}\t7\t{}\t58",
            2 * i + 10,
            2 * i + 11
        )
        .unwrap();
    }
    before.push_str("---\n");
    before.push_str(&records);
    let after = before.replace("running", "interrupted");
    let mut pair = format!("{before}===\n{after}");
    let cancelled = after.replace("interrupted", "cancelled");
    let selection: Vec<_> = (0..MAX_JOBS)
        .map(|offset| (MAX_JOB_ID - offset as u64, 1000))
        .collect();
    let change_pair = format!("{after}===\n{cancelled}");
    let summary =
        biolab_core::queue::check_tracked_cancellation(change_pair.as_bytes(), &selection)
            .unwrap()
            .unwrap();
    assert_eq!(summary.interrupted_to_cancelled, MAX_JOBS);
    assert_eq!(summary.remaining_interrupted, 0);
    assert!(biolab_core::queue::check_tracked_cancellation(
        change_pair.as_bytes(),
        &selection[1..]
    )
    .unwrap()
    .is_none());
    let args = ["check-tracked-recovery", "1"];
    let result = run(&args, pair.as_bytes());
    assert_eq!(result.status.code(), Some(0));
    assert!(String::from_utf8(result.stdout)
        .unwrap()
        .contains(r#""job_count":10000,"running_to_interrupted":10000"#));
    pair.truncate(pair.len() - 3);
    pair.push_str("57\n");
    let result = run(&args, pair.as_bytes());
    assert_eq!(result.status.code(), Some(3));
    assert!(result.stdout.is_empty());
    let oversized = vec![b'x'; MAX_TRACKED_BYTES + 1];
    let result = run(&["describe-tracked-queue", "1"], &oversized);
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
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

#[test]
fn tracked_review_html_checks_the_pair_before_inspection_and_preserves_every_entry() {
    use biolab_core::queue::Queue;
    use biolab_core::workspace::{OutputPlan, Quota, OWNER_MARKER};
    let temp = TemporaryRoot::new();
    let path = temp.0.join("private-filename");
    let areas = temp.0.join("private-root");
    fs::create_dir(&areas).unwrap();
    let arg = areas.to_str().unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue
        .submit_batch(&[
            ("private-a", "private-engine"),
            ("private-b", "private-engine"),
        ])
        .unwrap();
    let quota = Quota {
        max_files: 1,
        max_total_bytes: 8,
        max_entries: 2,
    };
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), OutputPlan::new(&["output"], quota).unwrap()))
        .collect();
    let mut owners = queue.start_custodied_batch(&areas, requests).unwrap();
    owners[0]
        .write_output(&queue, "output", b"preserve")
        .unwrap();
    let original = queue.inspect_areas(&areas).unwrap();
    let directory = areas.join(&original.areas[0].name);
    let marker = directory.join(OWNER_MARKER);
    let token = fs::read_to_string(&marker).unwrap();
    fs::rename(&marker, temp.0.join("saved")).unwrap();
    queue.cancel(2).unwrap();
    let before = fs::read(&path).unwrap();
    drop(owners);
    drop(queue);
    let queue = Queue::open_tracked(&path).unwrap();
    let after = fs::read(&path).unwrap();
    let pair = [before.as_slice(), b"===\n", &after].concat();
    for index in 0..257 {
        fs::create_dir(areas.join(format!("extra-{index:03}-1-a-2"))).unwrap();
    }
    fs::write(areas.join("not&public"), b"private-text").unwrap();
    let args = ["review-recovery", "1", arg, "--pair"];
    let result = run(&args, &pair);
    assert!(result.status.success());
    assert!(result.stderr.is_empty());
    assert_eq!(result.stdout, run(&args, &pair).stdout);
    assert!(result.stdout.len() <= biolab_core::recovery_view::MAX_HTML_BYTES);
    let html = String::from_utf8(result.stdout).unwrap();
    assert!(html.starts_with("<!doctype html>"));
    assert!(html.ends_with("</html>\n"));
    for expected in [
        r#"<html lang="pt-PT">"#,
        "default-src 'none'",
        "style-src 'sha256-",
        "Preserve as áreas.",
        "Marcador em falta",
        "Posse por verificar",
        "extra-256-1-a-2",
        "Uma tarefa passou a interrompida.",
        "Cancelada · Tentativa 1",
        "Nomes omitidos",
        "Tarefa 2",
    ] {
        assert!(html.contains(expected), "falta {expected}");
    }
    for forbidden in [
        "<script",
        "<form",
        "<iframe",
        "unsafe-inline",
        "http:",
        "https:",
        "private-",
        "not&public",
        "preserve",
        "Demonstração sintética",
        OWNER_MARKER,
        &token,
        arg,
    ] {
        assert!(!html.contains(forbidden), "campo inesperado");
    }
    assert_eq!(html.matches("<code>").count(), 259);
    let order = ["divergencias", "sem-associacao", "coincidencias"].map(|group| {
        assert_eq!(html.matches(&format!(r##"href="#{group}""##)).count(), 1);
        html.find(&format!(r#"<section id="{group}""#)).unwrap()
    });
    assert!(order[0] < order[1] && order[1] < order[2]);
    for (input, code) in [
        (before.clone(), 2),
        ([before.as_slice(), b"===\n", &before].concat(), 3),
        ([pair.as_slice(), b"===\n", &after].concat(), 2),
    ] {
        let result = run(&args, &input);
        assert_eq!(result.status.code(), Some(code));
        assert!(result.stdout.is_empty());
    }
    assert_eq!(fs::read(&path).unwrap(), after);
    assert_eq!(fs::read(directory.join("output")).unwrap(), b"preserve");
    assert!(!marker.exists());
    drop(queue);
}

#[test]
fn tracked_review_html_handles_empty_and_full_documents_without_silent_truncation() {
    use biolab_core::queue::{Queue, MAX_JOBS, MAX_JOB_ID};
    use std::fmt::Write as _;
    let temp = TemporaryRoot::new();
    let path = temp.0.join("queue");
    let areas = temp.0.join("empty");
    fs::create_dir(&areas).unwrap();
    let queue = Queue::create_tracked(&path, &areas).unwrap();
    let empty = fs::read_to_string(&path).unwrap();
    let args = ["review-recovery", "1", areas.to_str().unwrap()];
    let result = run(&args, empty.as_bytes());
    assert!(result.status.success());
    let html = String::from_utf8(result.stdout).unwrap();
    assert!(html.contains("Não há áreas registadas"));
    assert!(html.contains("A reabertura não foi comparada"));
    assert!(!html.contains("<a "));
    assert!(!html.contains("<section"));
    let first = empty.lines().next().unwrap();
    let volume = first.split('\t').nth(3).unwrap();
    let parent = first.split('\t').nth(4).unwrap().parse::<u64>().unwrap();
    let header = first.strip_suffix("\t0").unwrap();
    let mut bytes = format!("{header}\t{MAX_JOBS}\nbiolab-queue\t1\n");
    let mut records = String::from("---\n");
    for i in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - i) as u64;
        let dir = parent.wrapping_add(2 * i as u64);
        let marker = dir.wrapping_add(1);
        writeln!(bytes, "{id}\tkey-{i}\tengine\tinterrupted\t1000").unwrap();
        let counter = u64::MAX - (MAX_JOBS - i) as u64;
        writeln!(records,"{id}\t1000\tattempt-ffffffff-ffffffffffffffffffffffffffffffff-{counter:x}\t{volume}\t{dir}\t{volume}\t{marker}\t58").unwrap();
    }
    bytes.push_str(&records);
    let result = run(&args, bytes.as_bytes());
    assert!(result.status.success());
    let html = String::from_utf8(result.stdout).unwrap();
    assert_eq!(html.matches("Pasta não localizada").count(), MAX_JOBS);
    assert!(html.contains(&format!("Tarefa {MAX_JOB_ID}")));
    assert!(!html.contains("key-"));
    assert!(html.ends_with("</html>\n"));
    assert_eq!(queue.jobs().len(), 0);
    assert!(fs::read_dir(areas).unwrap().next().is_none());
}

#[test]
fn tracked_diff_identifies_each_changed_field_without_disclosing_the_values() {
    use biolab_core::queue::{check_tracked_reopening, describe_tracked_reopening};
    let before=format!("{}2\ta\tx\trunning\t1\n4\tb\ty\tinterrupted\t1\n5\tc\tz\tqueued\t1\n6\td\tv\tfailed\t1\n7\te\tw\trunning\t3\n---\n2\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n4\t1\tattempt-1-2-4\t7\t11\t7\t12\t13\n7\t3\tattempt-1-2-7\t7\t15\t7\t16\t13\n",tracked_header(3));
    let after = before.replace("\trunning\t", "\tinterrupted\t");
    let other=format!("{}1\tfirst\tv\tqueued\t0\n2\tprivate-key\tprivate-adapter\tfailed\t2\n5\tc\tz\tinterrupted\t1\n6\td\tv\tfailed\t1\n7\te\tw\tcancelled\t3\n8\tlast\tv\tqueued\t0\n---\n2\t2\tattempt-3-2-1\t7\t19\t7\t20\t20\n5\t1\tattempt-1-2-5\t7\t25\t7\t26\t22\n",tracked_header(2));
    let command = ["describe-recovery-diff", "1"];
    let pair = format!("{before}===\n{other}");
    let result = run(&command, pair.as_bytes());
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap(),
        concat!(
            r#"{"schema_version":1,"scope":"tracked_reopening_differences","outcome":"divergent","before_jobs":5,"after_jobs":6,"root_changed":false,"total":6,"offset":0,"next_offset":null,"changes":["#,
            r#"{"job_id":1,"fields":["added"]},{"job_id":2,"fields":["key","adapter","state","attempt","area_name","directory","marker","marker_bytes"]},"#,
            r#"{"job_id":4,"fields":["missing"]},{"job_id":5,"fields":["state","area_added"]},{"job_id":7,"fields":["state","area_missing"]},{"job_id":8,"fields":["added"]}],"#,
            r#""snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
            "\n"
        )
    );
    for (right, same_root) in [
        (after.clone(), true),
        (after.replace("\t7\t8\t3\n", "\t7\t18\t3\n"), false),
    ] {
        let pair = format!("{before}===\n{right}");
        let bytes = pair.as_bytes();
        let explanation = describe_tracked_reopening(bytes).unwrap();
        assert_eq!(
            explanation.is_consistent(),
            check_tracked_reopening(bytes).unwrap().is_some()
        );
        assert_eq!(explanation.is_consistent(), same_root);
        assert!(explanation.changes.is_empty());
        assert_ne!(explanation.root_changed, same_root);
        let result = run(&command, bytes);
        assert!(result.status.success());
        let text = String::from_utf8(result.stdout).unwrap();
        assert!(text.contains(if same_root {
            r#""outcome":"consistent""#
        } else {
            r#""outcome":"divergent""#
        }));
    }
}

#[test]
fn tracked_diff_pages_two_disjoint_full_queues_and_rejects_a_malformed_tail() {
    use biolab_core::queue::MAX_JOBS;
    use std::fmt::Write as _;
    let mut pair = String::new();
    for shift in [0, MAX_JOBS] {
        if shift > 0 {
            pair.push_str("===\n");
        }
        pair.push_str(&tracked_header(0));
        for n in 1..=MAX_JOBS {
            writeln!(pair, "{}\tk-{n}\tx\tqueued\t0", shift + n).unwrap();
        }
        pair.push_str("---\n");
    }
    let read = |offset: &str, bytes: &[u8]| run(&["describe-recovery-diff", "1", offset], bytes);
    for (offset, expected, next) in [(0, 256, "256"), (9984, 256, "10240"), (19968, 32, "null")] {
        let result = read(&offset.to_string(), pair.as_bytes());
        assert!(result.status.success());
        assert!(result.stdout.len() <= 65_536);
        let text = String::from_utf8(result.stdout).unwrap();
        assert!(text.contains(&format!(
            r#""total":20000,"offset":{offset},"next_offset":{next}"#
        )));
        assert_eq!(text.matches(r#""job_id":"#).count(), expected);
        for id in (offset + 1)..=(offset + expected) {
            let category = if id <= MAX_JOBS { "missing" } else { "added" };
            assert!(text.contains(&format!(r#""job_id":{id},"fields":["{category}"]"#)));
        }
    }
    let result = read("0", pair.trim_end().as_bytes());
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
}
