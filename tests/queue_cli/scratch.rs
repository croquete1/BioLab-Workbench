use super::{run, TemporaryRoot};
use biolab_core::queue::scratch::{ScratchQueue, MAX_PUBLICATION_BYTES};
use std::fs;

fn document(state: &str, attempt: u32) -> String {
    format!("biolab-scratch-queue\t2\tlinux\t12345678\t8\t7\t10\t7\t11\nbiolab-queue\t1\n1\tsecret-key\tscratch-roundtrip\t{state}\t{attempt}\n")
}

fn checkpoint(docs: &[&str]) -> String {
    let mut text = "biolab-scratch-checkpoint\t1\n".to_owned();
    for (i, d) in docs.iter().enumerate() {
        text.push_str(&format!("7\t{}\t{}\n{d}", 12 + i, d.len()));
    }
    text
}

fn check(first: &str, record: &str) -> std::process::Output {
    run(
        &["check-scratch-publication", "1"],
        format!("{first}===\n{record}").as_bytes(),
    )
}

#[test]
fn legacy_scratch_is_read_only_without_keys_identities_or_process_claims() {
    let current = document("running", 7);
    for version in [1, 2] {
        for host in ["linux", "windows"] {
            let bytes = current.replace("\t2\tlinux", &format!("\t{version}\t{host}"));
            let report = run(&["describe-scratch-queue", "1"], bytes.as_bytes());
            assert!(report.status.success() && report.stderr.is_empty());
            let expected = format!(
                concat!(
                    r#"{{"schema_version":1,"scope":"scratch_queue","file_version":{},"publication":"unchecked","#,
                    r#""job_count":1,"total_attempts":7,"counts":{{"queued":0,"running":1,"interrupted":0,"#,
                    r#""succeeded":0,"failed":0,"cancelled":0}},"identity_verified":false,"#,
                    r#""chronology_verified":false,"recovery_verified":false,"cleanup_authorized":false,"#,
                    r#""review_verified":false,"execution_authorized":false}}"#,
                    "\n"
                ),
                version
            );
            assert_eq!(report.stdout, expected.as_bytes());
            if version == 1 {
                assert_eq!(check(&bytes, &checkpoint(&[&bytes])).status.code(), Some(2));
            }
        }
    }
    for broken in [
        current.replace("\t2\tlinux", "\t3\tlinux"),
        current.replace("linux", "linux-x64"),
        current.replace("12345678", "01"),
        current.replace("\n1\t", "\n2\t"),
        current.replace("scratch-roundtrip", "other"),
        current.replace("running\t7", "running\t0"),
        current.replace("\n", "\r\n"),
    ] {
        let report = run(&["describe-scratch-queue", "1"], broken.as_bytes());
        assert_eq!(report.status.code(), Some(2));
        assert!(report.stdout.is_empty());
        assert!(!String::from_utf8_lossy(&report.stderr).contains("secret-key"));
    }
}

#[test]
fn publication_check_distinguishes_both_possible_images_from_a_valid_but_unrelated_queue() {
    let first = document("queued", 0);
    let next = document("running", 1);
    let record = checkpoint(&[&first, &next]);
    for (doc, position) in [(&first, "before"), (&next, "after")] {
        let result = check(doc, &record);
        assert!(result.status.success());
        let reply = String::from_utf8(result.stdout).unwrap();
        assert!(reply.contains(&format!(r#""publication":"{position}""#)));
        assert!(
            !reply.contains("12345678") && !reply.contains("secret-key") && !reply.contains("true")
        );
    }
    let mismatch = check(&document("interrupted", 1), &record);
    assert_eq!(mismatch.status.code(), Some(3));
    assert!(mismatch.stdout.is_empty());
    assert!(!String::from_utf8_lossy(&mismatch.stderr).contains("secret-key"));
    for invalid in [
        record.trim_end().to_owned(),
        record.replace("\t13\t", "\t12\t"),
        record.replace("\t13\t", "\t013\t"),
        record.replace("\t13\t", "\t13\t0"),
        checkpoint(&[&first, &document("running", 2)]),
        checkpoint(&[&first, &next, &next]),
        checkpoint(&[&first, &next.replace("linux", "windows")]),
        checkpoint(&[&first, &first]),
        checkpoint(&[&first, &document("succeeded", 1)]),
        checkpoint(&[&next, &first]),
        "0".repeat(MAX_PUBLICATION_BYTES),
    ] {
        let result = check(&first, &invalid);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn describing_the_live_scratch_pair_has_no_effect_even_while_locked() {
    let site = TemporaryRoot::new();
    let queue = site.0.join("queue");
    let root = site.0.join("root");
    let record = site.0.join("queue.checkpoint.lock");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["keep", "other"]).unwrap();
    let delivery = store.start(&[(1, b"private")]).unwrap();
    let doc = fs::read_to_string(&queue).unwrap();
    let saved = fs::read_to_string(&record).unwrap();
    let report = check(&doc, &saved);
    assert!(report.status.success());
    let json = String::from_utf8(report.stdout).unwrap();
    assert!(json.contains(r#""publication":"settled""#));
    assert!(json.contains(r#""queued":1,"running":1"#));
    assert_eq!(fs::read_to_string(&queue).unwrap(), doc);
    assert_eq!(fs::read_to_string(&record).unwrap(), saved);
    assert!(!saved.contains("private"));
    store.append(&delivery[0], b"private").unwrap();
}
