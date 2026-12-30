//! Provas com áreas exclusivas do teste. Nenhuma saída tem produtor externo.
use super::{
    plan, CustodiedAttempt, Fixture, ProcessCleanup, Queue, QueueError, RecoveryError,
    ReleaseError, State, EMPTY,
};
use biolab_core::workspace::WorkspaceError;
use std::fs;

fn mixed() -> (Fixture, Queue, [CustodiedAttempt; 2]) {
    let (fixture, mut queue) = Fixture::new();
    let pair = fixture.pair(&mut queue);
    queue.interrupt(1).unwrap();
    queue.cancel(2).unwrap();
    (fixture, queue, pair)
}

fn reconcile(
    queue: &mut Queue,
    [retry, finish]: &mut [CustodiedAttempt; 2],
    observations: [ProcessCleanup; 2],
) -> Result<(), ReleaseError> {
    queue.reconcile_custodied(
        vec![(retry.recovery(queue)?, observations[0])],
        vec![(finish.terminal(queue)?, observations[1])],
    )
}

#[test]
fn mixed_settlement_retries_in_fifo_discards_partial_output_and_keeps_lost_areas() {
    mixed_settlement(true);
    mixed_settlement(false);

    // A primeira guarda sobrevive à publicação da segunda tentativa.
    // Ao sair, não pode retirar o registo dessa nova guarda.
    let (f, mut queue, mut old) = mixed();
    reconcile(&mut queue, &mut old, [EMPTY; 2]).unwrap();
    let first = queue.get(1).unwrap().clone();
    let renewed = queue.start_custodied(&first, &f.areas, plan()).unwrap();
    drop(old);
    let third = queue.get(3).unwrap().clone();
    let _next = queue.start_custodied(&third, &f.areas, plan()).unwrap();
    assert_eq!(renewed.attempt_id().attempt, 2);
    assert_eq!(queue.get(3).unwrap().attempts, 1);
    assert_eq!(f.snapshot().binding_count(), 2);
}

fn mixed_settlement(lose_last: bool) {
    let (f, mut queue) = Fixture::new();
    queue
        .submit_batch(&[("d", "fixture"), ("e", "fixture"), ("f", "fixture")])
        .unwrap();
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), plan()))
        .collect();
    let mut owners = queue.start_custodied_batch(&f.areas, requests).unwrap();
    let paths = f.folders();
    for (index, owner) in owners.iter_mut().enumerate() {
        if index == 1 {
            let mut partial = owner.begin_output(&queue, "out/item", 3).unwrap();
            partial.append(&queue, b"p").unwrap();
        } else {
            owner
                .write_output(&queue, "out/item", &[index as u8])
                .unwrap();
        }
    }
    queue.succeed(4).unwrap();
    queue.fail(5).unwrap();
    let mut last = owners.pop();
    if lose_last {
        drop(last.take());
    }
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    let [a, b, c, d, e] = owners.as_mut_slice() else {
        unreachable!()
    };
    assert!(matches!(
        b.recovery(&queue),
        Err(ReleaseError::Workspace(WorkspaceError::WriteUnconfirmed))
    ));
    queue.cancel_reviewed(&f.snapshot(), &[2, 6]).unwrap();
    queue
        .reconcile_custodied(
            vec![
                (c.recovery(&queue).unwrap(), EMPTY),
                (a.recovery(&queue).unwrap(), EMPTY),
            ],
            vec![
                (d.terminal(&queue).unwrap(), EMPTY),
                (e.terminal(&queue).unwrap(), EMPTY),
                (b.terminal(&queue).unwrap(), EMPTY),
            ],
        )
        .unwrap();
    assert!(paths[..5].iter().all(|path| !path.try_exists().unwrap()));
    assert_eq!(fs::read(paths[5].join("out/item")).unwrap(), [5]);
    if let Some(mut owner) = last {
        queue
            .finish_custodied(vec![(owner.terminal(&queue).unwrap(), EMPTY)])
            .unwrap();
        assert_eq!(f.snapshot().binding_count(), 0);
        assert!(f.folders().is_empty());
        drop(queue);
        let mut reopened = Queue::open_tracked(&f.path).unwrap();
        let retries = [1, 3].map(|id| (reopened.get(id).unwrap().clone(), plan()));
        let _next = reopened
            .start_custodied_batch(&f.areas, retries.into())
            .unwrap();
        assert_eq!(reopened.get(1).unwrap().attempts, 2);
        assert_eq!(reopened.get(3).unwrap().attempts, 2);
        return;
    }
    assert_eq!(f.snapshot().binding_count(), 1);
    assert_eq!(f.folders(), &paths[5..]);
    drop(queue);
    let mut reopened = Queue::open_tracked(&f.path).unwrap();
    let states = reopened
        .jobs()
        .iter()
        .map(|job| job.state)
        .collect::<Vec<_>>();
    assert_eq!(
        states,
        [
            State::Queued,
            State::Cancelled,
            State::Queued,
            State::Succeeded,
            State::Failed,
            State::Cancelled
        ]
    );
    assert!(reopened.jobs().iter().all(|job| job.attempts == 1));
    let retries = [1, 3].map(|id| (reopened.get(id).unwrap().clone(), plan()));
    let before = f.bytes();
    assert!(matches!(
        reopened.start_custodied_batch(&f.areas, retries.into()),
        Err(ReleaseError::Queue(QueueError::CustodyRequired))
    ));
    assert_eq!(f.bytes(), before);
    assert_eq!(f.folders(), &paths[5..]);
    assert_eq!(
        (
            reopened.get(1).unwrap().attempts,
            reopened.get(3).unwrap().attempts
        ),
        (1, 1)
    );
    assert!(a.recovery(&reopened).is_err());
    assert!(b.terminal(&reopened).is_err());
    assert_eq!(fs::read(paths[5].join("out/item")).unwrap(), [5]);
}

#[test]
fn either_observation_or_inventory_can_stop_all_mixed_removals() {
    let (f, mut queue, mut pair) = mixed();
    let before = f.bytes();
    let paths = f.folders();
    for side in 0..2 {
        for value in [
            ProcessCleanup::ProcessesRemaining,
            ProcessCleanup::Unconfirmed,
        ] {
            let mut observations = [EMPTY; 2];
            observations[side] = value;
            assert!(matches!(
                reconcile(&mut queue, &mut pair, observations),
                Err(ReleaseError::Observation(
                    RecoveryError::ProcessesRemaining | RecoveryError::CleanupUnconfirmed
                ))
            ));
        }
        let other = paths[side].join("foreign");
        fs::write(&other, b"hold").unwrap();
        assert!(matches!(
            reconcile(&mut queue, &mut pair, [EMPTY; 2]),
            Err(ReleaseError::Workspace(_))
        ));
        assert_eq!(fs::read(&other).unwrap(), b"hold");
        fs::remove_file(other).unwrap();
        assert_eq!(f.bytes(), before);
        for (path, expected) in paths.iter().zip([b"one", b"two"]) {
            assert_eq!(fs::read(path.join("out/item")).unwrap(), expected);
        }
    }
    reconcile(&mut queue, &mut pair, [EMPTY; 2]).unwrap();
    assert_eq!(f.snapshot().binding_count(), 0);
}

#[test]
fn stale_openings_and_reviewed_cancellation_invalidate_the_entire_mixed_batch() {
    let (f, mut queue, [mut a, mut b]) = mixed();
    let before = f.bytes();
    let paths = f.folders();
    let terminal = b.terminal(&queue).unwrap();
    drop(queue);
    queue = Queue::open_tracked(&f.path).unwrap();
    assert!(matches!(
        queue.reconcile_custodied(
            vec![(a.recovery(&queue).unwrap(), EMPTY)],
            vec![(terminal, EMPTY)]
        ),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    let interrupted = a.recovery(&queue).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    assert!(matches!(
        queue.reconcile_custodied(
            vec![(interrupted, EMPTY)],
            vec![(b.terminal(&queue).unwrap(), EMPTY)]
        ),
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    assert_eq!(f.bytes(), before);
    let interrupted = a.recovery(&queue).unwrap();
    queue.cancel_reviewed(&f.snapshot(), &[1]).unwrap();
    let cancelled = f.bytes();
    assert!(matches!(
        queue.reconcile_custodied(
            vec![(interrupted, EMPTY)],
            vec![(b.terminal(&queue).unwrap(), EMPTY)]
        ),
        Err(ReleaseError::Observation(RecoveryError::Queue(
            QueueError::InvalidTransition { .. }
        )))
    ));
    assert_eq!(f.bytes(), cancelled);
    assert_eq!(f.folders(), paths);
    assert_eq!(fs::read(paths[0].join("out/item")).unwrap(), b"one");
    assert_eq!(fs::read(paths[1].join("out/item")).unwrap(), b"two");
}

#[test]
fn mixed_publication_failure_requires_fresh_observations_and_absence_of_both_names() {
    for replacement in [None, Some(0), Some(1)] {
        publication_failure(replacement);
    }
}

fn publication_failure(replacement: Option<usize>) {
    let (f, mut queue, mut pair) = mixed();
    let before = f.bytes();
    let paths = f.folders();
    let occupied = (0..128)
        .map(|index| {
            f.path
                .with_file_name(format!("queue.tmp-{}-{index}", std::process::id()))
        })
        .collect::<Vec<_>>();
    for file in &occupied {
        fs::write(file, b"keep").unwrap();
    }
    assert!(matches!(
        reconcile(&mut queue, &mut pair, [EMPTY; 2]),
        Err(ReleaseError::Queue(QueueError::Io(_)))
    ));
    assert_eq!(f.bytes(), before);
    assert!(paths.iter().all(|path| !path.try_exists().unwrap()));
    for file in occupied {
        assert_eq!(fs::read(&file).unwrap(), b"keep");
        fs::remove_file(file).unwrap();
    }
    drop(queue);
    let mut queue = Queue::open_tracked(&f.path).unwrap();
    if let Some(index) = replacement {
        let path = &paths[index];
        fs::create_dir(path).unwrap();
        let other = path.join("replacement");
        fs::write(&other, b"untouched").unwrap();
        assert!(reconcile(&mut queue, &mut pair, [EMPTY; 2]).is_err());
        assert_eq!(f.bytes(), before);
        assert_eq!(fs::read(&other).unwrap(), b"untouched");
        fs::remove_file(other).unwrap();
        fs::remove_dir(path).unwrap();
        // A revogação continua a valer depois de o nome desaparecer.
        assert!(reconcile(&mut queue, &mut pair, [EMPTY; 2]).is_err());
        assert_eq!(f.bytes(), before);
        return;
    }
    assert!(reconcile(&mut queue, &mut pair, [EMPTY, ProcessCleanup::Unconfirmed]).is_err());
    assert_eq!(f.bytes(), before);
    reconcile(&mut queue, &mut pair, [EMPTY; 2]).unwrap();
    assert_eq!(f.snapshot().binding_count(), 0);
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
    assert_eq!(queue.get(2).unwrap().state, State::Cancelled);
}

#[test]
fn mixed_reconciliation_never_accepts_a_legacy_queue_or_another_binding() {
    let (f, mut queue, [mut a, mut b]) = mixed();
    let (other, second, [mut c, mut d]) = mixed();
    let mut legacy = Queue::open(&other.path.with_extension("legacy")).unwrap();
    assert!(matches!(
        legacy.reconcile_custodied(Vec::new(), Vec::new()),
        Err(ReleaseError::Queue(QueueError::BindingMismatch))
    ));
    let before = [f.bytes(), other.bytes()];
    assert!(queue
        .reconcile_custodied(
            vec![(a.recovery(&queue).unwrap(), EMPTY)],
            vec![(d.terminal(&second).unwrap(), EMPTY)]
        )
        .is_err());
    assert!(queue
        .reconcile_custodied(
            vec![(c.recovery(&second).unwrap(), EMPTY)],
            vec![(b.terminal(&queue).unwrap(), EMPTY)]
        )
        .is_err());
    assert_eq!([f.bytes(), other.bytes()], before);
    for case in [&f, &other] {
        assert_eq!(
            case.snapshot()
                .inspect_areas(&case.areas)
                .unwrap()
                .matching_metadata,
            2
        );
    }
}
