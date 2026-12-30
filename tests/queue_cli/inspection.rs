//! A fila pode estar intacta após uma remoção parcial. A inspeção das
//! associações deve continuar visível quando só outra tarefa tiver mudado.
use super::{
    checked, failed, Capture, OutputPlan, Queue, Quota, RecoveryHistory, TemporaryRoot, CMD,
};
use biolab_core::queue::history::{ComparisonKind, PreviousName};
use biolab_core::queue::{AreaStatus, ProcessCleanup, TrackedSnapshot, MAX_JOBS, MAX_JOB_ID};
use biolab_core::recovery::{AttemptId, CustodiedAttempt};
use biolab_core::recovery_view::MAX_HTML_BYTES;
use std::fmt::Write as _;
use std::fs;
use std::path::Path;

fn pair(home: &Path) -> (Queue, Vec<CustodiedAttempt>) {
    let areas = home.join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&home.join("q"), &areas).unwrap();
    queue
        .submit_batch(&[("private-a", "x"), ("private-b", "x")])
        .unwrap();
    let quota = Quota {
        max_files: 1,
        max_total_bytes: 4,
        max_entries: 2,
    };
    let jobs = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), OutputPlan::new(&["item"], quota).unwrap()))
        .collect();
    let mut owners = queue.start_custodied_batch(&areas, jobs).unwrap();
    for owner in &mut owners {
        owner.write_output(&queue, "item", b"keep").unwrap();
    }
    queue.interrupt_batch(&[1, 2]).unwrap();
    (queue, owners)
}

#[test]
fn reports_the_missing_area_across_a_later_cancellation_without_replaying_it() {
    let home = TemporaryRoot::new();
    let path = home.0.join("q");
    let areas = home.0.join("areas");
    let (queue, mut owners) = pair(&home.0);
    let initial = Capture::Begin.from_queue(&queue, &areas).unwrap();
    let second = areas.join(&queue.inspect_areas(&areas).unwrap().areas[1].name);
    let args = [
        CMD,
        "1",
        "--inspect",
        path.to_str().unwrap(),
        areas.to_str().unwrap(),
    ];
    failed(&args, initial.as_bytes(), 2);
    let before = fs::read(&path).unwrap();
    let released = queue
        .release_custodied(
            owners[0].recovery(&queue).unwrap(),
            ProcessCleanup::ConfirmedEmpty,
        )
        .unwrap();
    drop(released);
    drop(queue);
    let first = checked(&args, initial.as_bytes());
    assert!(first.contains(r#""scope":"tracked_recovery_inspection","outcome":"unchanged""#));
    assert!(first.contains(r#""queue_changes":0,"matching_metadata":1,"pending_attention":1"#));
    assert!(first.contains(r#""fields":[],"area":"area_not_seen""#));
    assert_eq!(fs::read(&path).unwrap(), before);
    let mut queue = Queue::open_tracked(&path).unwrap();
    let gate = TrackedSnapshot::parse(&before).unwrap();
    queue.cancel_reviewed(&gate, &[2]).unwrap();
    drop(queue);
    let visible = fs::read(&path).unwrap();
    let report = RecoveryHistory::parse(initial.as_bytes())
        .unwrap()
        .inspect_comparison(&path, &areas)
        .unwrap();
    assert_eq!(
        report.comparison.kind,
        ComparisonKind::CompatibleCancellation
    );
    assert_eq!(report.comparison.changes.len(), 1);
    assert_eq!(report.jobs.len(), 2);
    assert_eq!(report.jobs[0].area, Some(AreaStatus::AreaNotSeen));
    assert!(report.jobs[0].needs_attention());
    assert!(!report.jobs[1].needs_attention());
    assert_eq!(report.jobs[1].record.job_id, 2);
    let second_read = checked(&args, initial.as_bytes());
    assert!(
        second_read.contains(r#""queue_changes":1,"matching_metadata":1,"pending_attention":1"#)
    );
    assert!(second_read.contains(r#""fields":["state"],"area":"metadata_match_unverified""#));
    failed(
        &["review-recovery-history", "1", args[3], args[4]],
        initial.as_bytes(),
        3,
    );
    let html = checked(&[&args[..], &["--html"]].concat(), initial.as_bytes());
    assert!(html.contains("Pasta não localizada"));
    assert!(html.contains("Cancelada · tentativa 1"));
    assert_eq!(html.matches("<b>Tarefa ").count(), 2);
    assert_eq!(fs::read(&path).unwrap(), visible);
    assert_eq!(fs::read(second.join("item")).unwrap(), b"keep");
    assert_eq!(fs::read_dir(&areas).unwrap().count(), 1);
}

#[test]
fn keeps_reappeared_names_separate_from_unrelated_entries_and_new_bindings() {
    let home = TemporaryRoot::new();
    let path = home.0.join("q");
    let areas = home.0.join("areas");
    let (mut queue, mut owners) = pair(&home.0);
    let initial = Capture::Begin.from_queue(&queue, &areas).unwrap();
    let report = queue.inspect_areas(&areas).unwrap();
    let a = &report.areas[0].name;
    let b = &report.areas[1].name;
    let swapped = initial
        .replace(a, "temp-sentinel")
        .replace(b, a)
        .replace("temp-sentinel", b);
    drop(queue);
    let args = [
        CMD,
        "1",
        "--inspect",
        path.to_str().unwrap(),
        areas.to_str().unwrap(),
    ];
    let records = RecoveryHistory::parse(swapped.as_bytes())
        .unwrap()
        .inspect_comparison(&path, &areas)
        .unwrap();
    assert_eq!(records.reassigned_names, 2);
    assert_eq!(records.local.matching, 2);
    for (row, to) in records.jobs.iter().zip([2, 1]) {
        assert_eq!(
            row.previous_name,
            Some(PreviousName::Reassigned(AttemptId {
                job_id: to,
                attempt: 1
            }))
        );
        assert!(row.needs_attention());
    }
    let html = checked(&[&args[..], &["--html"]].concat(), swapped.as_bytes());
    assert_eq!(html.matches("Nome anterior atribuído à tarefa").count(), 2);
    let json = checked(&args, swapped.as_bytes());
    assert!(json.contains(r#""previous_name":{"status":"reassigned","job_id":2,"attempt":1}"#));
    queue = Queue::open_tracked(&path).unwrap();
    queue
        .recover_custodied(vec![(
            owners[0].recovery(&queue).unwrap(),
            ProcessCleanup::ConfirmedEmpty,
        )])
        .unwrap();
    let after = Capture::After {
        previous: initial.as_bytes(),
        decision: "reconcile\tretry/1/1",
    }
    .from_queue(&queue, &areas)
    .unwrap();
    drop(queue);
    let reappeared = areas.join(a);
    fs::create_dir(&reappeared).unwrap();
    fs::write(reappeared.join("private"), b"other").unwrap();
    fs::create_dir(areas.join("attempt-3-7-c")).unwrap();
    fs::write(areas.join("private-entry"), b"do not touch").unwrap();
    for input in [&initial, &after] {
        let reply = checked(&args, input.as_bytes());
        assert!(reply.contains(r#""former_names_seen":1,"reassigned_names":0,"other_unassigned":1,"unclassified_entries":1"#));
        assert!(reply.contains(r#""area":null,"previous_name":{"status":"unassigned"}"#));
        assert_eq!(reply.matches(r#""job_id":"#).count(), 2);
        assert!(!reply.contains("private") && !reply.contains("do not touch"));
    }
    assert_eq!(fs::read(reappeared.join("private")).unwrap(), b"other");
    assert_eq!(
        fs::read(areas.join("private-entry")).unwrap(),
        b"do not touch"
    );
}

#[test]
fn checks_twenty_thousand_incident_rows_and_pages_at_capacity() {
    let home = TemporaryRoot::new();
    let path = home.0.join("q");
    let areas = home.0.join("areas");
    fs::create_dir(&areas).unwrap();
    let queue = Queue::create_tracked(&path, &areas).unwrap();
    let empty = Capture::Begin.from_queue(&queue, &areas).unwrap();
    drop(queue);
    let body = fs::read_to_string(&path).unwrap();
    let prefix = empty.strip_suffix(&body).unwrap();
    let header = body.lines().next().unwrap();
    let storage = header.strip_suffix("\t0").unwrap();
    let device = storage.split('\t').nth(3).unwrap();
    let root = storage.split('\t').nth(4).unwrap().parse::<u64>().unwrap();
    let first = if root > 25000 { 1 } else { 25001 };
    let make = |parity: u64| {
        let mut jobs = format!("{storage}\t{MAX_JOBS}\nbiolab-queue\t1\n");
        let mut links = String::from("---\n");
        for n in 1..=MAX_JOBS as u64 {
            let id = MAX_JOB_ID - 2 * (MAX_JOBS as u64 - n) - parity;
            writeln!(jobs, "{id}\tprivate-{id}\tx\tinterrupted\t1000").unwrap();
            let folder = first + 2 * n;
            writeln!(
                links,
                "{id}\t1000\tattempt-1-2-{n:x}\t{device}\t{folder}\t{device}\t{}\t12",
                folder + 1
            )
            .unwrap();
        }
        jobs + &links
    };
    let previous = format!("{prefix}{}", make(1));
    let current = make(0);
    fs::write(&path, &current).unwrap();
    let args = [
        CMD,
        "1",
        "--inspect",
        path.to_str().unwrap(),
        areas.to_str().unwrap(),
    ];
    let page = |extra: &str| checked(&[&args[..], &[extra]].concat(), previous.as_bytes());
    for (offset, rows) in [("0", 128), ("9984", 128), ("19968", 32), ("20000", 0)] {
        let result = page(offset);
        assert!(result.contains(r#""total":20000"#));
        assert!(result
            .contains(r#""queue_changes":20000,"matching_metadata":0,"pending_attention":10000"#));
        assert!(result.contains(r#""reassigned_names":10000"#));
        assert_eq!(result.matches(r#""before":"#).count(), rows);
        assert_eq!(
            result.matches(r#""area":"area_not_seen""#).count(),
            rows / 2
        );
        assert_eq!(result.matches(r#""status":"reassigned""#).count(), rows / 2);
    }
    let html = page("--html");
    assert!(html.len() <= MAX_HTML_BYTES);
    assert_eq!(html.matches("<b>Tarefa ").count(), 2 * MAX_JOBS);
    assert_eq!(
        html.matches("Nome anterior atribuído à tarefa").count(),
        MAX_JOBS
    );
    assert_eq!(html.matches("Pasta não localizada").count(), MAX_JOBS);
    assert_eq!(fs::read_to_string(&path).unwrap(), current);
    assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
}

#[test]
fn rejects_changed_context_incomplete_history_and_ambiguous_inspection_options() {
    let home = TemporaryRoot::new();
    let path = home.0.join("q");
    let areas = home.0.join("areas");
    let (queue, _owners) = pair(&home.0);
    let initial = Capture::Begin.from_queue(&queue, &areas).unwrap();
    drop(queue);
    let file = path.to_str().unwrap();
    let root = areas.to_str().unwrap();
    let output = home.0.join("view.json");
    let out = output.to_str().unwrap();
    let prefix = [CMD, "1", "--output", out];
    for tail in [
        vec!["--inspect"],
        vec!["--inspect", file],
        vec!["--inspect", "--against", file],
        vec!["--against", file, "--inspect"],
        vec!["--inspect", file, root, "--inspect"],
        vec!["--inspect", file, root, "--html", "0"],
        vec!["--inspect", file, root, "3"],
    ] {
        failed(&[&prefix[..], &tail].concat(), initial.as_bytes(), 2);
        assert!(!output.exists());
    }
    let live = [&prefix[..], &["--inspect", file, root]].concat();
    failed(&live, initial.trim_end().as_bytes(), 2);
    failed(
        &[&prefix[..], &["--inspect", file, home.0.to_str().unwrap()]].concat(),
        initial.as_bytes(),
        3,
    );
    assert!(!output.exists());
    let saved = checked(&live, initial.as_bytes());
    assert!(saved.contains("guardado e conferido"));
    let expected = checked(&[CMD, "1", "--inspect", file, root], initial.as_bytes());
    assert_eq!(fs::read_to_string(&output).unwrap(), expected);
    failed(&live, initial.as_bytes(), 3);
    let lock = home.0.join("q.lock");
    let preserved = home.0.join("saved");
    fs::rename(&lock, &preserved).unwrap();
    fs::copy(&preserved, &lock).unwrap();
    failed(&[CMD, "1", "--inspect", file, root], initial.as_bytes(), 3);
    assert_eq!(fs::read_to_string(output).unwrap(), expected);
}
