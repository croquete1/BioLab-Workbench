//! Fotografias declaradas, sem criar 10 000 pastas nem iniciar tarefas.
#[path = "chain.rs"]
mod chain;
#[path = "comparison.rs"]
mod comparison;

use super::{run, tracked_header, TemporaryRoot};
use biolab_core::queue::history::{
    HistoryError, RecoveryHistory, MAX_HISTORY_BYTES, MAX_HISTORY_STEPS,
};
use biolab_core::queue::{ChangedField, State, MAX_JOBS, MAX_JOB_ID};
use biolab_core::recovery_view::{history_html, Source, MAX_HTML_BYTES};
use std::fmt::Write as _;
use std::fs;

fn document(index: usize, queue: &str) -> String {
    format!("storage\t8\t1\t8\t2\t8\t{}\n{queue}", index + 10)
}

fn history(first: &str, steps: &[(&str, &str)]) -> String {
    let mut text = format!(
        "biolab-recovery-history\t1\t{}\n{}",
        steps.len(),
        document(0, first)
    );
    for (index, (decision, body)) in steps.iter().enumerate() {
        write!(text, "===\t{decision}\n{}", document(index + 1, body)).unwrap();
    }
    text
}

fn series() -> [String; 4] {
    let initial = format!(
        "{}1\tprivate-one\tprivate-adapter\trunning\t1\n\
        3\ttwo\tx\tinterrupted\t2\n5\tthree\tx\tfailed\t1\n9\tother\tx\tqueued\t0\n---\n\
        1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n\
        3\t2\tattempt-2-2-3\t7\t11\t7\t12\t13\n\
        5\t1\tattempt-3-2-3\t7\t13\t7\t14\t14\n",
        tracked_header(3)
    );
    let interrupted = initial.replace("\trunning\t", "\tinterrupted\t");
    let cancelled = interrupted.replace("\tinterrupted\t2", "\tcancelled\t2");
    let released = cancelled
        .replace("\tinterrupted\t1", "\tqueued\t1")
        .replace("\t8\t3\n", "\t8\t1\n")
        .replace("1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n", "")
        .replace("3\t2\tattempt-2-2-3\t7\t11\t7\t12\t13\n", "");
    [initial, interrupted, cancelled, released]
}

fn full() -> String {
    let [a, b, c, d] = series();
    history(
        &a,
        &[
            ("interrupt", &b),
            ("cancel\t3/2", &c),
            ("reconcile\tfinish/3/2\tretry/1/1", &d),
        ],
    )
}

fn failed(args: &[&str], raw: &[u8], code: i32) -> String {
    let result = run(args, raw);
    assert_eq!(result.status.code(), Some(code));
    assert!(result.stdout.is_empty());
    let error = String::from_utf8(result.stderr).unwrap();
    for field in [
        "private-one",
        "private-adapter",
        "attempt-1-2-3",
        "altered-value",
    ] {
        assert!(!error.contains(field));
    }
    error
}

#[test]
fn command_line_captures_the_live_queue_without_triggering_a_reopening_or_discard() {
    use biolab_core::queue::{ProcessCleanup, Queue, TrackedSnapshot};
    use biolab_core::workspace::{OutputPlan, Quota};
    let root = TemporaryRoot::new();
    let path = root.0.join("fila de teste");
    let areas = root.0.join("áreas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue
        .submit_batch(&[
            ("private-a", "private-adapter"),
            ("private-b", "private-adapter"),
            ("private-c", "private-adapter"),
        ])
        .unwrap();
    let quota = Quota {
        max_files: 1,
        max_total_bytes: 3,
        max_entries: 2,
    };
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), OutputPlan::new(&["item"], quota).unwrap()))
        .collect();
    let mut owners = queue.start_custodied_batch(&areas, requests).unwrap();
    let [a, b, c] = owners.as_mut_slice() else {
        unreachable!()
    };
    let original = queue.inspect_areas(&areas).unwrap();
    let folders = original
        .areas
        .iter()
        .map(|area| areas.join(&area.name))
        .collect::<Vec<_>>();
    c.write_output(&queue, "item", b"old").unwrap();
    let location = [path.to_str().unwrap(), areas.to_str().unwrap()];
    let capture = |args: &[&str], previous: &[u8]| {
        let options = [&["capture-recovery-history", "1"][..], &location, args].concat();
        let before = fs::read(&path).unwrap();
        let result = run(&options, previous);
        assert!(result.status.success(), "{:?}", result.stderr);
        assert!(result.stderr.is_empty());
        assert_eq!(fs::read(&path).unwrap(), before);
        assert!(result.stdout.ends_with(b"\n"));
        assert!(!result.stdout.contains(&b'\r'));
        result.stdout
    };
    drop(queue);
    let initial = capture(&["begin"], b"");
    let summary = run(&["check-tracked-history", "1"], &initial);
    assert!(String::from_utf8(summary.stdout)
        .unwrap()
        .contains(r#""outcome":"baseline""#));
    assert!(TrackedSnapshot::parse(&fs::read(&path).unwrap())
        .unwrap()
        .jobs()
        .iter()
        .all(|job| job.state == State::Running));
    drop(Queue::open_tracked(&path).unwrap());
    let interrupted = capture(&["interrupt"], &initial);
    let mut queue = Queue::open_tracked(&path).unwrap();
    let observed = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
    queue.cancel_reviewed(&observed, &[2]).unwrap();
    drop(queue);
    let cancelled = capture(&["cancel", "2/1"], &interrupted);
    let mut queue = Queue::open_tracked(&path).unwrap();
    let empty = ProcessCleanup::ConfirmedEmpty;
    queue
        .reconcile_custodied(
            vec![(a.recovery(&queue).unwrap(), empty)],
            vec![(b.terminal(&queue).unwrap(), empty)],
        )
        .unwrap();
    drop(queue);
    let final_capture = capture(&["reconcile", "retry/1/1", "finish/2/1"], &cancelled);
    let before = fs::read(&path).unwrap();
    fs::create_dir(&folders[0]).unwrap();
    fs::write(folders[0].join("item"), b"new").unwrap();
    let details = [&["describe-recovery-history", "1"][..], &location].concat();
    let view = [&["review-recovery-history", "1"][..], &location].concat();
    failed(&details, &cancelled, 3);
    failed(&view, &cancelled, 3);
    failed(&[&details[..], &["4"]].concat(), &final_capture, 2);
    for args in [details, view] {
        let result = run(&args, &final_capture);
        assert!(result.status.success());
        assert!(result.stderr.is_empty());
        let report = String::from_utf8(result.stdout).unwrap();
        for field in [
            "private-",
            "attempt-",
            "storage\t",
            location[0],
            location[1],
        ] {
            assert!(!report.contains(field));
        }
        if args[0] == "describe-recovery-history" {
            assert!(report.contains(r#""former_names_seen":1,"other_unassigned":0"#));
            assert!(report.contains(r#""released_at":3,"observation":"former_name_seen""#));
            assert!(
                report.contains(r#""released_at":null,"observation":"metadata_match_unverified""#)
            );
        } else {
            assert!(report.contains("Nome antigo presente"));
            assert!(report.contains("Posse por verificar"));
            assert!(report.contains("Mostrar só os casos a conferir (1)"));
        }
    }
    assert_eq!(fs::read(&path).unwrap(), before);
    assert_eq!(fs::read(folders[0].join("item")).unwrap(), b"new");
    assert_eq!(fs::read(folders[2].join("item")).unwrap(), b"old");
}

#[test]
fn cli_file_mode_preserves_inputs_and_writes_only_new_complete_outputs() {
    use biolab_core::queue::Queue;
    use biolab_core::workspace::{OutputPlan, Quota};
    let root = TemporaryRoot::new();
    let path = root.0.join("fila");
    let areas = root.0.join("áreas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue.submit("private-one", "private-adapter").unwrap();
    let job = queue.get(1).unwrap().clone();
    let _guard = queue
        .start_custodied(
            &job,
            &areas,
            OutputPlan::new(
                &[],
                Quota {
                    max_total_bytes: 0,
                    max_files: 0,
                    max_entries: 1,
                },
            )
            .unwrap(),
        )
        .unwrap();
    drop(queue);
    let initial = root.0.join("início.tsv");
    let next = root.0.join("passo 1.tsv");
    let html = root.0.join("relatório.html");
    let json = root.0.join("informação.json");
    let a = initial.to_str().unwrap();
    let b = next.to_str().unwrap();
    let folder = areas.to_str().unwrap();
    let file = path.to_str().unwrap();
    let save = |args: &[&str]| {
        let result = run(args, b"");
        assert_eq!(result.status.code(), Some(0), "{:?}", result.stderr);
        let receipt = String::from_utf8(result.stdout).unwrap();
        assert!(receipt.contains("guardado e conferido"));
        assert!(!receipt.contains("private") && !receipt.contains(file));
        assert!(result.stderr.is_empty());
    };
    let begin = [
        "capture-recovery-history",
        "1",
        "--output",
        a,
        file,
        folder,
        "begin",
    ];
    save(&begin);
    let start = fs::read(&initial).unwrap();
    assert_eq!(
        start,
        run(
            &["capture-recovery-history", "1", file, folder, "begin"],
            b""
        )
        .stdout
    );
    failed(&begin, b"", 3);
    drop(Queue::open_tracked(&path).unwrap());
    let visible = fs::read(&path).unwrap();
    save(&[
        "capture-recovery-history",
        "1",
        "--input",
        a,
        "--output",
        b,
        file,
        folder,
        "interrupt",
    ]);
    let second = fs::read(&next).unwrap();
    assert_eq!(
        second,
        run(
            &["capture-recovery-history", "1", file, folder, "interrupt"],
            &start
        )
        .stdout
    );
    let report = [
        "review-recovery-history",
        "1",
        "--input",
        b,
        "--output",
        html.to_str().unwrap(),
        file,
        folder,
    ];
    save(&report);
    failed(&report, b"", 3);
    assert_eq!(
        fs::read(&html).unwrap(),
        run(&["review-recovery-history", "1", file, folder], &second).stdout
    );
    save(&[
        "describe-recovery-history",
        "1",
        "--output",
        json.to_str().unwrap(),
        "--input",
        b,
        "--archive",
    ]);
    assert_eq!(
        fs::read(&json).unwrap(),
        run(&["describe-recovery-history", "1", "--archive"], &second).stdout
    );
    failed(
        &[
            "check-tracked-history",
            "1",
            "--input",
            b,
            "--output",
            html.to_str().unwrap(),
        ],
        b"",
        2,
    );
    failed(
        &["check-tracked-history", "1", "--input", a, "--input", b],
        b"",
        2,
    );
    failed(
        &[
            "capture-recovery-history",
            "1",
            "--input",
            a,
            file,
            folder,
            "begin",
        ],
        b"",
        2,
    );
    failed(
        &[
            "record-recovery",
            "1",
            "--output",
            b,
            file,
            folder,
            "cancel",
            "1/1",
        ],
        b"CANCELAR 1\n",
        2,
    );
    assert_eq!(fs::read(initial).unwrap(), start);
    assert_eq!(fs::read(next).unwrap(), second);
    assert_eq!(fs::read(&path).unwrap(), visible);
    assert_eq!(fs::read_dir(root.0.as_path()).unwrap().count(), 7);
}

#[test]
fn invalid_options_and_overlong_archives_produce_no_partial_output_or_files() {
    let root = TemporaryRoot::new();
    let absent = root.0.join("queue");
    let path = absent.to_str().unwrap();
    for args in [
        vec!["check-tracked-history", "2"],
        vec!["check-tracked-history", "1", "extra"],
        vec![
            "capture-recovery-history",
            "1",
            path,
            path,
            "begin",
            "extra",
        ],
        vec![
            "capture-recovery-history",
            "1",
            path,
            path,
            "interrupt",
            "1/1",
        ],
        vec!["capture-recovery-history", "1", path, path, "resume", "1/1"],
        vec![
            "capture-recovery-history",
            "1",
            path,
            path,
            "cancel",
            "1/1\t3/2",
        ],
        vec![
            "capture-recovery-history",
            "1",
            path,
            path,
            "reconcile",
            "retry/1/1\n",
        ],
        vec!["describe-recovery-history", "1", "--archive", "01"],
        vec!["describe-recovery-history", "1", "--archive", "4"],
        vec!["describe-recovery-history", "1", "--archive", "0", "0"],
        vec!["review-recovery-history", "1", path],
        vec!["review-recovery-history", "1", "", path],
    ] {
        failed(&args, full().as_bytes(), 2);
    }
    failed(
        &["check-tracked-history", "1"],
        &vec![b'a'; MAX_HISTORY_BYTES + 1],
        2,
    );
    assert!(fs::read_dir(root.0.as_path()).unwrap().next().is_none());
}

#[test]
fn archive_only_reports_show_each_step_without_consulting_or_disclosing_storage() {
    let text = full();
    let result = run(&["check-tracked-history", "1"], text.as_bytes());
    assert!(result.status.success());
    let json = String::from_utf8(result.stdout).unwrap();
    for expected in [
        r#""outcome":"consistent""#,
        r#""initial_areas":3,"remaining_areas":1"#,
        r#""step":1,"interrupted":1"#,
        r#""step":2,"interrupted":0,"cancelled":1"#,
        r#""requeued":1,"terminal_released":1"#,
        r#""local":null"#,
        r#""processes_confirmed_empty":false"#,
        r#""ownership_verified":false"#,
        r#""recovery_authorized":false"#,
        r#""cleanup_authorized":false"#,
    ] {
        assert!(json.contains(expected), "{json}");
    }
    assert!(!json.contains("job_id"));
    let details = run(
        &["describe-recovery-history", "1", "--archive", "1"],
        text.as_bytes(),
    );
    assert!(details.status.success());
    let rows = String::from_utf8(details.stdout).unwrap();
    assert!(rows.contains(r#""cancelled_at":2,"released_at":3,"observation":null"#));
    assert_eq!(rows.matches("\"job_id\"").count(), 2);
    let html = run(&["review-recovery-history", "1"], text.as_bytes());
    assert!(html.status.success());
    let html = String::from_utf8(html.stdout).unwrap();
    assert!(html.contains("A fila atual e as pastas não foram consultadas"));
    assert!(html.contains("Associação retirada <small>(passo 3)"));
    assert_eq!(html.matches("Sem observação local").count(), 3);
    for value in [json, rows, html] {
        for private in [
            "private-",
            "attempt-",
            "storage\t",
            "biolab-queue",
            "<script",
            "<form",
            "https://",
        ] {
            assert!(!value.contains(private));
        }
    }
}

#[test]
fn history_rejects_all_truncations_malformed_headers_and_incomplete_steps() {
    let text = full();
    for end in 0..text.len() {
        assert!(
            RecoveryHistory::parse(&text.as_bytes()[..end]).is_err(),
            "{end}"
        );
    }
    for bad in [
        text.replace("history\t1\t3", "history\t1\t03"),
        text.replace("history\t1\t3", "history\t2\t3"),
        text.replace("history\t1\t3", "history\t1\t2"),
        text.replace("history\t1\t3", "history\t1\t4"),
        text.replace("===\t", "===\n"),
        text.replace("storage\t8\t1", "storage\t8\t2"),
        text.replace("storage\t8\t1", "storage\t7\t1"),
        text.replace("storage\t8\t1", "storage\t8\t01"),
        text.replace("storage\t8\t1", "storage\t8\t18446744073709551616"),
        text.replace('\n', "\r\n"),
        format!("{text}\n"),
    ] {
        assert!(RecoveryHistory::parse(bad.as_bytes()).is_err());
    }
    let mut invalid = text.into_bytes();
    *invalid.last_mut().unwrap() = 0xff;
    failed(&["check-tracked-history", "1"], &invalid, 2);
    assert!(matches!(
        RecoveryHistory::parse(&vec![0; MAX_HISTORY_BYTES + 1]),
        Err(HistoryError::TooLarge)
    ));
}

#[test]
fn altered_intermediate_fields_are_rejected_even_when_the_final_snapshot_is_correct() {
    let [a, b, c, d] = series();
    for (from, to, job_id, field) in [
        ("other", "altered-value", 9, ChangedField::Key),
        ("other\tx", "other\ty", 9, ChangedField::Adapter),
        (
            "other\tx\tqueued",
            "other\tx\tcancelled",
            9,
            ChangedField::State,
        ),
        ("queued\t0", "queued\t1", 9, ChangedField::Attempt),
        ("attempt-1-2-3", "attempt-1-2-a", 1, ChangedField::AreaName),
        ("3\t7\t9\t", "3\t7\t19\t", 1, ChangedField::Directory),
        ("\t10\t12\n", "\t20\t12\n", 1, ChangedField::Marker),
        ("\t10\t12\n", "\t10\t13\n", 1, ChangedField::MarkerBytes),
        ("9\tother\tx\tqueued\t0\n", "", 9, ChangedField::Missing),
        (
            "---\n",
            "10\tnew\tx\tqueued\t0\n---\n",
            10,
            ChangedField::Added,
        ),
    ] {
        let changed = b.replace(from, to);
        let text = history(
            &a,
            &[
                ("interrupt", &changed),
                ("cancel\t3/2", &c),
                ("reconcile\tretry/1/1\tfinish/3/2", &d),
            ],
        );
        let expected = HistoryError::DifferentJob {
            step: 1,
            job_id,
            field,
        };
        assert_eq!(
            RecoveryHistory::parse(text.as_bytes()).err(),
            Some(expected)
        );
    }
    let bad = full().replacen("9\tother", "9\taltered-value", 1);
    let root = TemporaryRoot::new();
    let absent = root.0.join("not-present");
    let path = absent.to_str().unwrap();
    for args in [
        vec!["check-tracked-history", "1"],
        vec!["review-recovery-history", "1", path, path],
        vec!["describe-recovery-history", "1", path, path],
        vec!["capture-recovery-history", "1", path, path, "interrupt"],
    ] {
        let error = failed(&args, bad.as_bytes(), 3);
        assert!(error.contains("passo 1") && error.contains("tarefa 9"));
    }
    assert!(fs::read_dir(&root.0).unwrap().next().is_none());
}

#[test]
fn step_identity_detects_changed_parent_lock_root_and_unchanged_document() {
    let text = full();
    for row in [
        "8\t3\t8\t2\t8\t12",
        "8\t1\t8\t3\t8\t12",
        "8\t1\t8\t2\t8\t11",
    ] {
        let changed = text.replace("storage\t8\t1\t8\t2\t8\t12", &format!("storage\t{row}"));
        assert_eq!(
            RecoveryHistory::parse(changed.as_bytes()).err(),
            Some(HistoryError::DifferentStorage(2))
        );
    }
    let changed = text.replacen("\t7\t8\t3\nbiolab", "\t7\t88\t3\nbiolab", 1);
    assert_eq!(
        RecoveryHistory::parse(changed.as_bytes()).err(),
        Some(HistoryError::DifferentRoot(1))
    );
    let reused = text.replace("storage\t8\t1\t8\t2\t8\t12", "storage\t8\t1\t8\t2\t8\t10");
    assert!(RecoveryHistory::parse(reused.as_bytes()).is_ok());
}

#[test]
fn every_selected_action_requires_an_eligible_bound_attempt_and_an_exact_projection() {
    let text = full();
    for (before, after, step) in [
        ("interrupt\n", "interrupt\t1/1\n", 1),
        ("interrupt\n", "cancel\t3/2\n", 1),
        ("cancel\t3/2", "cancel\t03/2", 2),
        ("cancel\t3/2", "cancel\t3/+2", 2),
        ("cancel\t3/2", "cancel\t3/2\t3/2", 2),
        ("cancel\t3/2", "cancel\t3/01", 2),
        ("cancel\t3/2", "cancel\t3/1", 2),
        ("cancel\t3/2", "cancel\t9/1", 2),
        ("cancel\t3/2", "interrupt", 2),
        ("cancel\t3/2", "cancel", 2),
        ("finish/3/2", "retry/3/2", 3),
        ("finish/3/2", "finish/3/1", 3),
        ("finish/3/2", "finish/3/2\tfinish/3/2", 3),
        ("finish/3/2", "finish/3/2\tretry/3/2", 3),
        ("finish/3/2", "remove/3/2", 3),
        ("retry/1/1", "finish/1/1", 3),
        ("retry/1/1", "retry/90/1", 3),
        ("retry/1/1", "retry/1/1/", 3),
        ("finish/3/2\tretry/1/1", "", 3),
    ] {
        let bad = text.replacen(before, after, 1);
        assert_eq!(
            RecoveryHistory::parse(bad.as_bytes()).err(),
            Some(HistoryError::InvalidDecision(step)),
            "{after}"
        );
    }
    for wrong in [
        text.replace("\tretry/1/1\n", "\n"),
        text.replace("finish/3/2\t", ""),
        text.replace("finish/3/2", "finish/5/1"),
    ] {
        let error = failed(&["check-tracked-history", "1"], wrong.as_bytes(), 3);
        assert!(error.contains("passo 3"));
    }
    let exhausted = series()[1]
        .replace("interrupted\t1", "interrupted\t1000")
        .replace("1\t1\tattempt", "1\t1000\tattempt");
    let bad = history(&exhausted, &[("reconcile\tretry/1/1000", &exhausted)]);
    assert_eq!(
        RecoveryHistory::parse(bad.as_bytes()).err(),
        Some(HistoryError::InvalidDecision(1))
    );
    let allowed = history(
        &exhausted,
        &[(
            "cancel\t1/1000",
            &exhausted.replace("interrupted\t1000", "cancelled\t1000"),
        )],
    );
    assert!(RecoveryHistory::parse(allowed.as_bytes()).is_ok());
}

#[test]
fn bounded_history_accepts_thirty_two_real_changes_and_refuses_a_thirty_third() {
    let count = MAX_HISTORY_STEPS + 1;
    let mut first = tracked_header(count);
    let mut records = String::from("---\n");
    for id in 1..=count {
        writeln!(first, "{id}\tk{id}\tx\tinterrupted\t1").unwrap();
        writeln!(
            records,
            "{id}\t1\tattempt-1-2-{id:x}\t7\t{}\t7\t{}\t12",
            10 + 2 * id,
            11 + 2 * id
        )
        .unwrap();
    }
    first.push_str(&records);
    let mut raw = format!(
        "biolab-recovery-history\t1\t{MAX_HISTORY_STEPS}\n{}",
        document(0, &first)
    );
    for id in 1..=count {
        first = first.replacen("interrupted", "cancelled", 1);
        write!(raw, "===\tcancel\t{id}/1\n{}", document(id, &first)).unwrap();
        if id == MAX_HISTORY_STEPS {
            assert_eq!(
                RecoveryHistory::parse(raw.as_bytes())
                    .unwrap()
                    .steps()
                    .len(),
                MAX_HISTORY_STEPS
            );
        }
    }
    assert!(RecoveryHistory::parse(raw.as_bytes()).is_err());
    let too_many = raw.replacen("history\t1\t32", "history\t1\t33", 1);
    assert!(RecoveryHistory::parse(too_many.as_bytes()).is_err());
}

#[test]
fn ten_thousand_attempts_have_complete_mixed_history_pages_and_no_unchecked_tail() {
    let mut first = tracked_header(MAX_JOBS);
    let mut last = tracked_header(0);
    let mut bindings = String::from("---\n");
    let mut cancellations = String::from("cancel");
    let mut settlement = String::from("reconcile");
    for n in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - n) as u64;
        let retry = n % 2 == 0;
        writeln!(first, "{id}\tprivate-{n}\tx\trunning\t999").unwrap();
        writeln!(
            bindings,
            "{id}\t999\tattempt-1-2-{n:x}\t7\t{}\t7\t{}\t12",
            n * 2 + 10,
            n * 2 + 11
        )
        .unwrap();
        if !retry {
            write!(cancellations, "\t{id}/999").unwrap();
        }
        write!(
            settlement,
            "\t{}/{id}/999",
            if retry { "retry" } else { "finish" }
        )
        .unwrap();
        writeln!(
            last,
            "{id}\tprivate-{n}\tx\t{}\t999",
            if retry { "queued" } else { "cancelled" }
        )
        .unwrap();
    }
    first.push_str(&bindings);
    last.push_str("---\n");
    let interrupted = first.replace("running", "interrupted");
    let mut cancelled = tracked_header(MAX_JOBS);
    for n in 1..=MAX_JOBS {
        let id = MAX_JOB_ID - (MAX_JOBS - n) as u64;
        writeln!(
            cancelled,
            "{id}\tprivate-{n}\tx\t{}\t999",
            if n % 2 == 0 {
                "interrupted"
            } else {
                "cancelled"
            }
        )
        .unwrap();
    }
    cancelled.push_str(&bindings);
    let raw = history(
        &first,
        &[
            ("interrupt", &interrupted),
            (&cancellations, &cancelled),
            (&settlement, &last),
        ],
    );
    let verified = RecoveryHistory::parse(raw.as_bytes()).unwrap();
    assert_eq!(verified.attempts().len(), MAX_JOBS);
    assert!(verified
        .attempts()
        .iter()
        .all(|row| row.interrupted_at == Some(1)
            && row.released_at == Some(3)
            && row.cancelled_at == (row.current == State::Cancelled).then_some(2)));
    assert_eq!(verified.steps()[2].requeued, MAX_JOBS / 2);
    assert_eq!(verified.pending(), 0);
    let html = history_html(&verified, Source::Synthetic).unwrap();
    assert_eq!(html.matches("<b>Tarefa ").count(), MAX_JOBS);
    assert!(html.len() < MAX_HTML_BYTES);
    for (start, count) in [(0, 256), (9984, 16), (10_000, 0)] {
        let output = run(
            &[
                "describe-recovery-history",
                "1",
                "--archive",
                &start.to_string(),
            ],
            raw.as_bytes(),
        );
        assert!(output.status.success());
        assert!(output.stdout.len() <= 65_536);
        let page = String::from_utf8(output.stdout).unwrap();
        assert_eq!(page.matches("\"job_id\"").count(), count);
        assert!(page.contains(if start == 0 {
            r#""next_offset":256"#
        } else {
            r#""next_offset":null"#
        }));
        assert!(!page.contains("private-"));
    }
    let bad = raw.replace("private-10000\tx\tqueued", "altered-value\tx\tqueued");
    assert_eq!(
        RecoveryHistory::parse(bad.as_bytes()).err(),
        Some(HistoryError::DifferentJob {
            step: 3,
            job_id: MAX_JOB_ID,
            field: ChangedField::Key
        })
    );
    let missing = raw.replace(&format!("\tretry/{MAX_JOB_ID}/999\n"), "\n");
    assert_eq!(
        RecoveryHistory::parse(missing.as_bytes()).err(),
        Some(HistoryError::DifferentJob {
            step: 3,
            job_id: MAX_JOB_ID,
            field: ChangedField::State
        })
    );
}
