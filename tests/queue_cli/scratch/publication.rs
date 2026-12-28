use super::{checkpoint, document, json, publication, rejected, run, TemporaryRoot};
use biolab_core::queue::{
    scratch::{ScratchQueue, MAX_PUBLICATION_BYTES, MAX_SLOTS},
    MAX_JOBS,
};
use std::fmt::Write as _;
use std::fs;
use std::path::Path;
use std::process::Output;

fn review(visible: &str, record: &str) -> Output {
    run(
        &["review-scratch-publication", "1"],
        format!("{visible}===\n{record}").as_bytes(),
    )
}

fn local(queue: &Path, root: &Path) -> Output {
    run(
        &[
            "inspect-scratch-publication",
            "1",
            queue.to_str().unwrap(),
            root.to_str().unwrap(),
        ],
        b"",
    )
}

#[test]
fn both_sides_report_the_same_nonconsecutive_jobs_and_distinct_attempts() {
    let before = format!(
        "{}2\tprivate-skip\tscratch-roundtrip\tcancelled\t0\n3\tprivate-next\tscratch-roundtrip\tqueued\t0\n",
        document("queued", 999)
    );
    let after = before
        .replace("queued\t999", "running\t1000")
        .replace("queued\t0", "running\t1");
    let intent = checkpoint(&[&before, &after]);
    let expected = concat!(
        r#""local_bindings_match":null,"processes_confirmed_empty":false,"#,
        r#""change":{"kind":"transition","from":"queued","to":"running","count":2,"jobs":["#,
        r#"{"job_id":1,"attempts_before":999,"attempts_after":1000},"#,
        r#"{"job_id":3,"attempts_before":0,"attempts_after":1}]},"identity_verified":false"#,
    );
    for (visible, side, total) in [(&before, "before", 999), (&after, "after", 1001)] {
        let body = json(review(visible, &intent));
        assert!(body.contains(expected), "{body}");
        assert!(body.contains(&format!(
            r#""publication":"{side}","job_count":3,"total_attempts":{total},"#
        )));
        assert!(
            !body.contains("12345678") && !body.contains("secret-key") && !body.contains("true")
        );
        let settled = json(review(visible, &checkpoint(&[visible])));
        assert!(settled.contains(r#""publication":"settled""#));
        assert!(settled.contains(r#""change":null"#) && !settled.contains("attempts_before"));
    }
}

#[test]
fn append_reports_only_the_new_interval_up_to_ten_thousand_jobs() {
    let mut after = document("succeeded", 4);
    let before = after.clone();
    for id in 2..=MAX_JOBS {
        writeln!(after, "{id}\tprivate-{id}\tscratch-roundtrip\tqueued\t0").unwrap();
    }
    let pending = checkpoint(&[&before, &after]);
    for visible in [&before, &after] {
        let result = json(review(visible, &pending));
        assert!(result.contains(concat!(
            r#""change":{"kind":"append","first_job_id":2,"last_job_id":10000,"#,
            r#""count":9999,"to":"queued","attempts":0}"#,
        )));
        assert!(result.len() < 1024);
    }
    let changed = after.replace("private-10000", "private-9999");
    rejected(review(&before, &checkpoint(&[&before, &changed])), 2);
}

#[test]
fn transitions_preserve_attempts_and_reject_mixed_or_partial_updates() {
    for (from, to) in [
        ("queued", "cancelled"),
        ("running", "succeeded"),
        ("running", "failed"),
        ("running", "cancelled"),
        ("running", "interrupted"),
        ("interrupted", "queued"),
        ("interrupted", "cancelled"),
    ] {
        let before = document(from, 3);
        let after = document(to, 3);
        let report = json(review(&after, &checkpoint(&[&before, &after])));
        assert!(report.contains(&format!(r#""from":"{from}","to":"{to}","count":1"#)));
        assert!(report.contains(r#""job_id":1,"attempts_before":3,"attempts_after":3"#));
    }
    let mut many = document("running", 1);
    for id in 2..=MAX_SLOTS {
        writeln!(many, "{id}\tprivate-{id}\tscratch-roundtrip\trunning\t1000").unwrap();
    }
    let all = many.replace("running", "interrupted");
    let report = json(review(&all, &checkpoint(&[&many, &all])));
    assert_eq!(report.matches("attempts_after").count(), MAX_SLOTS);
    for bad in [
        many.replacen("running", "interrupted", 2),
        all.replacen("interrupted", "cancelled", 1),
        many.replace("running", "failed"),
        all.replace("1000", "999"),
        all.replace("private-2\t", "private-other\t"),
    ] {
        rejected(review(&many, &checkpoint(&[&many, &bad])), 2);
    }
    let waiting = format!(
        "{}{}\tprivate-tail\tscratch-roundtrip\tqueued\t0\n",
        many.replace("running\t1000", "queued\t0")
            .replace("running\t1", "queued\t0"),
        MAX_SLOTS + 1
    );
    rejected(
        review(
            &waiting,
            &checkpoint(&[&waiting, &waiting.replace("queued", "cancelled")]),
        ),
        2,
    );
    rejected(
        review(&document("running", 1), &checkpoint(&[&many, &all])),
        3,
    );
    rejected(
        review(
            &many,
            &checkpoint(&[&many, &all]).replace("\n7\t13\t", "\n8\t13\t"),
        ),
        2,
    );
    rejected(review(&many, &"x".repeat(MAX_PUBLICATION_BYTES)), 2);
}

#[test]
fn local_publication_observes_one_locked_pair_without_replaying_or_repairing_it() {
    let owner = TemporaryRoot::new();
    let queue = owner.0.join("queue");
    let root = owner.0.join("root");
    let witness = queue.with_extension("checkpoint.lock");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["private-old"]).unwrap();
    // Conservar o primeiro objeto para que a sua identidade não seja
    // reutilizada pelo novo registo durante esta preparação de teste.
    let _original = fs::File::open(&queue).unwrap();
    let previous = fs::read_to_string(&witness).unwrap();
    store
        .submit(&["private-new", "private-old", "private-new"])
        .unwrap();
    rejected(local(&queue, &root), 2);
    drop(store);
    let settled = fs::read_to_string(&witness).unwrap();
    let frame = settled.split_once('\n').unwrap().1;
    fs::write(&witness, format!("{previous}{frame}")).unwrap();
    let saved = publication(&queue);
    let result = json(local(&queue, &root));
    assert!(result.contains(r#""publication":"after""#));
    assert!(result.contains(r#""local_bindings_match":true,"compiled_artifact_match":null"#));
    assert!(result.contains(r#""first_job_id":2,"last_job_id":2,"count":1"#));
    assert!(!result.contains("biolab-workspace-cli"));
    assert_eq!(publication(&queue), saved);
    rejected(local(&queue, &owner.0), 2);
    assert_eq!(publication(&queue), saved);
    fs::write(&witness, &previous).unwrap();
    rejected(local(&queue, &root), 2);
    assert_eq!(fs::read_to_string(&witness).unwrap(), previous);
    fs::write(&witness, &settled).unwrap();
    assert!(json(local(&queue, &root)).contains(r#""change":null"#));
    assert_eq!(fs::read_to_string(&witness).unwrap(), settled);
}
