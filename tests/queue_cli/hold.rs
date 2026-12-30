//! Verificação a partir de uma referência retida antes da perda das guardas.
use super::{run, TemporaryRoot};
use biolab_core::queue::{
    history::{save_capture, Capture},
    ChangeReview, Queue, QueueChange,
};
use biolab_core::workspace::{OutputPlan, Quota, OWNER_MARKER};
use std::fs;
use std::path::PathBuf;
use std::process::Output;

struct Case {
    root: TemporaryRoot,
    folders: Vec<PathBuf>,
}

impl Case {
    fn new() -> Self {
        let root = TemporaryRoot::new();
        let base = &root.0;
        let path = base.join("fila");
        let areas = base.join("áreas");
        fs::create_dir(&areas).unwrap();
        let mut queue = Queue::create_tracked(&path, &areas).unwrap();
        queue
            .submit_batch(&[
                ("private-a", "private-adapter"),
                ("private-b", "private-adapter"),
            ])
            .unwrap();
        let quota = Quota {
            max_files: 1,
            max_total_bytes: 8,
            max_entries: 2,
        };
        let batch = queue
            .jobs()
            .iter()
            .map(|job| (job.clone(), OutputPlan::new(&["item"], quota).unwrap()))
            .collect();
        let mut owners = queue.start_custodied_batch(&areas, batch).unwrap();
        owners[0].write_output(&queue, "item", b"first").unwrap();
        let mut partial = owners[1].begin_output(&queue, "item", 8).unwrap();
        partial.append(&queue, b"part").unwrap();
        drop(partial);
        let folders = queue
            .inspect_areas(&areas)
            .unwrap()
            .areas
            .iter()
            .map(|entry| areas.join(&entry.name))
            .collect();
        let before = base.join("referência.tsv");
        save_capture(
            &before,
            Capture::Begin
                .from_queue(&queue, &areas)
                .unwrap()
                .as_bytes(),
        )
        .unwrap();
        drop(owners);
        drop(queue);
        let middle = base.join("interrupção.tsv");
        let last = base.join("final.tsv");
        let commit = |change, prior: &std::path::Path, output: &std::path::Path| {
            ChangeReview::prepare(&path, &areas, change)
                .unwrap()
                .with_history(Some(prior), output)
                .unwrap()
                .record()
                .unwrap();
        };
        commit(QueueChange::InterruptRunning, &before, &middle);
        commit(QueueChange::CancelInterrupted(&[(2, 1)]), &middle, &last);
        Self { root, folders }
    }

    fn call(&self, evidence: &str, reference: &str, expected: &[&str]) -> Output {
        let location = |name| {
            self.root
                .0
                .join(name)
                .into_os_string()
                .into_string()
                .unwrap()
        };
        let args = [
            "check-recovery-hold",
            "1",
            "--input",
            &location(evidence),
            "--since",
            &location(reference),
            &location("fila"),
            &location("áreas"),
        ];
        run(&[&args[..], expected].concat(), b"")
    }

    fn verify(&self) -> Output {
        self.call("final.tsv", "referência.tsv", &["cancel", "2/1"])
    }

    fn outputs(&self) {
        assert_eq!(fs::read(self.folders[0].join("item")).unwrap(), b"first");
        assert_eq!(fs::read(self.folders[1].join("item")).unwrap(), b"part");
    }
}

fn rejected(result: Output, code: i32) {
    assert_eq!(result.status.code(), Some(code), "{:?}", result.stderr);
    assert!(result.stdout.is_empty());
    let error = String::from_utf8(result.stderr).unwrap();
    assert!(!error.is_empty());
    for name in [
        "private-",
        "attempt-",
        "private-area",
        "final.tsv",
        "referência.tsv",
    ] {
        assert!(!error.contains(name));
    }
}

#[test]
fn the_reference_the_live_queue_and_the_expected_attempts_must_all_agree() {
    let c = Case::new();
    let base = &c.root.0;
    let snapshot = || {
        ["fila", "referência.tsv", "interrupção.tsv", "final.tsv"]
            .map(|p| fs::read(base.join(p)).unwrap())
    };
    let initial = snapshot();
    let accepted = c.verify();
    assert!(accepted.status.success(), "{:?}", accepted.stderr);
    assert!(accepted.stderr.is_empty());
    assert_eq!(
        String::from_utf8(accepted.stdout).unwrap(),
        concat!(
            r#"{"schema_version":1,"scope":"tracked_recovery_hold","outcome":"associations_retained","#,
            r#""previous_steps":0,"new_steps":2,"newly_interrupted":2,"newly_cancelled":1,"#,
            r#""interrupted":1,"pending_terminal":1,"retained_bindings":2,"#,
            r#""contents_verified":false,"ownership_verified":false,"processes_confirmed_empty":false,"#,
            r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
            "\n"
        )
    );
    let check = |args: &[&str]| c.call("final.tsv", "referência.tsv", args);
    for args in [
        &["interrupt"][..],
        &["cancel", "1/1"],
        &["cancel", "2/2"],
        &["cancel", "1/1", "2/1"],
    ] {
        rejected(check(args), 3);
    }
    for args in [
        &[][..],
        &["cancel"],
        &["begin"],
        &["reconcile", "retry/1/1"],
        &["cancel", "02/1"],
        &["cancel", "2/1", "2/1"],
        &["cancel", "2/1", "2/2"],
        &["interrupt", "2/1"],
    ] {
        rejected(check(args), 2);
    }
    let selected = ["cancel", "2/1"];
    rejected(c.call("final.tsv", "final.tsv", &selected), 3);
    rejected(
        c.call("interrupção.tsv", "referência.tsv", &["interrupt"]),
        3,
    );
    let unrelated = fs::read_to_string(base.join("referência.tsv"))
        .unwrap()
        .replace("private-a\t", "private-z\t");
    assert_ne!(unrelated.as_bytes(), initial[1]);
    fs::write(base.join("different.tsv"), unrelated).unwrap();
    rejected(c.call("final.tsv", "different.tsv", &selected), 3);
    assert!(c
        .call("final.tsv", "interrupção.tsv", &selected)
        .status
        .success());
    assert_eq!(snapshot(), initial);
    c.outputs();
}

#[test]
fn impossible_attempts_are_invalid_before_reading_any_archive_or_queue() {
    use biolab_core::queue::history::{check_recovery_hold, parse_attempt, HistoryError};

    let c = Case::new();
    let base = &c.root.0;
    let invalid = base.join("missing");
    let check =
        |attempt| check_recovery_hold(&invalid, &invalid, &invalid, &invalid, &[(2, attempt)]);
    for attempt in [1_001, u32::MAX, 0] {
        let value = format!("2/{attempt}");
        rejected(
            c.call("final.tsv", "referência.tsv", &["cancel", &value]),
            2,
        );
        assert_eq!(parse_attempt(&value), None);
        assert_eq!(check(attempt), Err(HistoryError::InvalidHold));
    }
    assert_eq!(parse_attempt("2/1000"), Some((2, 1_000)));
    assert_eq!(check(1_000), Err(HistoryError::Unavailable));
    rejected(
        c.call("final.tsv", "referência.tsv", &["cancel", "2/1000"]),
        3,
    );
    assert!(c.verify().status.success());
    c.outputs();
}

#[test]
fn unknown_entries_missing_markers_and_a_replaced_queue_prevent_a_positive_check() {
    let c = Case::new();
    let base = &c.root.0;
    let file = base.join("fila");
    let bytes = fs::read(&file).unwrap();
    let foreign = base.join("áreas").join("private-area");
    fs::write(&foreign, b"other").unwrap();
    rejected(c.verify(), 3);
    let other = base.join("áreas").join("attempt-a-b-c");
    fs::rename(&foreign, &other).unwrap();
    rejected(c.verify(), 3);
    assert_eq!(fs::read(&other).unwrap(), b"other");
    fs::remove_file(other).unwrap();
    let marker = c.folders[0].join(OWNER_MARKER);
    let parked = base.join("original");
    fs::rename(&marker, &parked).unwrap();
    rejected(c.verify(), 3);
    fs::rename(parked, marker).unwrap();
    assert!(c.verify().status.success());
    let copy = base.join("moved");
    fs::rename(&file, &copy).unwrap();
    fs::copy(&copy, &file).unwrap();
    rejected(c.verify(), 3);
    assert_eq!(bytes, fs::read(file).unwrap());
    c.outputs();
}

#[test]
fn the_check_requires_two_external_files_and_never_opens_a_destination() {
    let c = Case::new();
    let base = &c.root.0;
    let path = base.join("fila");
    let areas = base.join("áreas");
    let reference = base.join("referência.tsv");
    let evidence = base.join("final.tsv");
    let target = base.join("unused.json");
    let current = fs::read(&path).unwrap();
    let raw = fs::read(&evidence).unwrap();
    let prefix = ["check-recovery-hold", "1"];
    let opts = ["--input", evidence.to_str().unwrap()];
    let tail = [
        "--since",
        reference.to_str().unwrap(),
        path.to_str().unwrap(),
        areas.to_str().unwrap(),
        "cancel",
        "2/1",
    ];
    rejected(run(&[&prefix[..], &tail].concat(), &raw), 2);
    for other in [&["--output", target.to_str().unwrap()][..], &opts] {
        let options = [&prefix[..], &opts, other, &tail].concat();
        rejected(run(&options, b""), 2);
    }
    let inside = c.folders[0].join("unrelated.tsv");
    fs::copy(&reference, &inside).unwrap();
    let mut inner = tail;
    inner[1] = inside.to_str().unwrap();
    rejected(run(&[&prefix[..], &opts, &inner].concat(), b""), 2);
    assert_eq!(fs::read(&inside).unwrap(), fs::read(reference).unwrap());
    assert_eq!(fs::read(&evidence).unwrap(), raw);
    assert_eq!(fs::read(&path).unwrap(), current);
    assert!(!target.exists());
    c.outputs();
}
