use super::{shared_site, Site};
use biolab_core::queue::history::HistoryError;
use biolab_core::queue::scratch::{
    check_recovery_decision_from_file, RecoveryAction, RecoveryCapture, RecoveryMatch,
    RecoveryPlan, RecoveryStage,
};
use biolab_core::recovery::AttemptId;
use std::fs;
use std::path::Path;

fn capture(site: &Site, target: &Path) -> RecoveryCapture {
    RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Interrupt)
        .unwrap()
        .preserve_before(target)
        .unwrap()
}

fn initial(site: &Site) -> Vec<u8> {
    let (a, b) = site.pair();
    [a.as_slice(), b"===\n", &b].concat()
}

#[test]
fn the_private_copy_is_exclusive_before_any_interruption_and_stays_with_its_plan() {
    let _capacity = crate::scratch::capacity();
    let site = Site::running();
    let target = site.path.with_file_name("before.tsv");
    let before = initial(&site);
    let first = capture(&site, &target);
    let competing = capture(&site, &target);
    assert!(!target.exists());
    assert_eq!(first.plan().before().running, 1);
    let ready = first.save().unwrap();
    assert_eq!(fs::read(&target).unwrap(), before);
    assert!(matches!(
        competing.save(),
        Err(HistoryError::DestinationChanged)
    ));
    assert_eq!(initial(&site), before);
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let meta = fs::metadata(&target).unwrap();
        assert_eq!((meta.nlink(), meta.mode() & 0o077), (1, 0));
    }
    let report = || {
        check_recovery_decision_from_file(
            &site.path,
            &site.root,
            &target,
            RecoveryAction::Interrupt,
        )
        .unwrap()
        .unwrap()
    };
    assert_eq!(report().outcome, RecoveryMatch::Unchanged);
    let result = ready.record().unwrap();
    assert_eq!(result.newly_interrupted, 1);
    let after = report();
    assert_eq!(after.outcome, RecoveryMatch::Applied);
    assert_eq!(after.current, result.after);
    assert_eq!(fs::read(target).unwrap(), before);
}

#[test]
fn changing_the_source_or_destination_folder_during_review_writes_neither_copy_nor_decision() {
    let _capacity = crate::scratch::capacity();
    for source in [false, true] {
        let site = Site::running();
        let folder = site.path.with_file_name("folder");
        let target = folder.join("before.tsv");
        let moved = site.path.with_file_name("moved");
        fs::create_dir(&folder).unwrap();
        let pending = capture(&site, &target);
        let changed = if source { &site.root } else { &folder };
        fs::rename(changed, &moved).unwrap();
        fs::create_dir(changed).unwrap();
        let files = site.pair();
        assert!(pending.save().is_err());
        assert_eq!(site.pair(), files);
        for dir in [folder, moved, site.root.clone()] {
            assert!(fs::read_dir(dir).unwrap().next().is_none());
        }
    }
}

#[test]
fn replacement_relink_or_edit_after_saving_blocks_even_the_opening_interruption() {
    let _capacity = crate::scratch::capacity();
    for change in ["gone", "copy", "relink", "edited", "parent"] {
        let site = Site::running();
        let folder = site.path.with_file_name("folder");
        fs::create_dir(&folder).unwrap();
        let target = folder.join("before.tsv");
        let kept = site.path.with_file_name("other.tsv");
        let ready = capture(&site, &target).save().unwrap();
        let queue = site.pair();
        let contents = fs::read(&target).unwrap();
        match change {
            "gone" => fs::rename(&target, &kept).unwrap(),
            "copy" => {
                fs::rename(&target, &kept).unwrap();
                fs::write(&target, &contents).unwrap();
            }
            "relink" => fs::hard_link(&target, &kept).unwrap(),
            "edited" => fs::write(&target, b"alterado").unwrap(),
            "parent" => {
                // O Windows pode impedir a mudança de uma pasta com um
                // filho aberto. Conservar o mesmo filho na nova pasta.
                let original = site.path.with_file_name("original.tsv");
                fs::rename(&target, &original).unwrap();
                fs::rename(&folder, &kept).unwrap();
                fs::create_dir(&folder).unwrap();
                fs::rename(&original, &target).unwrap();
            }
            _ => unreachable!(),
        }
        let failure = ready.record().unwrap_err();
        assert_eq!(failure.stage, RecoveryStage::Preparation);
        assert_eq!(failure.newly_interrupted, 0);
        assert_eq!(site.pair(), queue);
        if change == "edited" {
            assert_eq!(fs::read(&target).unwrap(), b"alterado");
        } else if change != "gone" {
            assert_eq!(fs::read(&target).unwrap(), contents);
        }
        if kept.is_file() {
            assert_eq!(fs::read(&kept).unwrap(), contents);
        }
    }
}

#[test]
fn a_concurrent_recovery_prevents_an_outdated_copy_and_keeps_a_published_one() {
    let _capacity = crate::scratch::capacity();
    for already_saved in [false, true] {
        let site = Site::running();
        let target = site.path.with_file_name("before.tsv");
        let before = initial(&site);
        let pending = capture(&site, &target);
        let other =
            RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Interrupt).unwrap();
        if already_saved {
            let ready = pending.save().unwrap();
            other.record().unwrap();
            let after = site.pair();
            assert!(ready.record().is_err());
            assert_eq!(site.pair(), after);
            assert_eq!(fs::read(&target).unwrap(), before);
        } else {
            other.record().unwrap();
            let after = site.pair();
            assert!(matches!(pending.save(), Err(HistoryError::CurrentChanged)));
            assert_eq!(site.pair(), after);
            assert!(!target.exists());
        }
    }
}

#[test]
fn shared_storage_excludes_both_subtrees_and_never_uses_a_copy_to_authorise_retry() {
    let _capacity = crate::scratch::capacity();
    let (site, _contract, mut store) = shared_site();
    let attempt = store.start(&[1]).unwrap().pop().unwrap();
    drop(store);
    let id = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    assert_eq!(attempt.id(), id);
    let active = site.pair();
    let prepare = |action| RecoveryPlan::prepare(&site.path, &site.root, action).unwrap();
    for folder in [
        &site.root,
        &site.root.join("slots"),
        &site.root.join("delivery"),
    ] {
        assert!(prepare(RecoveryAction::Interrupt)
            .preserve_before(&folder.join("before.tsv"))
            .is_err());
        assert!(!folder.join("before.tsv").exists());
    }
    let target = site.path.with_file_name("approved.tsv");
    assert!(prepare(RecoveryAction::RetryWatched(&[id]))
        .preserve_before(&target)
        .is_err());
    assert!(!target.exists());
    assert_eq!(site.pair(), active);
    let ready = capture(&site, &target).save().unwrap();
    assert_eq!(fs::read(&target).unwrap(), initial(&site));
    let result = ready.record().unwrap();
    assert_eq!((result.after.interrupted, result.after.queued), (1, 1));
    let comparison = check_recovery_decision_from_file(
        &site.path,
        &site.root,
        &target,
        RecoveryAction::Interrupt,
    )
    .unwrap()
    .unwrap();
    assert_eq!(comparison.outcome, RecoveryMatch::Applied);
    assert_eq!(comparison.current, result.after);
}
