use super::{json, publication, rejected, Site, COMPARE, PREVIEW, RECORD};
use biolab_core::queue::scratch::{RecoveryAction, RecoveryPlan, MAX_PUBLICATION_BYTES};
use std::fs;

#[test]
fn the_binary_compares_a_saved_pair_without_routing_file_contents_through_the_terminal() {
    let site = Site::new(4);
    let initial = publication(&site.path);
    let output = site.path.with_file_name("before private.tsv");
    let name = output.to_str().unwrap();
    let save = ["--save-before", name, "interrupt"];
    let read = ["--input", name, "interrupt"];
    let summary = json(site.call(PREVIEW, &save, b""));
    assert_eq!(summary, json(site.call(PREVIEW, &["interrupt"], b"")));
    assert!(!output.exists());
    rejected(site.call(RECORD, &save, b"INTERROMPER 1\n"), 2);
    assert!(!output.exists());
    assert_eq!(publication(&site.path), initial);
    let ready = RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Interrupt)
        .unwrap()
        .preserve_before(&output)
        .unwrap()
        .save()
        .unwrap();
    assert_eq!(fs::read_to_string(&output).unwrap(), initial);
    assert!(json(site.call(COMPARE, &read, b"")).contains(r#""decision_match":"unchanged""#));
    ready.record().unwrap();
    let after = publication(&site.path);
    let from_file = json(site.call(COMPARE, &read, b""));
    let from_stdin = json(site.call(COMPARE, &["interrupt"], initial.as_bytes()));
    assert_eq!(from_file, from_stdin);
    assert!(from_file.contains(r#""decision_match":"applied""#));
    assert_eq!(publication(&site.path), after);
    assert_eq!(fs::read_to_string(output).unwrap(), initial);
}

#[test]
fn misrouted_capture_options_and_a_broken_last_frame_never_fall_back_to_stdin() {
    let site = Site::new(3);
    let initial = publication(&site.path);
    let output = site.path.with_file_name("private.tsv");
    let name = output.to_str().unwrap();
    let save = ["--save-before", name, "interrupt"];
    let read = ["--input", name, "interrupt"];
    rejected(site.call(COMPARE, &save, initial.as_bytes()), 2);
    rejected(site.call(RECORD, &read, b"INTERROMPER 1\n"), 2);
    rejected(site.call(PREVIEW, &read, b""), 2);
    for extras in [
        &["--save-before", name, "--input", name, "interrupt"][..],
        &["--save-before", name, "--save-before", name, "interrupt"],
        &["--save-before", name, "resolve-after", name, "abandon/1/1"],
        &["--save-before", "", "interrupt"],
        &["--input", name, "--input", name, "interrupt"],
        &["--input", name, "resolve-after", name, "hold/1/1"],
    ] {
        rejected(site.call(PREVIEW, extras, b""), 2);
        rejected(site.call(COMPARE, extras, initial.as_bytes()), 2);
    }
    assert!(!output.exists());
    rejected(site.call(COMPARE, &read, initial.as_bytes()), 2);
    fs::write(&output, &initial.as_bytes()[..initial.len() - 3]).unwrap();
    rejected(site.call(COMPARE, &read, initial.as_bytes()), 2);
    fs::File::create(&output)
        .unwrap()
        .set_len(MAX_PUBLICATION_BYTES as u64 + 1)
        .unwrap();
    rejected(site.call(COMPARE, &read, initial.as_bytes()), 2);
    fs::write(&output, initial.replace("private-3", "private-4")).unwrap();
    rejected(site.call(COMPARE, &read, initial.as_bytes()), 3);
    assert_eq!(publication(&site.path), initial);
}

#[test]
fn comparison_rejects_a_borrowed_name_or_a_saved_pair_inside_the_private_slots() {
    let site = Site::new(3);
    let initial = publication(&site.path);
    let path = site.root.join("inside.tsv");
    fs::write(&path, &initial).unwrap();
    let compare = |p: &std::path::Path| {
        site.call(COMPARE, &["--input", p.to_str().unwrap(), "interrupt"], b"")
    };
    rejected(compare(&path), 2);
    assert_eq!(fs::read_to_string(&path).unwrap(), initial);
    let previous = site.path.with_file_name("held.tsv");
    let other = site.path.with_file_name("other.tsv");
    fs::rename(&path, &previous).unwrap();
    fs::hard_link(&previous, &other).unwrap();
    rejected(compare(&other), 2);
    rejected(compare(&previous), 2);
    assert_eq!(fs::read_to_string(&other).unwrap(), initial);
    assert_eq!(fs::read_to_string(&previous).unwrap(), initial);
    assert_eq!(publication(&site.path), initial);
}
