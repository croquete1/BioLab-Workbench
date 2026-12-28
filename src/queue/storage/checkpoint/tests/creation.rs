//! A morte por exit não executa Drop. Nenhum processo seguinte pode
//! converter o marcador provisório em autorização para uma fila vazia.
use super::{run_child, ScratchQueue, TaskWorkspace, CHILD};
use crate::queue::{LockGuard, Queue, INITIAL_MARKER, LOCK_MARKER};
use std::cell::Cell;
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;
use std::process;

const CASE: &str = "queue::storage::checkpoint::tests::creation::a_crash_at_each_creation_boundary_never_exposes_an_unconfirmed_queue";

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in crate::queue::storage) enum Creation {
    Staged,
    Registered,
    Visible,
}

thread_local! {
    static STOP: Cell<Option<Creation>> = const { Cell::new(None) };
}

pub(in crate::queue::storage) fn boundary(point: Creation) {
    if STOP.get() == Some(point) {
        process::exit(76);
    }
}

fn child(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", CASE]));
    STOP.set(match point {
        "staged" => Some(Creation::Staged),
        "registered" => Some(Creation::Registered),
        "visible" => Some(Creation::Visible),
        "confirmed" => None,
        _ => panic!("fase desconhecida"),
    });
    let _store = ScratchQueue::create(Path::new("queue"), Path::new("slots")).unwrap();
    process::exit(77)
}

fn files(directory: &Path) -> BTreeMap<String, Vec<u8>> {
    fs::read_dir(directory)
        .unwrap()
        .filter_map(|entry| {
            let entry = entry.unwrap();
            let name = entry.file_name().into_string().unwrap();
            name.starts_with("queue")
                .then(|| (name, fs::read(entry.path()).unwrap()))
        })
        .collect()
}

#[test]
fn a_crash_at_each_creation_boundary_never_exposes_an_unconfirmed_queue() {
    if let Ok(point) = std::env::var(CHILD) {
        child(&point)
    }
    for point in ["staged", "registered", "visible", "confirmed"] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "first-write").unwrap();
        let dir = owner.path();
        let path = dir.join("queue");
        let root = dir.join("slots");
        fs::create_dir(&root).unwrap();
        let confirmed = point == "confirmed";
        assert_eq!(
            run_child(CASE, point, dir),
            Some(if confirmed { 77 } else { 76 })
        );
        let copy = files(dir);
        assert_eq!(
            copy.contains_key("queue"),
            matches!(point, "visible" | "confirmed")
        );
        assert_eq!(
            copy.contains_key("queue.checkpoint.lock"),
            point != "staged"
        );
        assert_eq!(copy.len(), 3);
        assert_eq!(
            copy["queue.lock"],
            if confirmed {
                LOCK_MARKER
            } else {
                INITIAL_MARKER
            }
        );
        assert!(Queue::open(&path).is_err());
        assert!(Queue::review_reopening(&path).is_err());
        assert!(Queue::create_simple(&path).is_err());
        assert!(Queue::open_tracked(&path).is_err());
        assert!(Queue::create_tracked(&path, &root).is_err());
        assert!(ScratchQueue::create(&path, &root).is_err());
        if confirmed {
            let mut queue = ScratchQueue::open(&path, &root).unwrap();
            assert!(queue.jobs().is_empty());
            assert_eq!(queue.submit(&["first", "first"]).unwrap(), [1, 1]);
            drop(queue);
            let restored = ScratchQueue::open(&path, &root).unwrap();
            assert_eq!(restored.jobs().len(), 1);
            drop(restored);
        } else {
            assert!(ScratchQueue::open(&path, &root).is_err());
            assert!(super::review_reopening(&path, &root).is_err());
            assert_eq!(files(dir), copy);
        }
        owner.finish().unwrap();
    }
}

#[test]
fn the_creator_never_upgrades_a_divergent_marker_or_resumes_it_after_reopening() {
    use std::io::{Seek, Write};
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "marker").unwrap();
    let path = owner.path().join("queue");
    let mut lock = LockGuard::fresh(&path).unwrap();
    let mut foreign = INITIAL_MARKER.to_vec();
    foreign[0] = b'X';
    let mut writer = lock.file.as_ref();
    writer.rewind().unwrap();
    writer.write_all(&foreign).unwrap();
    assert!(lock.finish_initialization(&path).is_err());
    drop(lock);
    assert!(Queue::open(&path).is_err());
    assert!(LockGuard::fresh(&path).is_err());
    assert_eq!(fs::read(LockGuard::path(&path)).unwrap(), foreign);
    owner.finish().unwrap();
}
