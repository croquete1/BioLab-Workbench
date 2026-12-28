//! Duas capturas completas podem terminar no mesmo estado por caminhos diferentes.
use super::{
    failed, full, history, run, series, tracked_header, TemporaryRoot, MAX_JOBS, MAX_JOB_ID,
};
use std::fmt::Write as _;
use std::fs;

const CMD: &str = "review-recovery-chain";

fn compare(left: &str, right: &str, offset: Option<&str>, code: i32) -> String {
    let dir = TemporaryRoot::new();
    let reference = dir.0.join("referência privada.tsv");
    let evidence = dir.0.join("prova privada.tsv");
    fs::write(&reference, left).unwrap();
    fs::write(&evidence, right).unwrap();
    let mut args = vec![
        CMD,
        "1",
        "--input",
        evidence.to_str().unwrap(),
        "--since",
        reference.to_str().unwrap(),
    ];
    args.extend(offset);
    let response = run(&args, b"");
    assert_eq!(
        response.status.code(),
        Some(code),
        "{}",
        String::from_utf8_lossy(&response.stderr)
            .chars()
            .take(200)
            .collect::<String>()
    );
    assert_eq!(fs::read(&reference).unwrap(), left.as_bytes());
    assert_eq!(fs::read(&evidence).unwrap(), right.as_bytes());
    assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 2);
    let text = if code == 0 {
        assert!(response.stderr.is_empty());
        assert!(response.stdout.len() <= 65536);
        let text = String::from_utf8(response.stdout).unwrap();
        assert!(text.contains(r#""scope":"tracked_history_chain""#));
        for key in [
            "live_queue_checked",
            "areas_inspected",
            "chronology_verified",
            "processes_confirmed_empty",
            "recovery_authorized",
            "cleanup_authorized",
            "execution_authorized",
        ] {
            assert!(text.contains(&format!(r#""{key}":false"#)));
        }
        text
    } else {
        assert!(response.stdout.is_empty());
        String::from_utf8(response.stderr).unwrap()
    };
    for secret in [
        "private-",
        "privada.tsv",
        "attempt-1-",
        "storage\t",
        "90000012345678",
    ] {
        assert!(!text.contains(secret));
    }
    text
}

#[test]
fn equal_final_snapshots_do_not_conceal_reordered_cancellations() {
    let [_, a, c, _] = series();
    let b = a.replace("interrupted\t1", "cancelled\t1");
    let d = a.replace("interrupted", "cancelled");
    let left = history(&a, &[("cancel\t1/1", &b), ("cancel\t3/2", &d)]);
    let right = history(&a, &[("cancel\t3/2", &c), ("cancel\t1/1", &d)]);
    let reply = compare(&left, &right, None, 0);
    assert!(reply.contains(r#""outcome":"different_decision""#));
    assert!(reply.contains(r#""last_snapshot":"unchanged""#));
    assert!(reply.contains(r#""common_steps":0,"first_difference":1"#));
    assert!(reply.contains(r#""changed_attempts":2"#));
    assert!(reply.contains(r#""job_id":1,"attempt":1"#));
    assert!(reply.contains(r#""job_id":3,"attempt":2"#));
    let one = history(&a, &[("cancel\t1/1\t3/2", &d)]);
    let reordered = history(&a, &[("cancel\t3/2\t1/1", &d)]);
    let reply = compare(&one, &reordered, None, 0);
    assert!(reply.contains(r#""outcome":"different_decision""#));
    assert!(reply.contains(r#""changed_attempts":0"#));
}

#[test]
fn an_exact_extension_and_its_reverse_keep_interruption_cancellation_and_release_steps() {
    let [a, b, _, _] = series();
    let first = history(&a, &[]);
    let prefix = history(&a, &[("interrupt", &b)]);
    let complete = full();
    let report = compare(&first, &complete, None, 0);
    assert!(report.contains(r#""outcome":"extended""#));
    assert!(report.contains(
        r#""reference_steps":0,"evidence_steps":3,"common_steps":0,"first_difference":1"#
    ));
    assert!(report.contains(r#""changed_attempts":2"#));
    assert!(report
        .contains(r#""state":"queued","interrupted_at":1,"cancelled_at":null,"released_at":3"#));
    assert!(report
        .contains(r#""state":"cancelled","interrupted_at":null,"cancelled_at":2,"released_at":3"#));
    let reverse = compare(&complete, &prefix, Some("0"), 0);
    assert!(reverse.contains(r#""outcome":"shorter""#));
    assert!(reverse.contains(r#""common_steps":1,"first_difference":2"#));
    let same = compare(&complete, &complete, None, 0);
    assert!(same.contains(r#""outcome":"identical""#));
    assert!(same.contains(r#""common_steps":3,"first_difference":null"#));
    assert!(same.contains(r#""changed_attempts":0"#));
    assert!(same.contains(r#""changes":[]"#));
    compare(&complete, &complete, Some("1"), 2);
}

#[test]
fn the_complete_original_bytes_matter_even_when_step_counts_and_jobs_match() {
    let source = full();
    let changed = |id| {
        source.replace(
            &format!("storage\t8\t1\t8\t2\t8\t{id}\n"),
            "storage\t8\t1\t8\t2\t8\t90000012345678\n",
        )
    };
    let same_end = compare(&source, &changed(12), None, 0);
    assert!(same_end.contains(r#""outcome":"different_snapshot""#));
    assert!(same_end.contains(r#""last_snapshot":"unchanged""#));
    assert!(same_end.contains(r#""common_steps":1,"first_difference":2"#));
    assert!(same_end.contains(r#""changed_attempts":0"#));
    let initial = compare(&source, &changed(10), None, 0);
    assert!(initial.contains(r#""outcome":"different_initial""#));
    assert!(initial.contains(r#""common_steps":null,"first_difference":0"#));
    assert!(initial.contains(r#""changed_attempts":null"#));
    assert!(initial.contains(r#""changes":[]"#));
    let last = compare(&source, &changed(13), None, 0);
    assert!(last.contains(r#""outcome":"different_snapshot""#));
    assert!(last.contains(r#""last_snapshot":"same_contents_new_identity""#));
    assert!(last.contains(r#""common_steps":2,"first_difference":3"#));
    let other_queue = source.replace("8\t1\t8\t2\t8\t", "8\t1\t8\t3\t8\t");
    assert_ne!(other_queue, source);
    compare(&source, &other_queue, None, 3);
    let other_root = source.replace("\t7\t8\t", "\t7\t18\t");
    assert_ne!(other_root, source);
    compare(&other_root, &source, None, 3);
}

#[test]
fn a_chain_review_requires_two_complete_files_and_never_opens_a_destination() {
    let dir = TemporaryRoot::new();
    let input = dir.0.join("source.tsv");
    let destination = dir.0.join("result.json");
    let file = input.to_str().unwrap();
    let out = destination.to_str().unwrap();
    let source = full();
    fs::write(&input, &source).unwrap();
    for args in [
        &["--since", file][..],
        &["--input", file],
        &["--input", file, "--since", file, "01"],
        &["--input", file, "--since", file, "--html"],
        &["--input", file, "--since", file, "0", "0"],
        &["--input", file, "--since", out],
        &["--input", file, "--output", out, "--since", file],
        &["--input", file, "--input", file, "--since", file],
    ] {
        failed(&[&[CMD, "1"][..], args].concat(), source.as_bytes(), 2);
    }
    assert!(!destination.exists());
    assert_eq!(fs::read(&input).unwrap(), source.as_bytes());
    for bad in [
        source.trim_end().to_owned(),
        source.replace("history\t1\t3", "history\t1\t2"),
        source.replace("cancel\t3/2", "cancel\t3/1001"),
        source.replace("finish/3/2", "finish/3/2\tfinish/3/2"),
    ] {
        compare(&source, &bad, Some("0"), 2);
        compare(&bad, &source, Some("0"), 2);
    }
}

#[test]
fn ten_thousand_attempts_are_paginated_only_after_both_histories_are_verified() {
    let mut before = tracked_header(MAX_JOBS);
    let mut bindings = String::from("---\n");
    for i in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - i) as u64;
        writeln!(before, "{id}\tprivate-{i}\tx\trunning\t1000").unwrap();
        writeln!(
            bindings,
            "{id}\t1000\tattempt-1-2-{i:x}\t7\t{}\t7\t{}\t12",
            10 + 2 * i,
            11 + 2 * i
        )
        .unwrap();
    }
    before.push_str(&bindings);
    let after = before.replace("running", "interrupted");
    let reference = history(&before, &[]);
    let evidence = history(&before, &[("interrupt", &after)]);
    let first = compare(&reference, &evidence, None, 0);
    assert_eq!(first.matches(r#""job_id":"#).count(), 128);
    assert!(first.contains(r#""changed_attempts":10000,"offset":0,"next_offset":128"#));
    assert!(!first.contains(&MAX_JOB_ID.to_string()));
    let last = compare(&reference, &evidence, Some("9984"), 0);
    assert_eq!(last.matches(r#""job_id":"#).count(), 16);
    assert!(last.contains(r#""offset":9984,"next_offset":null"#));
    assert!(last.contains(&format!(r#""job_id":{MAX_JOB_ID},"attempt":1000"#)));
    compare(&reference, evidence.trim_end(), None, 2);
    compare(&reference, &evidence, Some("10001"), 2);
}
