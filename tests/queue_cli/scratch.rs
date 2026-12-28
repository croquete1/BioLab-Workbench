#[path = "scratch/decision.rs"]
mod decision;
#[path = "scratch/publication.rs"]
mod publication_review;

use super::{run, TemporaryRoot};
use biolab_core::queue::scratch::{
    echo::{EchoContract, EchoQueue},
    ScratchQueue, MAX_PUBLICATION_BYTES,
};
use std::fs;
use std::path::Path;
use std::process::Output;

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
fn publication_excludes_file_aliases_and_cross_volume_replacements_in_both_images() {
    let before = document("queued", 0);
    let after = document("running", 1);
    let pending = checkpoint(&[&before, &after]);
    for (image, visible) in [("7\t12", &after), ("7\t13", &before)] {
        for impossible in ["8\t12", "7\t10", "7\t11", "12345678\t8"] {
            let modified = pending.replace(&format!("\n{image}\t"), &format!("\n{impossible}\t"));
            rejected(check(visible, &modified), 2);
        }
    }
    let settled = checkpoint(&[&before]);
    for impossible in ["8\t12", "7\t10", "7\t11", "12345678\t8"] {
        let modified = settled.replace("\n7\t12\t", &format!("\n{impossible}\t"));
        rejected(check(&before, &modified), 2);
    }
    // O número de ficheiro da raiz pode repetir-se noutro volume.
    json(check(&before, &settled.replace("\n7\t12\t", "\n7\t8\t")));
    let shared = before
        .replace("biolab-scratch-queue", "biolab-shared-echo")
        .replace("12345678\t8", "7\t8")
        .replace("\t11\n", &format!("\t11\t{}\t9\n", "a".repeat(64)))
        .replace("scratch-roundtrip", "fixture-adapter");
    json(check(&shared, &checkpoint(&[&shared])));
    for alias in [8, 10, 11, 12] {
        let bad = shared.replace("\t9\n", &format!("\t{alias}\n"));
        rejected(check(&bad, &checkpoint(&[&bad])), 2);
    }
    for alias in ["7\t10", "7\t11"] {
        let bad = before.replace("12345678\t8", alias);
        rejected(check(&bad, &checkpoint(&[&bad])), 2);
    }
}

#[test]
fn v2_publication_refuses_impossible_fifo_histories_without_blocking_legacy_diagnosis() {
    let waiting = document("queued", 0);
    let later = "2\tprivate-later\tscratch-roundtrip\tinterrupted\t1\n";
    for body in [
        document("queued", 1000),
        format!("{waiting}{later}"),
        format!("{waiting}{}", later.replace("interrupted", "cancelled")),
    ] {
        rejected(check(&body, &checkpoint(&[&body])), 2);
        let old = body.replacen("\t2\tlinux", "\t1\tlinux", 1);
        json(run(&["describe-scratch-queue", "1"], old.as_bytes()));
    }
    for possible in [
        format!("{}{later}", document("queued", 999)),
        format!("{}{later}", document("cancelled", 0)),
        format!(
            "{waiting}{}",
            later.replace("interrupted\t1", "cancelled\t0")
        ),
    ] {
        json(check(&possible, &checkpoint(&[&possible])));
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
    let busy = inspect(&queue, &root, "0");
    assert_eq!(busy.status.code(), Some(2));
    assert!(busy.stdout.is_empty());
    store.append(&delivery[0], b"private").unwrap();
}

fn inspect(queue: &Path, root: &Path, offset: &str) -> Output {
    run(
        &[
            "inspect-scratch",
            "1",
            queue.to_str().unwrap(),
            root.to_str().unwrap(),
            offset,
        ],
        b"",
    )
}

fn recovery(queue: &Path, root: &Path, pair: &str) -> Output {
    run(
        &[
            "check-scratch-recovery",
            "1",
            queue.to_str().unwrap(),
            root.to_str().unwrap(),
        ],
        pair.as_bytes(),
    )
}

fn publication(queue: &Path) -> String {
    let document = fs::read_to_string(queue).unwrap();
    let saved = fs::read_to_string(queue.with_extension("checkpoint.lock")).unwrap();
    format!("{document}===\n{saved}")
}

fn json(output: Output) -> String {
    assert!(
        output.status.success() && output.stderr.is_empty(),
        "{output:?}"
    );
    assert!(output.stdout.len() <= 65536);
    let body = String::from_utf8(output.stdout).unwrap();
    assert!(body.contains(r#""execution_authorized":false"#));
    assert!(body.contains(r#""recovery_verified":false"#));
    assert!(!body.contains("private"));
    body
}

fn rejected(output: Output, code: i32) {
    assert_eq!(output.status.code(), Some(code));
    assert!(output.stdout.is_empty());
    let error = String::from_utf8(output.stderr).unwrap();
    assert!(!error.contains("private") && !error.contains("biolab-workspace-cli"));
}

#[test]
fn local_check_compares_every_job_across_reopening_without_changing_either_side() {
    let site = TemporaryRoot::new();
    let queue = site.0.join("queue");
    let root = site.0.join("root");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["private-key", "second", "tail"]).unwrap();
    store.start(&[(1, b"private")]).unwrap();
    drop(store);
    let before = publication(&queue);
    let result = json(run(
        &[
            "inspect-scratch",
            "1",
            queue.to_str().unwrap(),
            root.to_str().unwrap(),
        ],
        b"",
    ));
    assert!(result.contains(r#""local_bindings_match":true,"compiled_artifact_match":null"#));
    assert!(result.contains(r#""slots_have_entries":false,"delivery_has_entries":null"#));
    assert!(result.contains(
        r#""pending":[{"job_id":1,"attempt":1,"state":"running","attempt_limit_reached":false}]"#
    ));
    rejected(recovery(&queue, &root, &before), 3);
    assert_eq!(publication(&queue), before);
    drop(ScratchQueue::open(&queue, &root).unwrap());
    let after = publication(&queue);
    let result = json(recovery(&queue, &root, &before));
    assert!(result.contains(r#""job_count":3,"running_to_interrupted":1,"total_attempts":1"#));
    assert!(json(recovery(&queue, &root, &after)).contains(r#""running_to_interrupted":0"#));
    assert!(json(inspect(&queue, &root, "0")).contains(r#""state":"interrupted""#));
    // O registo tem de indicar uma substituição quando há interrupções
    // e o mesmo objeto se só houve leitura.
    fn image_id(pair: &str) -> &str {
        pair.split_once("===\n")
            .unwrap()
            .1
            .lines()
            .nth(1)
            .unwrap()
            .rsplit_once('\t')
            .unwrap()
            .0
    }
    let old = image_id(&before);
    let new = image_id(&after);
    assert_ne!(old, new);
    let swap_id = |pair: &str, from: &str, to: &str| {
        pair.replace(&format!("\n{from}\t"), &format!("\n{to}\t"))
    };
    for changed in [
        swap_id(&before, old, new),
        swap_id(&after, new, old),
        before.replace("tail", "last"),
        before.replace("running\t1", "running\t2"),
        before.replacen("tail", "last", 1),
        before.replace("private-key", "private-alt"),
    ] {
        rejected(recovery(&queue, &root, &changed), 3);
    }
    rejected(recovery(&queue, &root, before.trim_end()), 2);
    rejected(
        recovery(&queue, &root, &"x".repeat(MAX_PUBLICATION_BYTES + 1)),
        2,
    );
    assert_eq!(publication(&queue), after);
}

#[test]
fn local_inspection_refuses_copies_wrong_roots_and_missing_sidecars_without_repair() {
    let site = TemporaryRoot::new();
    let queue = site.0.join("queue");
    let root = site.0.join("root");
    let other = site.0.join("other");
    fs::create_dir(&root).unwrap();
    fs::create_dir(&other).unwrap();
    drop(ScratchQueue::create(&queue, &root).unwrap());
    let pair = publication(&queue);
    rejected(inspect(&queue, &other, "0"), 2);
    for file in [
        queue.clone(),
        queue.with_extension("lock"),
        queue.with_extension("checkpoint.lock"),
    ] {
        let saved = site.0.join("saved");
        fs::rename(&file, &saved).unwrap();
        rejected(inspect(&queue, &root, "0"), 2);
        rejected(recovery(&queue, &root, &pair), 2);
        assert!(!file.exists());
        if file == queue || file == queue.with_extension("lock") {
            fs::copy(&saved, &file).unwrap();
            rejected(inspect(&queue, &root, "0"), 2);
            rejected(recovery(&queue, &root, &pair), 2);
            fs::remove_file(&file).unwrap();
        }
        fs::rename(&saved, &file).unwrap();
    }
    fs::write(root.join("private"), b"keep").unwrap();
    let body = json(inspect(&queue, &root, "0"));
    assert!(body.contains(r#""cleanup_authorized":false"#));
    assert!(body.contains(r#""slots_have_entries":true"#));
    rejected(recovery(&queue, &root, &pair), 3);
    assert!(ScratchQueue::open(&queue, &root).is_err());
    assert_eq!(fs::read(root.join("private")).unwrap(), b"keep");
    assert_eq!(publication(&queue), pair);
}

#[test]
fn old_echo_references_remain_visible_without_rebinding_or_reopening_either_layout() {
    const DESCRIPTOR: &[u8] = include_bytes!("../fixtures/adapter-bounded-v1.tsv");
    let contract = EchoContract::parse("1", DESCRIPTOR, DESCRIPTOR).unwrap();
    for shared in [false, true] {
        let site = TemporaryRoot::new();
        let queue = site.0.join("queue");
        let root = site.0.join("root");
        fs::create_dir(&root).unwrap();
        let mut store = if shared {
            fs::create_dir(root.join("slots")).unwrap();
            fs::create_dir(root.join("delivery")).unwrap();
            EchoQueue::create_shared(&queue, &root, &contract).unwrap()
        } else {
            EchoQueue::create(&queue, &root, &contract).unwrap()
        };
        store.submit(&["private-key"]).unwrap();
        drop(store);
        let body = json(inspect(&queue, &root, "0"));
        assert!(body.contains(r#""compiled_artifact_match":true"#));
        let current = publication(&queue);
        json(recovery(&queue, &root, &current));
        if shared {
            let delivery = root.join("delivery");
            assert!(body.contains(r#""delivery_has_entries":false"#));
            let foreign = delivery.join("private");
            fs::write(&foreign, b"preserve").unwrap();
            let observed = json(inspect(&queue, &root, "0"));
            assert!(observed.contains(r#""delivery_has_entries":true"#));
            assert_eq!(fs::read(&foreign).unwrap(), b"preserve");
            fs::remove_file(foreign).unwrap();
            let saved = site.0.join("saved");
            fs::rename(&delivery, &saved).unwrap();
            fs::create_dir(&delivery).unwrap();
            rejected(inspect(&queue, &root, "0"), 2);
            fs::remove_dir(&delivery).unwrap();
            fs::rename(&saved, &delivery).unwrap();
        }
        // Simular uma versão anterior apenas na pasta privada do teste.
        let pin = current.lines().next().unwrap().split('\t').nth(9).unwrap();
        let previous = "a".repeat(64);
        assert_eq!(pin.len(), previous.len());
        assert_ne!(pin, previous);
        for file in [queue.clone(), queue.with_extension("checkpoint.lock")] {
            let text = fs::read_to_string(&file).unwrap();
            fs::write(file, text.replace(pin, &previous)).unwrap();
        }
        let old = publication(&queue);
        let slots = if shared {
            root.join("slots")
        } else {
            root.clone()
        };
        let modified = fs::metadata(&slots).unwrap().modified().unwrap();
        let body = json(inspect(&queue, &root, "0"));
        assert!(body.contains(r#""compiled_artifact_match":false"#));
        assert!(!body.contains(pin) && !body.contains(&previous));
        rejected(recovery(&queue, &root, &old), 3);
        assert!(if shared {
            EchoQueue::open_shared(&queue, &root, &contract)
        } else {
            EchoQueue::open(&queue, &root, &contract)
        }
        .is_err());
        assert_eq!(publication(&queue), old);
        assert_eq!(fs::metadata(&slots).unwrap().modified().unwrap(), modified);
        assert!(fs::read_dir(&slots).unwrap().next().is_none());
    }
}

#[test]
fn local_attempts_are_paginated_by_position_even_at_the_queue_limit() {
    use biolab_core::{queue::MAX_JOBS, workspace::MAX_REPORTED_WORKSPACE_CANDIDATES as PAGE};
    use std::fmt::Write as _;
    let site = TemporaryRoot::new();
    let queue = site.0.join("queue");
    let root = site.0.join("root");
    fs::create_dir(&root).unwrap();
    drop(ScratchQueue::create(&queue, &root).unwrap());
    let record = queue.with_extension("checkpoint.lock");
    let saved = fs::read_to_string(&record).unwrap();
    let mut lines = saved.lines();
    let header = lines.next().unwrap();
    let (id, _) = lines.next().unwrap().rsplit_once('\t').unwrap();
    let mut document = fs::read_to_string(&queue).unwrap();
    for i in 1..=MAX_JOBS {
        writeln!(
            document,
            "{i}\tprivate-{i}\tscratch-roundtrip\tinterrupted\t1000"
        )
        .unwrap();
    }
    fs::write(&queue, &document).unwrap();
    fs::write(
        &record,
        format!("{header}\n{id}\t{}\n{document}", document.len()),
    )
    .unwrap();
    let start = json(inspect(&queue, &root, "0"));
    assert_eq!(
        start.matches(r#""attempt_limit_reached":true"#).count(),
        PAGE
    );
    assert!(start.contains(&format!(r#""next_offset":{PAGE},"pending":[{{"job_id":1,"#)));
    let last = json(inspect(&queue, &root, &(MAX_JOBS - 1).to_string()));
    assert!(last.contains(&format!(
        r#""next_offset":null,"pending":[{{"job_id":{MAX_JOBS},"#
    )));
    let end = json(inspect(&queue, &root, &MAX_JOBS.to_string()));
    assert!(end.contains(r#""pending":[]"#));
    rejected(inspect(&queue, &root, &(MAX_JOBS + 1).to_string()), 2);
}
