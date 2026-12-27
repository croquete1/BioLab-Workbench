//! Projeção sem payloads, chaves, caminhos ou nomes de áreas.
use super::{run, tracked_header, TemporaryRoot};
use biolab_core::queue::fixture::{FixtureLog, LogReviewError};
use biolab_core::queue::history::HistoryError;
use std::fs;
use std::io::{self, Read};

fn message(id: u64, rejected: bool) -> Vec<u8> {
    let descriptor = include_bytes!("../fixtures/exchange-demo-v1.tsv");
    let prefix = format!("contract\t1\nrequest_id\t{id}\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\noperation\tfixture-echo\n");
    let request = format!("{prefix}payload_bytes\t7\n---\nprivate");
    let response = if rejected {
        format!("{prefix}status\trejected\npayload_bytes\t0\n---\n")
    } else {
        format!("{prefix}status\tok\npayload_bytes\t7\n---\nprivate")
    };
    let mut buffer = format!(
        "biolab-exchange-log\t1\ndescriptor_bytes\t{}\npair_count\t1\n",
        descriptor.len()
    )
    .into_bytes();
    buffer.extend_from_slice(descriptor);
    buffer.extend(
        format!(
            "request_bytes\t{}\nresponse_bytes\t{}\n{request}{response}",
            request.len(),
            response.len()
        )
        .bytes(),
    );
    buffer
}

fn document(id: u64, attempt: u32, adapter: &str, state: &str) -> String {
    format!(
        "{}{id}\tprivate-key\t{adapter}\t{state}\t{attempt}\n---\n",
        tracked_header(0)
    )
}

#[test]
fn fixture_log_checks_both_ends_of_the_last_complete_job_range_without_keys() {
    let root = TemporaryRoot::new();
    let path = root.0.join("private-path.tsv");
    let last = u64::from(u32::MAX) / 1000;
    for attempt in [1, 1000] {
        let request = (last - 1) * 1000 + u64::from(attempt);
        let before = document(last, attempt, "fixture-adapter", "succeeded");
        fs::write(&path, &before).unwrap();
        let reply = run(
            &["check-fixture-log", "1", path.to_str().unwrap()],
            &message(request, false),
        );
        assert_eq!(reply.status.code(), Some(0), "{reply:?}");
        assert!(reply.stderr.is_empty());
        let json = String::from_utf8(reply.stdout).unwrap();
        assert!(!json.contains("private"));
        assert!(json.contains(&format!(
            r#""job_id":{last},"attempt":{attempt},"state":"succeeded","area_registered":false"#
        )));
        for field in [
            "native_exit_verified",
            "original_verified",
            "ownership_verified",
            "cleanup_authorized",
            "execution_authorized",
        ] {
            assert!(json.contains(&format!(r#""{field}":false"#)));
        }
        assert_eq!(fs::read_to_string(&path).unwrap(), before);
        assert_eq!(fs::read_dir(&root.0).unwrap().count(), 1);
    }
}

#[test]
fn fixture_log_distinguishes_invalid_input_from_divergent_jobs_without_partial_output() {
    let root = TemporaryRoot::new();
    let path = root.0.join("private-path.tsv");
    let args = ["check-fixture-log", "1", path.to_str().unwrap()];
    let ok = message(1, false);
    let rejected = message(1, true);
    for (input, content, status) in [
        (ok.clone(), "biolab-queue\t1\n".to_owned(), 2),
        (ok.clone(), document(1, 0, "fixture-adapter", "queued"), 3),
        (ok.clone(), document(1, 2, "fixture-adapter", "failed"), 3),
        (ok.clone(), document(1, 1, "other", "failed"), 3),
        (ok.clone(), document(2, 1, "fixture-adapter", "failed"), 3),
        (
            ok.clone(),
            document(1, 1, "fixture-adapter", "cancelled"),
            3,
        ),
        (rejected, document(1, 1, "fixture-adapter", "succeeded"), 3),
        (
            message(4_294_967_001, false),
            document(4_294_968, 1, "fixture-adapter", "succeeded"),
            3,
        ),
        (
            ok[..ok.len() - 1].to_owned(),
            document(1, 1, "fixture-adapter", "succeeded"),
            2,
        ),
    ] {
        fs::write(&path, &content).unwrap();
        let reply = run(&args, &input);
        assert_eq!(reply.status.code(), Some(status), "{reply:?}");
        assert!(reply.stdout.is_empty());
        assert!(!String::from_utf8(reply.stderr).unwrap().contains("private"));
        assert_eq!(fs::read_to_string(&path).unwrap(), content);
    }
    for invalid in [
        &args[..2],
        &["check-fixture-log", "2", args[2]],
        &["check-fixture-log", "1", args[2], "extra"],
    ] {
        assert_eq!(run(invalid, &ok).status.code(), Some(2));
    }
    let copy = root.0.join("extra");
    fs::hard_link(&path, &copy).unwrap();
    let reply = run(&args, &ok);
    assert_eq!(reply.status.code(), Some(1));
    assert!(reply.stdout.is_empty());
    assert_eq!(fs::read(&path).unwrap(), fs::read(&copy).unwrap());
}

#[test]
fn replacing_a_snapshot_during_the_last_read_cancels_the_entire_review() {
    struct ChangedAtEof<'a>(&'a std::path::Path, &'a [u8]);
    impl Read for ChangedAtEof<'_> {
        fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
            let count = self.1.read(out)?;
            if count == 0 {
                let saved = self.0.with_extension("before");
                fs::rename(self.0, &saved)?;
                fs::copy(&saved, self.0)?;
            }
            Ok(count)
        }
    }
    let root = TemporaryRoot::new();
    let path = root.0.join("queue.tsv");
    let before = document(1, 1, "fixture-adapter", "succeeded");
    fs::write(&path, &before).unwrap();
    let log = message(1, false);
    let result = FixtureLog::from_file(&path, "1", &mut ChangedAtEof(&path, &log));
    assert!(
        matches!(
            result,
            Err(LogReviewError::Snapshot(HistoryError::InputChanged))
        ),
        "{result:?}"
    );
    assert_eq!(fs::read_to_string(&path).unwrap(), before);
    assert_eq!(
        fs::read_to_string(path.with_extension("before")).unwrap(),
        before
    );
}
