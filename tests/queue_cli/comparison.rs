//! Uma projeção compatível é um diagnóstico sobre as pontas, nunca um recibo.
#[path = "inspection.rs"]
mod inspection;

use super::{document, failed, full, history, run, series, tracked_header, TemporaryRoot};
use biolab_core::queue::history::{Capture, ComparisonKind, HistoryError, RecoveryHistory};
use biolab_core::queue::{Queue, MAX_JOBS};
use biolab_core::recovery_view::MAX_HTML_BYTES;
use biolab_core::workspace::{OutputPlan, Quota};
use std::fmt::Write as _;
use std::fs;

const CMD: &str = "compare-recovery-history";

fn single(index: usize, snapshot: &str) -> String {
    format!(
        "biolab-recovery-history\t1\t0\n{}",
        document(index, snapshot)
    )
}

fn checked(args: &[&str], input: &[u8]) -> String {
    let result = run(args, input);
    assert_eq!(result.status.code(), Some(0), "{:?}", result.stderr);
    assert!(result.stderr.is_empty());
    let reply = String::from_utf8(result.stdout).unwrap();
    assert!(reply.ends_with('\n'));
    for word in ["private-", "attempt-", "altered-value", "storage\t"] {
        assert!(!reply.contains(word));
    }
    if reply.starts_with('{') {
        assert!(reply.len() <= 65536);
        assert!(reply.contains(r#""endpoints_only":true"#));
        assert!(reply.contains(r#""execution_authorized":false"#));
    }
    reply
}

#[test]
fn two_job_comparisons_follow_the_full_state_and_binding_table() {
    // Com uma tentativa positiva fixa, os três estados terminais admitem
    // presença e ausência da associação. Enumerar sem usar a projeção do núcleo.
    type Row = (&'static str, bool);
    type Pair = [Row; 2];
    const RUNNING: Row = ("running", true);
    const INTERRUPTED: Row = ("interrupted", true);
    const CANCELLED: Row = ("cancelled", true);
    const QUEUED: Row = ("queued", false);
    const OPTIONS: [Row; 9] = [
        QUEUED,
        RUNNING,
        INTERRUPTED,
        CANCELLED,
        ("succeeded", true),
        ("failed", true),
        ("succeeded", false),
        ("failed", false),
        ("cancelled", false),
    ];

    fn capture(rows: Pair, index: usize) -> RecoveryHistory {
        let mut body = tracked_header(rows.iter().filter(|(_, area)| *area).count());
        let mut bindings = String::from("---\n");
        for (i, (state, area)) in rows.into_iter().enumerate() {
            let id = i * 2 + 1;
            let attempt = i + 1;
            writeln!(body, "{id}\tprivate-{id}\tx\t{state}\t{attempt}").unwrap();
            if area {
                writeln!(
                    bindings,
                    "{id}\t{attempt}\tattempt-1-2-{id}\t7\t{}\t7\t{}\t12",
                    10 + 2 * i,
                    11 + 2 * i
                )
                .unwrap();
            }
        }
        RecoveryHistory::parse(single(index, &(body + &bindings)).as_bytes()).unwrap()
    }

    fn expected(before: Pair, after: Pair, replaced: bool) -> ComparisonKind {
        use ComparisonKind::*;
        match (before == after, replaced) {
            (true, false) => return Unchanged,
            (true, true) => return SameContentsNewIdentity,
            (false, false) => return SameIdentityNewContents,
            _ => (),
        }
        if before.map(|row| if row == RUNNING { INTERRUPTED } else { row }) == after {
            return CompatibleInterruption;
        }
        let changed = || before.into_iter().zip(after).filter(|(a, b)| a != b);
        if !before.contains(&RUNNING) && changed().all(|pair| pair == (INTERRUPTED, CANCELLED)) {
            return CompatibleCancellation;
        }
        if changed().all(|(a, b)| {
            (a, b) == (INTERRUPTED, QUEUED)
                || (matches!(a.0, "succeeded" | "failed" | "cancelled") && a.1 && b == (a.0, false))
        }) {
            return CompatibleReconciliation;
        }
        OtherChanges
    }

    let mut cases = Vec::new();
    for a in OPTIONS {
        for b in OPTIONS {
            let rows = [a, b];
            cases.push((rows, capture(rows, 0), capture(rows, 1)));
        }
    }
    for (before, left, _) in &cases {
        for (after, same, other) in &cases {
            for (replaced, right) in [(false, same), (true, other)] {
                let report = left.compare_last(right).unwrap();
                assert_eq!(
                    report.kind,
                    expected(*before, *after, replaced),
                    "{before:?} -> {after:?}, replaced={replaced}"
                );
                let ids = report.changes.iter().map(|row| row.job_id);
                let changed = [1, 3]
                    .into_iter()
                    .zip(before.iter().zip(after))
                    .filter_map(|(id, (a, b))| (a != b).then_some(id));
                assert!(ids.eq(changed), "{before:?} -> {after:?}");
            }
        }
    }
}

#[test]
fn classifies_only_complete_single_steps_and_never_promotes_a_partial_match() {
    let root = TemporaryRoot::new();
    let file = root.0.join("depois.tsv");
    let args = [CMD, "1", "--against", file.to_str().unwrap()];
    let [a, b, c, d] = series();
    let altered = b.replace("other\tx", "altered-value\tprivate-adapter");
    let renamed = d.replace("attempt-3-2-3", "attempt-3-2-4");
    for (left, right, kind, count) in [
        (single(0, &a), single(0, &a), "unchanged", 0),
        (
            single(0, &a),
            single(1, &a),
            "same_contents_new_identity",
            0,
        ),
        (
            single(0, &a),
            single(0, &b),
            "same_identity_new_contents",
            1,
        ),
        (single(0, &a), single(1, &b), "compatible_interruption", 1),
        (single(0, &b), single(1, &c), "compatible_cancellation", 1),
        (single(0, &c), full(), "compatible_reconciliation", 2),
        (single(0, &a), full(), "other_changes", 2),
        (single(0, &a), single(1, &altered), "other_changes", 2),
        (single(0, &c), single(1, &renamed), "other_changes", 3),
        (single(1, &c), single(0, &b), "other_changes", 1),
    ] {
        fs::write(&file, &right).unwrap();
        let reply = checked(&args, left.as_bytes());
        assert!(reply.contains(&format!(r#""outcome":"{kind}""#)), "{reply}");
        assert!(reply.contains(r#""compared_with_current":false"#));
        assert_eq!(reply.matches(r#""job_id":"#).count(), count);
        assert_eq!(fs::read(&file).unwrap(), right.as_bytes());
        if right.ends_with(&altered) {
            assert!(reply.contains(r#""fields":["key","adapter"]"#));
        }
    }
}

#[test]
fn context_changes_and_either_invalid_chain_block_all_report_output() {
    let root = TemporaryRoot::new();
    let file = root.0.join("mais recente.tsv");
    let destination = root.0.join("diferenças.html");
    let path = file.to_str().unwrap();
    let out = destination.to_str().unwrap();
    let args = [CMD, "1", "--output", out, "--against", path, "--html"];
    let valid = full();
    for changed in [
        valid.replace("storage\t8\t1", "storage\t8\t31"),
        valid.replace("8\t2\t8\t1", "8\t33\t8\t1"),
        valid.replace("\t7\t8\t", "\t7\t88\t"),
        valid.replacen("private-one", "altered-value", 1),
    ] {
        assert_ne!(changed, valid);
        fs::write(&file, &changed).unwrap();
        failed(&args, valid.as_bytes(), 3);
        fs::write(&file, &valid).unwrap();
        failed(&args, changed.as_bytes(), 3);
        assert!(!destination.exists());
    }
    fs::write(&file, valid.trim_end()).unwrap();
    failed(&args, valid.as_bytes(), 2);
    assert!(!destination.exists());
    fs::write(&file, &valid).unwrap();
    for extra in [
        vec!["--against"],
        vec!["--against", "--html"],
        vec!["--against", path, "--html", "1"],
        vec!["--against", path, "1", "--html"],
        vec!["--against", path, "00"],
        vec!["--against", path, "--against", path],
        vec!["--input", path, "--input", path, "--against", path],
        vec!["--output", out, "--against", path],
    ] {
        let options = [&[CMD, "1"][..], &extra].concat();
        failed(&options, valid.as_bytes(), 2);
        assert!(!destination.exists());
    }
    let html = checked(&[CMD, "1", "--against", path, "--html"], valid.as_bytes());
    assert!(html.contains("todos os registos coincidem"));
    assert!(!html.contains("<b>Tarefa "));
    checked(&args, valid.as_bytes());
    assert_eq!(fs::read(&destination).unwrap(), html.as_bytes());
    failed(&args, valid.as_bytes(), 3);
    assert_eq!(fs::read(&destination).unwrap(), html.as_bytes());
}

#[test]
fn live_comparison_takes_the_existing_lock_without_interrupting_a_running_job() {
    let root = TemporaryRoot::new();
    let file = root.0.join("fila");
    let lock = root.0.join("fila.lock");
    let areas = root.0.join("áreas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&file, &areas).unwrap();
    queue.submit("private-one", "private-adapter").unwrap();
    let job = queue.get(1).unwrap().clone();
    let plan = OutputPlan::new(
        &[],
        Quota {
            max_files: 0,
            max_total_bytes: 0,
            max_entries: 1,
        },
    )
    .unwrap();
    let _guard = queue.start_custodied(&job, &areas, plan).unwrap();
    drop(queue);
    let initial = Capture::Begin.from_path(&file, &areas).unwrap();
    let archived = RecoveryHistory::parse(initial.as_bytes()).unwrap();
    let before = fs::read(&file).unwrap();
    let args = [CMD, "1", file.to_str().unwrap(), areas.to_str().unwrap()];
    let report = checked(&args, initial.as_bytes());
    assert!(report.contains(r#""outcome":"unchanged""#));
    assert!(report.contains(r#""compared_with_current":true"#));
    assert_eq!(fs::read(&file).unwrap(), before);
    let open = Queue::open_tracked(&file).unwrap();
    failed(&args, initial.as_bytes(), 2);
    drop(open);
    let comparison = archived.compare_current(&file, &areas).unwrap();
    assert_eq!(comparison.kind, ComparisonKind::CompatibleInterruption);
    assert_eq!(comparison.changes.len(), 1);
    let visible = fs::read(&file).unwrap();
    let html = checked(&[&args[..], &["--html"]].concat(), initial.as_bytes());
    assert!(html.contains("fila lida nesta comparação"));
    assert!(html.contains("interrupção de todas"));
    assert!(!html.contains(file.to_str().unwrap()));
    assert_eq!(
        archived.compare_current(&file, &root.0),
        Err(HistoryError::DifferentContext)
    );
    let old = root.0.join("anterior.lock");
    fs::rename(&lock, &old).unwrap();
    failed(&args, initial.as_bytes(), 2);
    assert!(!lock.exists());
    fs::copy(&old, &lock).unwrap();
    assert_eq!(
        archived.compare_current(&file, &areas),
        Err(HistoryError::DifferentContext)
    );
    failed(&args, initial.as_bytes(), 3);
    assert_eq!(fs::read(&file).unwrap(), visible);
    assert_eq!(fs::read_dir(&areas).unwrap().count(), 1);
}

#[test]
fn compares_twenty_thousand_disjoint_ids_without_truncating_the_html_or_json() {
    let root = TemporaryRoot::new();
    let file = root.0.join("outra.tsv");
    let args = [CMD, "1", "--against", file.to_str().unwrap()];
    let mut left = tracked_header(0);
    let mut right = tracked_header(0);
    for id in 1..=MAX_JOBS * 2 {
        let target = if id % 2 == 1 { &mut left } else { &mut right };
        writeln!(target, "{id}\tprivate-{id}\tx\tqueued\t0").unwrap();
    }
    left.push_str("---\n");
    right.push_str("---\n");
    let archive = history(&left, &[]);
    fs::write(&file, single(1, &right)).unwrap();
    let page = |offset: &str| checked(&[&args[..], &[offset]].concat(), archive.as_bytes());
    for (offset, start, count, next) in [
        ("0", 1, 128, "128"),
        ("128", 129, 128, "256"),
        ("19968", 19969, 32, "null"),
        ("20000", 20001, 0, "null"),
    ] {
        let reply = page(offset);
        assert!(reply.contains(r#""outcome":"other_changes""#));
        assert!(reply.contains(r#""total":20000"#));
        assert!(reply.contains(&format!(r#""next_offset":{next},"#)));
        assert_eq!(reply.matches(r#""job_id":"#).count(), count);
        for id in start..start + count {
            let field = if id % 2 == 1 { "missing" } else { "added" };
            let row = reply
                .split(&format!(r#""job_id":{id},"#))
                .nth(1)
                .unwrap()
                .split(']')
                .next()
                .unwrap();
            assert!(row.contains(&format!(r#""fields":["{field}""#)));
            assert!(row.contains(if id % 2 == 1 {
                r#""after":null"#
            } else {
                r#""before":null"#
            }));
        }
    }
    failed(&[&args[..], &["20001"]].concat(), archive.as_bytes(), 2);
    let html = page("--html");
    assert!(html.len() <= MAX_HTML_BYTES);
    assert_eq!(html.matches("<b>Tarefa ").count(), MAX_JOBS * 2);
    assert_eq!(html.matches("Tarefa nova").count(), MAX_JOBS);
    assert_eq!(html.matches("Tarefa ausente").count(), MAX_JOBS);
    assert!(html.contains("<b>Tarefa 20000</b>"));
}

#[test]
fn checks_the_last_attempt_before_classifying_a_first_page_of_interruptions() {
    let root = TemporaryRoot::new();
    let file = root.0.join("depois.tsv");
    let args = [CMD, "1", "--against", file.to_str().unwrap()];
    let mut before = tracked_header(MAX_JOBS);
    let mut bindings = String::from("---\n");
    for n in 1..=MAX_JOBS {
        writeln!(before, "{n}\tprivate-{n}\tx\trunning\t1").unwrap();
        writeln!(
            bindings,
            "{n}\t1\tattempt-1-2-{n:x}\t7\t{}\t7\t{}\t12",
            n * 2 + 10,
            n * 2 + 11
        )
        .unwrap();
    }
    before.push_str(&bindings);
    let after = before.replace("\trunning\t", "\tinterrupted\t");
    let first = single(0, &before);
    fs::write(&file, single(1, &after)).unwrap();
    let reply = checked(&args, first.as_bytes());
    assert!(reply.contains(r#""outcome":"compatible_interruption""#));
    assert!(reply.contains(r#""next_offset":128"#));
    for partial in [
        after.replace("private-10000\tx", "altered-value\tprivate-adapter"),
        after.replace("private-10000\tx\tinterrupted", "private-10000\tx\trunning"),
        after.replace("attempt-1-2-2710", "attempt-1-3-2710"),
    ] {
        assert_ne!(after, partial);
        fs::write(&file, single(1, &partial)).unwrap();
        let reply = checked(&args, first.as_bytes());
        assert!(reply.contains(r#""outcome":"other_changes""#));
        assert!(!reply.contains(r#""job_id":10000"#));
    }
}
