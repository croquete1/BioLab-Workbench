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
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    queue.cancel_reviewed(&f.snapshot(), &[2]).unwrap();
    queue.submit("extra", "fixture").unwrap();
    drop(queue);
    assert!(matches!(
        extend(&third, "cancel\t2/1", &f),
        Err(HistoryError::DifferentJob {
            step: 3,
            job_id: 4,
            ..
        })
    ));
}
