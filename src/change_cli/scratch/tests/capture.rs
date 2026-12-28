use super::{check, preview, record, Site, AFTER_WRITE};
use std::fs;
use std::io;

const REQUEST: &[&str] = &["resolve", "hold/1/1", "abandon/2/1", "cancel-waiting/3/0"];
const CONSENT: &[u8] = b"INTERROMPER 2\nDESISTIR 1\nCANCELAR EM ESPERA 1\n";

fn with_file<'a>(flag: &'a str, path: &'a std::path::Path) -> Vec<&'a str> {
    let mut args = vec![flag, path.to_str().unwrap()];
    args.extend_from_slice(REQUEST);
    args
}

#[test]
fn preview_and_comparison_share_the_same_selection_without_disclosing_the_copy() {
    let site = Site::new(2);
    let initial = site.pair();
    let target = site.path.with_file_name("before private.tsv");
    let save = with_file("--save-before", &target);
    let summary = preview(site.args(&save)).unwrap();
    assert_eq!(summary, preview(site.args(REQUEST)).unwrap());
    assert!(!target.exists());
    let (code, text) = site.run(&save, CONSENT);
    assert_eq!(code, 0);
    assert!(text.contains("cópia privada"));
    assert!(!text.contains("before private"));
    assert_eq!(fs::read(&target).unwrap(), initial);
    let final_pair = site.pair();
    assert_ne!(initial, final_pair);
    let checked = check(site.args(&with_file("--input", &target)), &mut io::empty()).unwrap();
    assert_eq!(
        checked,
        check(site.args(REQUEST), &mut initial.as_slice()).unwrap()
    );
    assert!(checked.contains(r#""decision_match":"applied""#));
    assert!(!checked.contains("secret-") && !checked.contains("private"));
    assert_eq!(site.pair(), final_pair);
    assert_eq!(fs::read(target).unwrap(), initial);
}

struct InterruptedTerminal<'a> {
    prompt: usize,
    when: usize,
    action: &'a mut dyn FnMut() -> io::Result<()>,
}

impl io::Write for InterruptedTerminal<'_> {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        Ok(data.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        self.prompt += 1;
        if self.prompt == self.when {
            (self.action)()?;
        }
        Ok(())
    }
}

#[test]
fn the_operator_can_compare_the_exact_initial_pair_after_losing_the_terminal_receipt() {
    for when in 1..=4 {
        let site = Site::new(2);
        let initial = site.pair();
        let target = site.path.with_file_name("before private.tsv");
        let save = with_file("--save-before", &target);
        let mut errors = Vec::new();
        let mut input = CONSENT;
        let code = record(
            site.args(&save),
            true,
            &mut input,
            &mut InterruptedTerminal {
                prompt: 0,
                when,
                action: &mut || Err(io::Error::other("terminal fechado")),
            },
            &mut errors,
        );
        let diagnostic = String::from_utf8(errors).unwrap();
        assert!(!diagnostic.contains("private") && !diagnostic.contains("secret-"));
        if when < 4 {
            assert_eq!(code, 1);
            assert!(!target.exists());
            assert_eq!(site.pair(), initial);
        } else {
            assert_eq!(code, AFTER_WRITE);
            assert_eq!(fs::read(&target).unwrap(), initial);
            let applied = site.pair();
            let result =
                check(site.args(&with_file("--input", &target)), &mut io::empty()).unwrap();
            assert!(result.contains(r#""decision_match":"applied""#));
            assert_ne!(site.run(&save, CONSENT).0, 0);
            assert_eq!(site.pair(), applied);
            assert_eq!(fs::read(&target).unwrap(), initial);
        }
    }
}

#[test]
fn a_new_destination_at_the_final_prompt_preserves_the_unrelated_file_and_queue() {
    let site = Site::new(2);
    let initial = site.pair();
    let target = site.path.with_file_name("before private.tsv");
    let mut errors = Vec::new();
    let mut input = CONSENT;
    let code = record(
        site.args(&with_file("--save-before", &target)),
        true,
        &mut input,
        &mut InterruptedTerminal {
            prompt: 0,
            when: 3,
            action: &mut || {
                assert!(!target.exists());
                fs::write(&target, b"existing")
            },
        },
        &mut errors,
    );
    assert_eq!(code, 3);
    assert_eq!(site.pair(), initial);
    assert_eq!(fs::read(&target).unwrap(), b"existing");
    let diagnostic = String::from_utf8(errors).unwrap();
    assert!(diagnostic.contains("não foi alterada"));
    assert!(!diagnostic.contains("private") && !diagnostic.contains("secret-"));
}

#[test]
fn no_copy_or_queue_update_precedes_the_last_valid_confirmation() {
    let site = Site::new(2);
    let initial = site.pair();
    let target = site.path.with_extension("before.tsv");
    let args = with_file("--save-before", &target);
    for reply in [
        &b"q\n"[..],
        b"INTERROMPER 2\nq\n",
        b"INTERROMPER 2\nDESISTIR 1\nq\n",
        b"INTERROMPER 2\nDESISTIR 1\n",
        b"INTERROMPER 2\nDESISTIR 1\nCANCELAR 1\n",
    ] {
        assert_eq!(site.run(&args, reply).0, 4);
        assert!(!target.exists());
        assert_eq!(site.pair(), initial);
    }
}

#[test]
fn the_copy_includes_both_images_and_cannot_replace_the_publication_confirmation() {
    use biolab_core::queue::scratch::{review_publication, Publication, ScratchQueue};
    let site = Site::new(1);
    let checkpoint = site.path.with_extension("checkpoint.lock");
    let before = fs::read_to_string(&checkpoint).unwrap();
    let _original = fs::File::open(&site.path).unwrap();
    drop(ScratchQueue::open(&site.path, &site.root).unwrap());
    let settled = fs::read_to_string(&checkpoint).unwrap();
    let (_, after) = settled.split_once('\n').unwrap();
    fs::write(&checkpoint, format!("{before}{after}")).unwrap();
    let pending = site.pair();
    let target = site.path.with_file_name("pending.tsv");
    let save = ["--save-before", target.to_str().unwrap(), "settle"];
    assert_eq!(site.run(&save, b"CONSERVAR ANTERIOR\n").0, 4);
    assert!(!target.exists());
    assert_eq!(site.pair(), pending);
    assert_eq!(site.run(&save, b"CONSERVAR NOVA\n").0, 0);
    let archived = fs::read(&target).unwrap();
    assert_eq!(archived, pending);
    let reviewed = review_publication(&archived).unwrap().unwrap();
    assert_eq!(reviewed.summary.publication, Publication::After);
    assert!(reviewed.change.is_some());
    assert_eq!(fs::read_to_string(checkpoint).unwrap(), settled);
    let read = ["--input", target.to_str().unwrap(), "settle"];
    let result = check(site.args(&read), &mut io::empty()).unwrap();
    assert!(result.contains(r#""decision_match":"applied""#));
}

#[test]
fn existing_or_unsafe_destinations_never_silently_run_the_original_decision() {
    let site = Site::new(2);
    let initial = site.pair();
    let existing = site.path.with_extension("before.tsv");
    fs::write(&existing, b"preserve").unwrap();
    let linked = site.path.with_extension("linked.tsv");
    fs::hard_link(&existing, &linked).unwrap();
    for target in [
        existing.clone(),
        linked,
        site.root.join("inside.tsv"),
        site.path.with_extension("html"),
        site.path.with_file_name("missing").join("new.tsv"),
        site.path.clone(),
    ] {
        let args = with_file("--save-before", &target);
        assert!(preview(site.args(&args)).is_err());
        assert_ne!(site.run(&args, CONSENT).0, 0);
        assert_eq!(site.pair(), initial);
        assert_eq!(fs::read(&existing).unwrap(), b"preserve");
        assert!(fs::read_dir(&site.root).unwrap().next().is_none());
    }
}
