use super::{replace_available, QueueError, MAX_SAVE_CANDIDATES};
use crate::workspace::{create_exclusive, TaskWorkspace};
use std::collections::HashSet;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};

fn name(path: &Path, index: u32) -> PathBuf {
    let mut other = path.as_os_str().to_owned();
    other.push(format!(".tmp-{}-{index}", std::process::id()));
    other.into()
}

#[test]
fn a_failed_strict_creation_cannot_be_reinterpreted_as_an_empty_legacy_queue() {
    use crate::queue::{scratch::ScratchQueue, LockGuard, Queue};

    for mode in ["scratch", "tracked", "simple"] {
        let home = TaskWorkspace::create(&std::env::temp_dir(), "creation").unwrap();
        let path = home.path().join("queue");
        let root = home.path().join("slots");
        let checkpoint = path.with_extension("checkpoint.lock");
        fs::create_dir(&root).unwrap();
        let blocked = if mode == "scratch" {
            &checkpoint
        } else {
            &path
        };
        for index in 0..MAX_SAVE_CANDIDATES {
            fs::write(name(blocked, index), b"keep").unwrap();
        }
        let count = fs::read_dir(home.path()).unwrap().count();
        let refused = match mode {
            "scratch" => ScratchQueue::create(&path, &root).is_err(),
            "tracked" => Queue::create_tracked(&path, &root).is_err(),
            "simple" => Queue::create_simple(&path).is_err(),
            _ => unreachable!(),
        };
        assert!(refused);
        assert!(!path.exists() && !checkpoint.exists());
        let marker = LockGuard::path(&path);
        let before = fs::read(&marker).unwrap();
        assert_eq!(fs::read_dir(home.path()).unwrap().count(), count + 1);
        assert!(
            Queue::open(&path).is_err(),
            "{mode}: o marcador não é uma fila vazia"
        );
        assert!(Queue::review_reopening(&path).is_err());
        assert!(Queue::create_simple(&path).is_err());
        assert!(Queue::open_tracked(&path).is_err());
        assert!(ScratchQueue::open(&path, &root).is_err());
        assert_eq!(fs::read(&marker).unwrap(), before);
        for index in 0..MAX_SAVE_CANDIDATES {
            assert_eq!(fs::read(name(blocked, index)).unwrap(), b"keep");
        }
    }
}

#[test]
fn recycled_objects_are_held_empty_until_a_distinct_publication_is_ready() {
    crate::queue::publication_budget::check_contention();
    let home = TaskWorkspace::create(&std::env::temp_dir(), "recycled").unwrap();
    let probe = home.path().join("allocation");
    // O novo dono não dispõe das reservas do processo anterior.
    let old = home.path().join("queue.tmp-4294967294-0");
    let history = home.path().join(".biolab-history-1-a-0.tmp");
    fs::write(&old, [1u8; 65537]).unwrap();
    fs::write(&history, []).unwrap();
    for _ in 0..2 {
        let prior = crate::queue::publication_budget::account_previous(&probe)
            .unwrap()
            .unwrap();
        assert!(prior.bound >= 3 * 65536);
        assert_eq!(fs::read(&old).unwrap(), [1u8; 65537]);
        assert_eq!(fs::metadata(&history).unwrap().len(), 0);
    }
    fs::remove_file(old).unwrap();
    fs::remove_file(history).unwrap();
    assert!(crate::queue::publication_budget::account_previous(&probe)
        .unwrap()
        .is_none());
    {
        let mut file = create_exclusive(&probe).unwrap();
        let lease = crate::queue::publication_budget::reserve(65537).unwrap();
        assert!(!lease.ready(&file).unwrap());
        assert!(lease.prepare(&file).unwrap());
        assert_eq!(file.metadata().unwrap().len(), 0);
        assert!(lease.ready(&file).unwrap());
        file.write_all(b"owned").unwrap();
        assert!(!lease.prepare(&file).unwrap());
    }
    assert_eq!(fs::read(&probe).unwrap(), b"owned");
    fs::remove_file(probe).unwrap();
    let path = home.path().join("queue");
    fs::write(&path, "original").unwrap();
    let occupied = name(&path, 1);
    fs::write(&occupied, "unrelated").unwrap();
    let before = fs::read_dir(home.path()).unwrap().count();
    let mut ids = HashSet::new();
    let mut prepared = None;
    let (published, _handle) = replace_available(
        &path,
        "replacement",
        None,
        create_exclusive,
        |id| {
            assert!(ids.insert(id));
            let index = [0, 2, 3][ids.len() - 1];
            assert_eq!(fs::metadata(name(&path, index)).unwrap().len(), 0);
            assert_eq!(fs::read(&path).unwrap(), b"original");
            ids.len() == 3
        },
        |id| {
            prepared = Some(id);
            assert_eq!(fs::read(name(&path, 3)).unwrap(), b"replacement");
            assert_eq!(fs::read(&path).unwrap(), b"original");
            Ok(())
        },
    )
    .unwrap();
    assert_eq!(prepared, Some(published));
    assert_eq!(ids.len(), 3);
    assert_eq!(fs::read(&path).unwrap(), b"replacement");
    assert_eq!(fs::read(occupied).unwrap(), b"unrelated");
    assert_eq!(fs::read_dir(home.path()).unwrap().count(), before);
}

#[test]
fn occupied_names_and_recycled_ids_share_the_original_budget_without_replay() {
    let home = TaskWorkspace::create(&std::env::temp_dir(), "bounded").unwrap();
    let path = home.path().join("queue");
    let occupied = name(&path, MAX_SAVE_CANDIDATES - 1);
    fs::write(&path, "original").unwrap();
    fs::create_dir(&occupied).unwrap();
    let before = fs::read_dir(home.path()).unwrap().count();
    let mut ids = HashSet::new();
    let result = replace_available(
        &path,
        "unpublished",
        None,
        create_exclusive,
        |id| {
            assert!(ids.insert(id));
            false
        },
        |_| panic!("não há identidade livre"),
    );
    assert!(matches!(result, Err(QueueError::BindingMismatch)));
    assert_eq!(ids.len(), (MAX_SAVE_CANDIDATES - 1) as usize);
    assert_eq!(fs::read_dir(home.path()).unwrap().count(), before);
    let mut calls = 0;
    let failed = replace_available(
        &path,
        "unpublished",
        None,
        create_exclusive,
        |_| {
            calls += 1;
            calls > 1
        },
        |_| Err(QueueError::BindingMismatch),
    );
    assert!(matches!(failed, Err(QueueError::BindingMismatch)));
    assert_eq!(calls, 2);
    assert!(occupied.is_dir());
    assert_eq!(fs::read(&path).unwrap(), b"original");
    assert_eq!(fs::read_dir(home.path()).unwrap().count(), before);
}

#[test]
fn a_rejected_candidate_with_unexpected_bytes_is_preserved_and_stops_selection() {
    fn changed(path: &Path) -> io::Result<fs::File> {
        let mut file = create_exclusive(path)?;
        file.write_all(b"foreign")?;
        Ok(file)
    }
    let home = TaskWorkspace::create(&std::env::temp_dir(), "uncertain").unwrap();
    let probe = home.path().join("probe");
    let mut lease = crate::queue::publication_budget::reserve(1).unwrap();
    let rejected = super::acquire(&probe, create_exclusive, |_| false, &mut lease);
    assert!(matches!(rejected, Err(QueueError::BindingMismatch)));
    assert!(!lease.removal_pending());
    assert!(!name(&probe, 0).exists());
    let uncertain = super::acquire(&probe, changed, |_| false, &mut lease);
    assert!(matches!(uncertain, Err(QueueError::FileTooLarge)));
    assert_eq!(fs::read(name(&probe, 0)).unwrap(), b"foreign");
    assert!(lease.removal_pending());
    drop(lease);
    let path = home.path().join("queue");
    fs::write(&path, "original").unwrap();
    let mut calls = 0;
    let result = replace_available(
        &path,
        "unpublished",
        None,
        changed,
        |_| {
            calls += 1;
            false
        },
        |_| panic!("temporário alterado"),
    );
    assert!(result.is_err());
    assert_eq!(calls, 1);
    assert_eq!(fs::read(name(&path, 0)).unwrap(), b"foreign");
    let result = replace_available(
        &path,
        "unpublished",
        None,
        changed,
        |_| true,
        |_| panic!("unexpected content"),
    );
    assert!(matches!(result, Err(QueueError::DocumentChanged)));
    assert_eq!(fs::read(name(&path, 1)).unwrap(), b"foreign");
    crate::queue::history::Destination::check_discard(home.path());
    assert_eq!(fs::read(path).unwrap(), b"original");
}

#[test]
fn rechecks_temporary_capacity_before_initial_and_replacement_publication() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "late-residue").unwrap();
    let path = owner.path().join("queue");
    let residue = owner.path().join(".biolab-history-1-a-0.tmp");
    let python = owner.path().join(".biolab-output-other.tmp");
    let staged = super::InitialDocument::stage(&path, b"initial").unwrap();
    fs::write(&python, b"report").unwrap();
    assert!(matches!(
        staged.publish(),
        Err(QueueError::PublicationCapacity)
    ));
    assert!(!path.exists());
    assert_eq!(fs::read(&python).unwrap(), b"report");
    fs::remove_file(python).unwrap();
    let baseline = fs::read_dir(owner.path()).unwrap().count();
    let staged = super::InitialDocument::stage(&path, b"initial").unwrap();
    fs::write(&residue, b"other").unwrap();
    assert!(matches!(
        staged.publish(),
        Err(QueueError::PublicationCapacity)
    ));
    assert!(!path.exists());
    assert_eq!(fs::read(&residue).unwrap(), b"other");
    assert_eq!(fs::read_dir(owner.path()).unwrap().count(), baseline + 1);

    fs::write(&path, b"original").unwrap();
    let grown = vec![1u8; 65537];
    let result = super::replace_file(&path, "next", None, create_exclusive, |_| {
        fs::write(&residue, &grown)?;
        Ok(())
    });
    assert!(matches!(result, Err(QueueError::PublicationCapacity)));
    assert_eq!(fs::read(&path).unwrap(), b"original");
    assert_eq!(fs::read(&residue).unwrap(), grown);
    assert_eq!(fs::read_dir(owner.path()).unwrap().count(), baseline + 2);

    super::replace_file(&path, "next", None, create_exclusive, |_| Ok(())).unwrap();
    assert_eq!(fs::read(&path).unwrap(), b"next");
    assert_eq!(fs::read(residue).unwrap(), grown);
}
