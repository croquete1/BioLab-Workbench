use super::{run, tracked_header, TemporaryRoot};
use biolab_core::queue::Queue;
use biolab_core::workspace::{OutputPlan, Quota};
use std::fs;
use std::path::Path;

#[test]
fn check_cancellation_compares_every_job_and_binding_and_returns_counts_only() {
    let before = format!(
        "{}1\ta\tx\tinterrupted\t1\n7\tb\ty\tinterrupted\t2\n10\tc\tz\tqueued\t0\n---\n1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n7\t2\tattempt-2-2-3\t7\t11\t7\t12\t13\n", tracked_header(2)
    );
    let after = before.replace("y\tinterrupted", "y\tcancelled");
    let command = ["check-tracked-cancellation", "1", "7/2"];
    let check = |right: &str| run(&command, format!("{before}===\n{right}").as_bytes());
    let success = check(&after);
    assert!(success.status.success());
    assert!(success.stderr.is_empty());
    assert_eq!(success.stdout, concat!(
        r#"{"schema_version":1,"scope":"tracked_cancellation_check","outcome":"consistent","#,
        r#""job_count":3,"interrupted_to_cancelled":1,"remaining_interrupted":1,"registered_areas":2,"#,
        r#""snapshot_verified":false,"same_queue_verified":false,"chronology_verified":false,"#,
        r#""review_verified":false,"processes_confirmed_empty":false,"#,
        r#""cleanup_authorized":false,"execution_authorized":false}"#,
        "\n"
    ).as_bytes());
    for divergence in [
        before.clone(),
        before.replace("x\tinterrupted", "x\tcancelled"),
        after.replace("\t7\t8\t", "\t7\t18\t"),
        after.replace("\t12\t13\n", "\t12\t14\n"),
        after.replace("\tc\tz\t", "\td\tz\t"),
        after.replace("10\tc\tz\tqueued\t0\n", ""),
        after.replace("interrupted", "cancelled"),
        after
            .replace("cancelled\t2", "cancelled\t3")
            .replace("7\t2\tattempt", "7\t3\tattempt"),
    ] {
        let failed = check(&divergence);
        assert_eq!(failed.status.code(), Some(3));
        assert!(failed.stdout.is_empty());
    }
    let pair = format!("{before}===\n{after}");
    for args in [
        &[][..],
        &["7/1"],
        &["7/2", "7/2"],
        &["10/1"],
        &["1"],
        &["7/02"],
    ] {
        let invalid = run(&[&command[..2], args].concat(), pair.as_bytes());
        assert_eq!(invalid.status.code(), Some(2));
        assert!(invalid.stdout.is_empty());
    }
    assert_eq!(check(after.trim_end()).status.code(), Some(2));
    let all = before.replace("interrupted", "cancelled");
    let both = run(
        &[&command, &["1/1"][..]].concat(),
        format!("{before}===\n{all}").as_bytes(),
    );
    assert!(both.status.success());
}

fn prepare(root: &Path) {
    let path = root.join("fila com espaços");
    let areas = root.join("áreas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue
        .submit_batch(&[("internal-a", "private"), ("internal-b", "private")])
        .unwrap();
    let quota = Quota {
        max_total_bytes: 0,
        max_files: 0,
        max_entries: 1,
    };
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), OutputPlan::new(&[], quota).unwrap()))
        .collect();
    drop(queue.start_custodied_batch(&areas, requests).unwrap());
}

#[test]
fn preview_shows_every_affected_attempt_without_interruption_or_private_fields() {
    let tmp = TemporaryRoot::new();
    prepare(&tmp.0);
    let path = tmp.0.join("fila com espaços");
    let areas = tmp.0.join("áreas");
    let file = path.to_str().unwrap();
    let base = areas.to_str().unwrap();
    let before = fs::read(&path).unwrap();
    let result = run(
        &["preview-recovery", "1", file, base, "interrupt"],
        b"INTERROMPER 2\n",
    );
    assert_eq!(result.status.code(), Some(0), "{:?}", result.stderr);
    let page = String::from_utf8(result.stdout).unwrap();
    assert!(page.contains("Rever interrupções"));
    assert_eq!(page.matches("Em curso → Interrompida").count(), 2);
    assert_eq!(page.matches("<li>").count(), 2);
    assert_eq!(fs::read(&path).unwrap(), before);
    for value in [
        base,
        file,
        "internal-",
        "private",
        "<form",
        "<script",
        "_biolab-owner",
    ] {
        assert!(!page.contains(value));
    }
    drop(Queue::open_tracked(&path).unwrap());
    let reopened = fs::read(&path).unwrap();
    let args = ["preview-recovery", "1", file, base, "cancel", "2/1"];
    let result = run(&args, b"");
    assert!(result.status.success());
    let page = String::from_utf8(result.stdout).unwrap();
    assert!(page.contains("Rever cancelamentos"));
    assert_eq!(page.matches("Interrompida → Cancelada").count(), 1);
    assert!(page.contains("Tarefa 2</b><span>Interrompida → Cancelada"));
    assert!(page.contains("Tarefa 1</b><span>Interrompida ·"));
    assert_eq!(fs::read(&path).unwrap(), reopened);
}

#[test]
fn redirected_decision_never_uses_a_pipe_or_external_data_as_confirmation() {
    let tmp = TemporaryRoot::new();
    prepare(&tmp.0);
    let path = tmp.0.join("fila com espaços");
    let areas = tmp.0.join("áreas");
    let file = path.to_str().unwrap();
    let base = areas.to_str().unwrap();
    let before = fs::read(&path).unwrap();
    let result = run(
        &["record-recovery", "1", file, base, "interrupt"],
        b"INTERROMPER 2\n",
    );
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(String::from_utf8(result.stderr)
        .unwrap()
        .contains("terminal interativo"));
    assert_eq!(fs::read(&path).unwrap(), before);
    drop(Queue::open_tracked(&path).unwrap());
    let after = fs::read(&path).unwrap();
    let args = ["record-recovery", "1", file, base, "cancel", "2/1"];
    let result = run(&args, b"CANCELAR 1\n");
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert_eq!(fs::read(&path).unwrap(), after);
}

#[test]
fn malformed_or_ineligible_selections_never_preview_a_prefix() {
    let tmp = TemporaryRoot::new();
    prepare(&tmp.0);
    let path = tmp.0.join("fila com espaços");
    let areas = tmp.0.join("áreas");
    let file = path.to_str().unwrap();
    let base = areas.to_str().unwrap();
    drop(Queue::open_tracked(&path).unwrap());
    let before = fs::read(&path).unwrap();
    let command = ["preview-recovery", "1", file, base];
    for tail in [
        &[][..],
        &["requeue"],
        &["interrupt", "2/1"],
        &["cancel"],
        &["cancel", "1/1", "1/1"],
        &["cancel", "1/1", "2/2"],
        &["cancel", "1/1", "3/1"],
        &["cancel", "1/1", "--force"],
    ] {
        let result = run(&[&command[..], tail].concat(), b"");
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
    for value in [
        "2",
        "2/",
        "02/1",
        "2/01",
        "2/+1",
        "+2/1",
        "2/0",
        "0/1",
        "2/1/1",
        "2/4294967296",
        "9007199254740992/1",
        "2/1 ",
        "2/1\n",
        "../../file",
    ] {
        let args = ["preview-recovery", "1", file, base, "cancel", "1/1", value];
        let result = run(&args, b"");
        assert_eq!(result.status.code(), Some(2), "{value}");
        assert!(result.stdout.is_empty());
    }
    assert_eq!(fs::read(&path).unwrap(), before);
}
