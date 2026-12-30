use super::{plan, queued, EMPTY};
use biolab_core::queue::{ProcessCleanup, Queue, QueueError, RecoveryError, State};
use biolab_core::recovery::{CustodiedAttempt, ReleaseError};
use biolab_core::workspace::{TaskWorkspace, OWNER_MARKER};
use std::fs;
use std::path::PathBuf;

struct Pair {
    queue: Queue,
    owners: [CustodiedAttempt; 2],
    areas: [PathBuf; 2],
    root: TaskWorkspace,
}

impl Pair {
    fn new() -> Self {
        let (root, mut queue) = queued();
        let mut start = |id, bytes: &[u8]| {
            let folder = root.path().join(format!("owner-{id}"));
            fs::create_dir(&folder).unwrap();
            let job = queue.get(id).unwrap().clone();
            let mut owner = queue.start_custodied(&job, &folder, plan()).unwrap();
            owner.write_output(&queue, "out/item", bytes).unwrap();
            let area = fs::read_dir(folder)
                .unwrap()
                .next()
                .unwrap()
                .unwrap()
                .path();
            (owner, area)
        };
        let (first, a) = start(1, b"one");
        let (second, b) = start(2, b"two");
        queue.interrupt_batch(&[1, 2]).unwrap();
        Self {
            queue,
            owners: [first, second],
            areas: [a, b],
            root,
        }
    }

    fn document(&self) -> Vec<u8> {
        fs::read(self.root.path().join("queue.tsv")).unwrap()
    }

    fn intact(&self) {
        for (area, bytes) in self.areas.iter().zip([b"one", b"two"]) {
            assert!(area.join(OWNER_MARKER).is_file());
            assert_eq!(fs::read(area.join("out/item")).unwrap(), bytes);
        }
    }

    fn recover(&mut self, second: ProcessCleanup) -> Result<(), ReleaseError> {
        let [a, b] = &mut self.owners;
        let batch = vec![
            (a.recovery(&self.queue)?, EMPTY),
            (b.recovery(&self.queue)?, second),
        ];
        self.queue.recover_custodied(batch)
    }
}

#[test]
fn all_trees_must_be_confirmed_before_any_removal() {
    let mut pair = Pair::new();
    let before = pair.document();
    for state in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert!(matches!(
            pair.recover(state),
            Err(ReleaseError::Observation(_))
        ));
        pair.intact();
        assert_eq!(pair.document(), before);
        assert_eq!(pair.queue.start_next().unwrap(), None);
    }
    let [a, b] = &mut pair.owners;
    let batch = vec![
        (b.recovery(&pair.queue).unwrap(), EMPTY),
        (a.recovery(&pair.queue).unwrap(), EMPTY),
    ];
    pair.queue.recover_custodied(batch).unwrap();
    assert!(pair.areas.iter().all(|p| !p.try_exists().unwrap()));
    let path = pair.root.path().join("queue.tsv");
    drop(pair.queue);
    let mut queue = Queue::open(&path).unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
}

#[test]
fn cancellation_or_a_new_attempt_blocks_removal_of_the_entire_batch() {
    for cancel in [true, false] {
        let mut pair = Pair::new();
        let [a, b] = &mut pair.owners;
        let batch = vec![
            (a.recovery(&pair.queue).unwrap(), EMPTY),
            (b.recovery(&pair.queue).unwrap(), EMPTY),
        ];
        if cancel {
            pair.queue.cancel(2).unwrap();
        } else {
            // Uma transição administrativa simula uma resposta atrasada.
            pair.queue.requeue(2).unwrap();
            assert_eq!(pair.queue.start_next().unwrap(), Some(2));
            pair.queue.interrupt(2).unwrap();
        }
        let before = fs::read(pair.root.path().join("queue.tsv")).unwrap();
        assert!(matches!(
            pair.queue.recover_custodied(batch),
            Err(ReleaseError::Observation(RecoveryError::Queue(_)))
        ));
        pair.intact();
        assert_eq!(pair.document(), before);
        assert_eq!(pair.queue.get(1).unwrap().state, State::Interrupted);
    }
}

#[test]
fn mixed_openings_never_consume_the_live_prefix() {
    let mut pair = Pair::new();
    let before = pair.document();
    let [a, b] = &mut pair.owners;
    let stale = b.recovery(&pair.queue).unwrap();
    let path = pair.root.path().join("queue.tsv");
    drop(pair.queue);
    pair.queue = Queue::open(&path).unwrap();
    let current = a.recovery(&pair.queue).unwrap();
    assert!(matches!(
        pair.queue
            .recover_custodied(vec![(current, EMPTY), (stale, EMPTY)]),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    pair.intact();
    assert_eq!(pair.document(), before);
    pair.recover(EMPTY).unwrap();
}

#[test]
fn a_late_sibling_or_a_replaced_output_preserves_the_other_area() {
    for replace in [false, true] {
        let mut pair = Pair::new();
        let before = pair.document();
        let item = pair.areas[1].join("out/item");
        let saved = pair.root.path().join("saved");
        let extra = pair.areas[1].join("extra");
        let [a, b] = &mut pair.owners;
        let batch = vec![
            (a.recovery(&pair.queue).unwrap(), EMPTY),
            (b.recovery(&pair.queue).unwrap(), EMPTY),
        ];
        if replace {
            fs::rename(&item, &saved).unwrap();
            fs::write(&item, b"new").unwrap();
        } else {
            fs::write(&extra, b"x").unwrap();
        }
        assert!(matches!(
            pair.queue.recover_custodied(batch),
            Err(ReleaseError::Workspace(_))
        ));
        assert_eq!(pair.document(), before);
        if replace {
            assert_eq!(fs::read(&item).unwrap(), b"new");
            fs::remove_file(&item).unwrap();
            fs::rename(&saved, &item).unwrap();
        } else {
            assert_eq!(fs::read(&extra).unwrap(), b"x");
            fs::remove_file(&extra).unwrap();
        }
        pair.intact();
        pair.recover(EMPTY).unwrap();
    }
}

#[test]
fn renewed_absence_is_required_before_deleting_a_pending_sibling() {
    for substitute in [false, true] {
        let mut pair = Pair::new();
        let before = pair.document();
        pair.owners[1]
            .recovery(&pair.queue)
            .unwrap()
            .release(EMPTY)
            .unwrap();
        if substitute {
            fs::write(&pair.areas[1], b"keep").unwrap();
            assert!(pair.recover(EMPTY).is_err());
            assert_eq!(fs::read(&pair.areas[1]).unwrap(), b"keep");
            fs::remove_file(&pair.areas[1]).unwrap();
            assert!(pair.recover(EMPTY).is_err());
            assert_eq!(fs::read(pair.areas[0].join("out/item")).unwrap(), b"one");
            assert_eq!(pair.document(), before);
        } else {
            pair.recover(EMPTY).unwrap();
            assert_eq!(pair.queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
        }
    }
}

#[test]
fn a_divergent_queue_blocks_both_removals_after_observation() {
    let mut pair = Pair::new();
    let path = pair.root.path().join("queue.tsv");
    let [a, b] = &mut pair.owners;
    let batch = vec![
        (a.recovery(&pair.queue).unwrap(), EMPTY),
        (b.recovery(&pair.queue).unwrap(), EMPTY),
    ];
    let before = fs::read_to_string(&path).unwrap();
    let changed = before.replace("\tb\t", "\tc\t");
    assert_ne!(before, changed);
    fs::write(&path, &changed).unwrap();
    let result = pair.queue.recover_custodied(batch);
    pair.intact();
    assert_eq!(pair.document(), changed.as_bytes());
    assert!(matches!(
        result,
        Err(ReleaseError::Queue(QueueError::DocumentChanged))
    ));
}

#[test]
fn failed_publication_after_disposal_requires_fresh_observations() {
    let mut pair = Pair::new();
    let before = pair.document();
    let path = pair.root.path().join("queue.tsv");
    let saved = pair.root.path().join("saved");
    fs::rename(&path, &saved).unwrap();
    fs::create_dir(&path).unwrap();
    assert!(matches!(
        pair.recover(EMPTY),
        Err(ReleaseError::Queue(QueueError::DocumentChanged))
    ));
    pair.intact();
    assert_eq!(fs::read(&saved).unwrap(), before);
    fs::remove_dir(&path).unwrap();
    fs::rename(&saved, &path).unwrap();
    let last = super::block_publication(&pair.root);
    assert!(matches!(
        pair.recover(EMPTY),
        Err(ReleaseError::Observation(RecoveryError::Queue(
            QueueError::Io(_)
        )))
    ));
    assert_eq!(pair.document(), before);
    assert!(pair.areas.iter().all(|p| !p.try_exists().unwrap()));
    fs::remove_dir(last).unwrap();
    assert_eq!(pair.queue.start_next().unwrap(), None);
    drop(pair.queue);
    pair.queue = Queue::open(&path).unwrap();
    assert!(pair.recover(ProcessCleanup::Unconfirmed).is_err());
    assert_eq!(pair.document(), before);
    pair.recover(EMPTY).unwrap();
    assert_eq!(pair.queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
}
