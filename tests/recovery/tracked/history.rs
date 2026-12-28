//! Caminho local, com e sem abertura da fila e com trocas reais de ficheiros.
use super::{plan, Fixture, Queue, State, EMPTY, OWNER_MARKER};
use biolab_core::queue::{
    history::{AreaObservation, Capture, HistoryError, RecoveryHistory},
    AreaStatus,
};
use std::fs;

fn inspect(raw: &str, f: &Fixture) -> Result<RecoveryHistory, HistoryError> {
    RecoveryHistory::parse(raw.as_bytes())?.inspect_current(&f.path, &f.areas)
}

fn extend(raw: &str, decision: &str, f: &Fixture) -> Result<String, HistoryError> {
    Capture::After {
        previous: raw.as_bytes(),
        decision,
    }
    .from_path(&f.path, &f.areas)
}

#[test]
fn operator_attaches_a_complete_history_without_writing_during_review() {
    use biolab_core::queue::{history::read_history_file, ChangeReview, QueueChange};
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    let paths = f.folders();
    let initial = f.bytes();
    drop(queue);
    let output = f.path.with_file_name("revisão inicial.tsv");
    let next = f.path.with_file_name("revisão final.tsv");
    let interrupt = || {
        ChangeReview::prepare(&f.path, &f.areas, QueueChange::InterruptRunning)
            .unwrap()
            .with_history(None, &output)
            .unwrap()
    };
    let entries = || fs::read_dir(f.path.parent().unwrap()).unwrap().count();
    let count = entries();
    drop(interrupt());
    assert_eq!(f.bytes(), initial);
    assert_eq!(entries(), count);
    interrupt().record().unwrap();
    let first = read_history_file(&output).unwrap();
    assert_eq!(entries(), count + 1);
    let summary = RecoveryHistory::parse(&first)
        .unwrap()
        .inspect_current(&f.path, &f.areas)
        .unwrap();
    assert_eq!(summary.steps()[0].interrupted, 2);
    let review =
        ChangeReview::prepare(&f.path, &f.areas, QueueChange::CancelInterrupted(&[(2, 1)]))
            .unwrap()
            .with_history(Some(&output), &next)
            .unwrap();
    assert!(!next.try_exists().unwrap());
    review.record().unwrap();
    let last = read_history_file(&next).unwrap();
    let reviewed = RecoveryHistory::parse(&last)
        .unwrap()
        .inspect_current(&f.path, &f.areas)
        .unwrap();
    assert_eq!(reviewed.steps().len(), 2);
    assert_eq!(reviewed.attempts()[0].current, State::Interrupted);
    assert_eq!(reviewed.attempts()[1].cancelled_at, Some(2));
    assert_eq!(reviewed.pending(), 2);
    assert_eq!(read_history_file(&output).unwrap(), first);
    assert_eq!(entries(), count + 2);
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        assert_eq!(fs::metadata(&next).unwrap().permissions().mode() & 0o077, 0);
    }
}

#[test]
fn recreating_the_capture_or_destination_after_removal_requires_a_new_decision() {
    use biolab_core::queue::{history::save_capture, ChangeError, ChangeReview, QueueChange};
    let (f, mut queue) = Fixture::new();
    let _guards = f.pair(&mut queue);
    let before = f.bytes();
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    drop(queue);
    let prior = f.path.with_extension("tsv");
    let dir = f.path.with_file_name("reports");
    let retired = f.path.with_file_name("retired");
    fs::create_dir(&dir).unwrap();
    let output = dir.join("new.tsv");
    save_capture(&prior, initial.as_bytes()).unwrap();
    let prepare = || {
        ChangeReview::prepare(&f.path, &f.areas, QueueChange::InterruptRunning)
            .unwrap()
            .with_history(Some(&prior), &output)
            .unwrap()
    };
    let review = prepare();
    fs::rename(&prior, &retired).unwrap();
    fs::remove_file(&retired).unwrap();
    fs::write(&prior, &initial).unwrap();
    assert!(matches!(
        review.record(),
        Err(ChangeError::History(HistoryError::InputChanged))
    ));
    assert_eq!(f.bytes(), before);
    assert!(!output.exists());
    let review = prepare();
    fs::rename(&dir, &retired).unwrap();
    fs::remove_dir(&retired).unwrap();
    fs::create_dir(&dir).unwrap();
    assert!(matches!(
        review.record(),
        Err(ChangeError::History(HistoryError::DestinationChanged))
    ));
    assert_eq!(f.bytes(), before);
    assert!(!output.exists());
    assert_eq!(fs::read(&prior).unwrap(), initial.as_bytes());
    prepare().record().unwrap();
    assert!(output.is_file());
    assert_ne!(f.bytes(), before);
}

#[test]
fn changed_capture_or_destination_during_review_aborts_before_altering_the_queue() {
    use biolab_core::queue::{history::save_capture, ChangeReview, QueueChange};
    let (f, mut queue) = Fixture::new();
    let _guards = f.pair(&mut queue);
    let before = f.bytes();
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    drop(queue);
    let prior = f.path.with_extension("tsv");
    save_capture(&prior, initial.as_bytes()).unwrap();
    let folder = f.path.with_file_name("reports");
    let old = f.path.with_file_name("original");
    let output = folder.join("second.tsv");
    fs::create_dir(&folder).unwrap();
    let prepare = || {
        ChangeReview::prepare(&f.path, &f.areas, QueueChange::InterruptRunning)
            .unwrap()
            .with_history(Some(&prior), &output)
            .unwrap()
    };
    let review = prepare();
    fs::rename(&prior, &old).unwrap();
    fs::copy(&old, &prior).unwrap();
    assert!(review.record().is_err());
    assert_eq!(f.bytes(), before);
    fs::remove_file(&prior).unwrap();
    fs::rename(&old, &prior).unwrap();
    let review = prepare();
    fs::write(&prior, initial.replace("fixture", "variant")).unwrap();
    assert!(review.record().is_err());
    assert_eq!(f.bytes(), before);
    fs::write(&prior, &initial).unwrap();
    let review = prepare();
    fs::rename(&folder, &old).unwrap();
    fs::create_dir(&folder).unwrap();
    assert!(review.record().is_err());
    assert_eq!(f.bytes(), before);
    assert!(fs::read_dir(&old).unwrap().next().is_none());
    assert!(fs::read_dir(&folder).unwrap().next().is_none());
    let review = prepare();
    fs::write(&output, b"other").unwrap();
    assert!(review.record().is_err());
    assert_eq!(fs::read(&output).unwrap(), b"other");
    assert_eq!(f.bytes(), before);
    assert_eq!(fs::read_dir(&folder).unwrap().count(), 1);
}

#[test]
fn archive_files_reject_existing_paths_links_unsafe_areas_and_non_documents() {
    use biolab_core::queue::history::{read_history_file, save_capture};
    let (f, mut queue) = Fixture::new();
    let _guards = f.pair(&mut queue);
    let current = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    let first = f.path.with_extension("tsv");
    let alias = f.path.with_extension("alias.tsv");
    let save = |path: &std::path::Path| save_capture(path, current.as_bytes());
    assert!(save_capture(&first, b"private").is_err());
    assert!(!first.try_exists().unwrap());
    for destination in [
        f.areas.join("unsafe.tsv"),
        f.folders()[0].join("unsafe.tsv"),
        f.path.with_extension("lock.tsv."),
        f.path.with_file_name("Con.tsv"),
        f.path.with_file_name("CONOUT$.tsv"),
        f.path.with_file_name("com1.private.tsv"),
        f.path.with_file_name("LpT³.tsv"),
        f.path.with_file_name("aux .tsv"),
        f.path.with_file_name("queue:other.tsv"),
        f.path.with_extension("html"),
        f.path.with_extension("lock"),
    ] {
        assert!(save(&destination).is_err());
    }
    save(&first).unwrap();
    assert_eq!(save(&first), Err(HistoryError::DestinationChanged));
    fs::hard_link(&first, &alias).unwrap();
    assert!(read_history_file(&first).is_err());
    assert!(read_history_file(&alias).is_err());
    fs::remove_file(&alias).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        symlink(&first, &alias).unwrap();
        assert!(read_history_file(&alias).is_err());
        assert!(save(&alias).is_err());
        fs::remove_file(&alias).unwrap();
        symlink(f.path.with_extension("missing"), &alias).unwrap();
        assert!(save(&alias).is_err());
        assert!(fs::symlink_metadata(&alias)
            .unwrap()
            .file_type()
            .is_symlink());
    }
    assert_eq!(read_history_file(&first).unwrap(), current.as_bytes());
    assert_eq!(f.snapshot().binding_count(), 2);
}

#[test]
fn capture_and_live_comparison_do_not_interrupt_running_jobs_or_create_a_missing_lock() {
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    let original = f.bytes();
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    assert!(matches!(
        Capture::Begin.from_path(&f.path, &f.areas),
        Err(HistoryError::Unavailable)
    ));
    assert!(matches!(
        inspect(&initial, &f),
        Err(HistoryError::Unavailable)
    ));
    assert!(queue
        .jobs()
        .iter()
        .take(2)
        .all(|j| j.state == State::Running));
    drop(queue);
    assert_eq!(
        Capture::Begin.from_path(&f.path, &f.areas).unwrap(),
        initial
    );
    let live = inspect(&initial, &f).unwrap();
    assert!(live.steps().is_empty());
    assert_eq!(live.local().unwrap().matching, 2);
    assert_eq!(f.bytes(), original);
    assert_eq!(
        extend(&initial, "interrupt", &f),
        Err(HistoryError::DifferentStorage(1))
    );
    let lock = f.path.with_extension("lock");
    fs::rename(&lock, f.path.with_extension("saved")).unwrap();
    assert!(matches!(
        Capture::Begin.from_path(&f.path, &f.areas),
        Err(HistoryError::Unavailable)
    ));
    assert!(matches!(
        inspect(&initial, &f),
        Err(HistoryError::Unavailable)
    ));
    assert!(!lock.try_exists().unwrap());
    assert_eq!(f.bytes(), original);
}

#[test]
fn captures_detect_identical_copies_of_the_queue_lock_and_parent_directory() {
    let (f, mut queue) = Fixture::new();
    let _owners = f.pair(&mut queue);
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    drop(queue);
    let lock = f.path.with_extension("lock");
    let other = f.path.with_extension("other");
    fs::create_dir(&other).unwrap();
    for original in [&lock, &f.path] {
        let saved = original.with_extension("saved");
        fs::rename(original, &saved).unwrap();
        fs::copy(&saved, original).unwrap();
        assert!(matches!(
            inspect(&initial, &f),
            Err(HistoryError::CurrentChanged)
        ));
        fs::remove_file(original).unwrap();
        fs::rename(&saved, original).unwrap();
        assert!(inspect(&initial, &f).is_ok());
    }
    let relocated = other.join("queue");
    fs::rename(&f.path, &relocated).unwrap();
    fs::rename(&lock, relocated.with_extension("lock")).unwrap();
    assert!(matches!(
        RecoveryHistory::parse(initial.as_bytes())
            .unwrap()
            .inspect_current(&relocated, &f.areas),
        Err(HistoryError::CurrentChanged)
    ));
    assert!(Capture::Begin.from_path(&relocated, &other).is_err());
    fs::rename(&relocated, &f.path).unwrap();
    fs::rename(relocated.with_extension("lock"), &lock).unwrap();
    let saved = lock.with_extension("original");
    fs::rename(&lock, &saved).unwrap();
    fs::copy(&saved, &lock).unwrap();
    drop(Queue::open_tracked(&f.path).unwrap());
    assert_eq!(
        extend(&initial, "interrupt", &f),
        Err(HistoryError::DifferentStorage(1))
    );
    fs::remove_file(&lock).unwrap();
    fs::rename(saved, &lock).unwrap();
    let interrupted = extend(&initial, "interrupt", &f).unwrap();
    assert!(inspect(&interrupted, &f).is_ok());
}

#[test]
fn live_history_distinguishes_retained_areas_old_names_and_unassigned_entries() {
    let (f, mut queue) = Fixture::new();
    let [mut a, mut b] = f.pair(&mut queue);
    let c = queue.get(3).unwrap().clone();
    let mut lost = queue.start_custodied(&c, &f.areas, plan()).unwrap();
    lost.write_output(&queue, "out/item", b"old").unwrap();
    drop(lost);
    let paths = f.folders();
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let interrupted = Capture::After {
        previous: initial.as_bytes(),
        decision: "interrupt",
    }
    .from_queue(&queue, &f.areas)
    .unwrap();
    queue.cancel_reviewed(&f.snapshot(), &[2, 3]).unwrap();
    let cancelled = Capture::After {
        previous: interrupted.as_bytes(),
        decision: "cancel\t3/1\t2/1",
    }
    .from_queue(&queue, &f.areas)
    .unwrap();
    queue
        .reconcile_custodied(
            vec![(a.recovery(&queue).unwrap(), EMPTY)],
            vec![(b.terminal(&queue).unwrap(), EMPTY)],
        )
        .unwrap();
    drop(queue);
    let archived = extend(&cancelled, "reconcile\tfinish/2/1\tretry/1/1", &f).unwrap();
    assert!(matches!(
        inspect(&cancelled, &f),
        Err(HistoryError::CurrentChanged)
    ));
    let parsed = RecoveryHistory::parse(archived.as_bytes()).unwrap();
    assert_eq!(parsed.steps()[1].cancelled, 2);
    assert_eq!(parsed.pending(), 1);
    assert!(parsed.local().is_none());
    let visible = f.bytes();
    let live = inspect(&archived, &f).unwrap();
    assert_eq!(live.local().unwrap().matching, 1);
    assert_eq!(
        live.attempts()[1].observation,
        Some(AreaObservation::FormerNameNotSeen)
    );
    fs::create_dir(&paths[1]).unwrap();
    fs::write(paths[1].join("private"), b"never read").unwrap();
    fs::create_dir(f.areas.join("attempt-1-2-b")).unwrap();
    fs::write(f.areas.join("unclassified"), b"keep").unwrap();
    fs::rename(paths[2].join(OWNER_MARKER), paths[2].join("saved")).unwrap();
    let live = inspect(&archived, &f).unwrap();
    let report = live.local().unwrap();
    assert_eq!(
        (
            report.former_names_seen,
            report.other_unassigned,
            report.unclassified_entries
        ),
        (1, 1, 1)
    );
    assert_eq!((report.matching, report.attention), (0, 1));
    assert_eq!(
        live.attempts()[0].observation,
        Some(AreaObservation::FormerNameNotSeen)
    );
    assert_eq!(
        live.attempts()[1].observation,
        Some(AreaObservation::FormerNameSeen)
    );
    assert_eq!(
        live.attempts()[2].observation,
        Some(AreaObservation::Pending(AreaStatus::MarkerMissing))
    );
    assert_eq!(fs::read(paths[1].join("private")).unwrap(), b"never read");
    assert_eq!(fs::read(paths[2].join("out/item")).unwrap(), b"old");
    assert_eq!(f.bytes(), visible);
}

#[test]
fn omitted_steps_different_targets_and_changed_unselected_jobs_never_extend_a_capture() {
    let (f, mut queue) = Fixture::new();
    let _guards = f.pair(&mut queue);
    let first = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let second = Capture::After {
        previous: first.as_bytes(),
        decision: "interrupt",
    }
    .from_queue(&queue, &f.areas)
    .unwrap();
    queue.cancel_reviewed(&f.snapshot(), &[1]).unwrap();
    drop(queue);
    let before = f.bytes();
    assert!(extend(&first, "interrupt", &f).unwrap_err().is_conflict());
    assert!(extend(&second, "cancel\t2/1", &f)
        .unwrap_err()
        .is_conflict());
    assert!(extend(&second, "cancel\t1/1\t2/1", &f)
        .unwrap_err()
        .is_conflict());
    let third = extend(&second, "cancel\t1/1", &f).unwrap();
    assert_eq!(f.bytes(), before);
    // Duas substituições podem devolver o mesmo inode da terceira captura.
    // Mantê-lo vivo para isolar a divergência da tarefa do conflito de armazenamento.
    let original = fs::File::open(&f.path).unwrap();
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    queue.cancel_reviewed(&f.snapshot(), &[2]).unwrap();
    queue.submit("extra", "fixture").unwrap();
    drop(queue);
    let result = extend(&third, "cancel\t2/1", &f);
    drop(original);
    assert!(
        matches!(
            result,
            Err(HistoryError::DifferentJob {
                step: 3,
                job_id: 4,
                ..
            })
        ),
        "{result:?}"
    );
}

#[test]
fn unchanged_storage_identity_blocks_a_valid_step_even_if_contents_match() {
    let (f, mut queue) = Fixture::new();
    let _guards = f.pair(&mut queue);
    let first = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    drop(queue);
    let original = f.path.with_extension("before");
    fs::rename(&f.path, &original).unwrap();
    fs::copy(&original, &f.path).unwrap();
    drop(Queue::open_tracked(&f.path).unwrap());
    let interrupted = f.bytes();
    assert!(extend(&first, "interrupt", &f).is_ok());

    // Mesmos bytes válidos com a identidade anterior. Simula a reutilização
    // sem depender da ordem de alocação do sistema de ficheiros.
    fs::write(&original, &interrupted).unwrap();
    fs::remove_file(&f.path).unwrap();
    fs::rename(&original, &f.path).unwrap();
    assert_eq!(
        extend(&first, "interrupt", &f),
        Err(HistoryError::DifferentStorage(1))
    );
    assert_eq!(f.bytes(), interrupted);
    assert_eq!(f.snapshot().binding_count(), 2);
}

#[test]
fn an_exact_history_with_a_real_release_cannot_prove_retention_since_an_earlier_step() {
    use biolab_core::queue::history::{check_recovery_hold, save_capture};
    let (f, mut queue) = Fixture::new();
    let [mut first, second] = f.pair(&mut queue);
    let initial = Capture::Begin.from_queue(&queue, &f.areas).unwrap();
    let reference = f.path.with_extension("before.tsv");
    save_capture(&reference, initial.as_bytes()).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let interrupted = Capture::After {
        previous: initial.as_bytes(),
        decision: "interrupt",
    }
    .from_queue(&queue, &f.areas)
    .unwrap();
    let capture = first.recovery(&queue).unwrap();
    queue.recover_custodied(vec![(capture, EMPTY)]).unwrap();
    drop(queue);
    let released = extend(&interrupted, "reconcile\tretry/1/1", &f).unwrap();
    let released_path = f.path.with_extension("released.tsv");
    save_capture(&released_path, released.as_bytes()).unwrap();
    drop(second);
    let output = f.path.with_extension("output.tsv");
    let review = biolab_core::queue::ChangeReview::prepare(
        &f.path,
        &f.areas,
        biolab_core::queue::QueueChange::CancelInterrupted(&[(2, 1)]),
    )
    .unwrap();
    review
        .with_history(Some(&released_path), &output)
        .unwrap()
        .record()
        .unwrap();
    let saved = f.bytes();
    let check =
        |base: &std::path::Path| check_recovery_hold(base, &output, &f.path, &f.areas, &[(2, 1)]);
    assert_eq!(check(&reference), Err(HistoryError::HoldConflict));
    let report = check(&released_path).unwrap();
    assert_eq!((report.previous_steps, report.new_steps), (2, 1));
    assert_eq!((report.newly_interrupted, report.newly_cancelled), (0, 1));
    assert_eq!((report.pending_terminal, report.retained_bindings), (1, 1));
    assert_eq!(f.bytes(), saved);
}
