//! Perder um observador ou uma abertura não equivale a perder o dono.
use super::{
    run_fixture, spec, Completion, FixtureError, Queue, Site, State, CATALOG, DESCRIPTOR, EMPTY,
};
use crate::{finish_fixture, start_fixture, with_supervisor_loss, write_request};
use biolab_core::exchange::MAX_PAYLOAD_BYTES;
use biolab_core::queue::{
    fixture::{CustodyPreparationError, FixtureCustodian, FixtureDispatch, FixtureReceipt},
    ProcessCleanup, RecoveryError,
};
use biolab_core::recovery::{
    AttemptId, BatchError, CustodyCondition, ReconcileAction, ReconcileRequest, Reconciliation,
    ReleaseError,
};
use biolab_core::workspace::TaskWorkspace;
use std::fs;

use super::envelope;

fn setup() -> (Site, Queue, FixtureCustodian) {
    let (site, queue, _) = Site::new();
    let owner = FixtureCustodian::new(&queue, &site.areas, "1", CATALOG).unwrap();
    (site, queue, owner)
}

fn retry(id: AttemptId) -> ReconcileRequest {
    ReconcileRequest {
        id,
        action: ReconcileAction::Retry,
    }
}

fn finish(id: AttemptId) -> ReconcileRequest {
    ReconcileRequest {
        id,
        action: ReconcileAction::Finish,
    }
}

fn record_trees(
    batch: Reconciliation<'_>,
    queue: &mut Queue,
    tree: ProcessCleanup,
) -> Result<(), BatchError> {
    let observations = batch
        .requests()
        .map(|r| batch.begin_observation(r.id).unwrap().complete(tree))
        .collect();
    batch.record(queue, observations)
}

fn settle(owner: &mut FixtureCustodian, queue: &mut Queue, requests: &[ReconcileRequest]) {
    let batch = owner.prepare(queue, requests).unwrap();
    record_trees(batch, queue, EMPTY).unwrap();
}

fn echo(
    owner: &mut FixtureCustodian,
    queue: &mut Queue,
    delivery: FixtureDispatch,
) -> FixtureReceipt {
    let request = delivery.request().clone();
    assert_eq!(request.adapter_id, delivery.descriptor().adapter_id);
    let id = delivery.id();
    let (response, result) = run_fixture("attempt-echo", &request);
    assert_eq!(response.unwrap().payload, request.payload);
    let returned = delivery.complete(
        EMPTY,
        Completion::Exited {
            exit: result.status,
            frame: Some(&result.stdout),
        },
    );
    let receipts = owner.record(queue, vec![returned]).unwrap();
    let log = envelope::pack(DESCRIPTOR, &[(request, result.stdout)]);
    owner
        .check_log(queue, &[id], "1", &mut log.as_slice())
        .unwrap();
    assert_eq!(receipts[0].state, State::Succeeded);
    assert_eq!(receipts[0].id, id);
    receipts[0]
}

#[test]
fn live_echo_across_reopening_cannot_finish_or_repeat_the_old_delivery() {
    let (site, mut queue, mut owner) = setup();
    let specs = [spec("first", b"first\0echo"), spec("waiting", b"later")];
    let jobs = owner.submit(&mut queue, &specs).unwrap();
    let ids = owner.start(&mut queue, &jobs[..1]).unwrap();
    let id = ids[0];
    let delivery = owner.dispatch(&queue, id).unwrap();
    assert!(matches!(
        owner.dispatch(&queue, id),
        Err(FixtureError::Sealed)
    ));
    let mut worker = start_fixture("attempt-echo");
    let child = worker.0.as_mut().unwrap();
    let mut channel = child.stdin.take().unwrap();
    write_request("1", delivery.descriptor(), delivery.request(), &mut channel).unwrap();
    // O leitor aguarda EOF. A perda do bloqueio não termina o filho.
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let image = site.bytes();
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    assert_eq!(child.try_wait().unwrap(), None);
    let batch = owner.prepare(&queue, &[retry(id)]).unwrap();
    assert!(matches!(
        record_trees(batch, &mut queue, ProcessCleanup::ProcessesRemaining),
        Err(BatchError::Release(ReleaseError::Observation(
            RecoveryError::ProcessesRemaining
        )))
    ));
    let batch = owner.prepare(&queue, &[retry(id)]).unwrap();
    let observed = batch.begin_observation(id).unwrap();
    assert_eq!(child.try_wait().unwrap(), None);
    drop(channel);
    let result = finish_fixture(worker);
    assert!(result.status.success());
    // O eco saiu com sucesso, mas pertence à abertura que foi perdida.
    let late = delivery.complete(
        EMPTY,
        Completion::Exited {
            exit: result.status,
            frame: Some(&result.stdout),
        },
    );
    assert_eq!(site.bytes(), image);
    batch
        .record(&mut queue, vec![observed.complete(EMPTY)])
        .unwrap();
    assert_eq!(owner.submit(&mut queue, &specs).unwrap(), jobs);
    let next = owner.start(&mut queue, &[1]).unwrap()[0];
    let new_image = site.bytes();
    assert_eq!(next.attempt, 2);
    assert!(owner.record(&mut queue, vec![late]).is_err());
    assert!(owner.interrupt(&mut queue, &[id]).is_err());
    assert!(owner.prepare(&queue, &[retry(id)]).is_err());
    assert_eq!(site.bytes(), new_image);
    let second = owner.dispatch(&queue, next).unwrap();
    let receipt = echo(&mut owner, &mut queue, second);
    assert_eq!(receipt.request_id, 2);
    assert_eq!(fs::read(&site.echoes()[0]).unwrap(), specs[0].payload);
    settle(&mut owner, &mut queue, &[finish(next)]);
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert_eq!(queue.get(2).unwrap().attempts, 0);
    assert!(site.echoes().is_empty());
}

#[test]
fn witness_after_observer_and_supervisor_loss_must_confirm_both_processes() {
    for mode in ["witness", "witness-failure"] {
        let (site, mut queue, mut owner) = setup();
        let tree = TaskWorkspace::create(&std::env::temp_dir(), "custody-tree").unwrap();
        owner
            .submit(&mut queue, &[spec("lost", b"private")])
            .unwrap();
        let id = owner.start(&mut queue, &[1]).unwrap()[0];
        let delivery = owner.dispatch(&queue, id).unwrap();
        // A árvore de teste só conhece a pasta de controlo. Nenhum conteúdo,
        // nome de área ou identificador da fila é transmitido a este processo.
        let ((mut queue, before, batch, pending), cleanup) =
            with_supervisor_loss(mode, tree.path(), || {
                drop(delivery);
                drop(queue);
                let mut queue = Queue::open_tracked(&site.path).unwrap();
                let before = site.bytes();
                assert!(owner.dispatch(&queue, id).is_err());
                assert!(owner.start(&mut queue, &[1]).is_err());
                let review = owner.prepare(&queue, &[retry(id)]).unwrap();
                assert!(record_trees(review, &mut queue, ProcessCleanup::Unconfirmed).is_err());
                let batch = owner.prepare(&queue, &[retry(id)]).unwrap();
                let pending = batch.begin_observation(id).unwrap();
                (queue, before, batch, pending)
            });
        assert_eq!(site.bytes(), before);
        let result = batch.record(&mut queue, vec![pending.complete(cleanup)]);
        if mode == "witness" {
            result.unwrap();
            assert_eq!(queue.get(1).unwrap().state, State::Queued);
            assert_eq!(owner.refresh(&queue).unwrap(), 0);
            assert!(site.echoes().is_empty());
            let next = owner.start(&mut queue, &[1]).unwrap()[0];
            assert_eq!(next.attempt, 2);
            let dispatch = owner.dispatch(&queue, next).unwrap();
            echo(&mut owner, &mut queue, dispatch);
            settle(&mut owner, &mut queue, &[finish(next)]);
        } else {
            assert!(matches!(
                result,
                Err(BatchError::Release(ReleaseError::Observation(
                    RecoveryError::CleanupUnconfirmed
                )))
            ));
            assert_eq!(owner.refresh(&queue).unwrap(), 1);
            assert_eq!(site.bytes(), before);
            assert_eq!(fs::read_dir(&site.areas).unwrap().count(), 1);
            assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
        }
        tree.finish().unwrap();
    }
}

#[test]
fn unobserved_request_does_not_consume_a_sibling_or_another_owners_files() {
    let (site, mut queue, mut other) = Site::new();
    let mut owner = FixtureCustodian::new(&queue, &site.areas, "1", CATALOG).unwrap();
    let maximum = vec![0x80; MAX_PAYLOAD_BYTES];
    let specs = [spec("first", b"lost"), spec("second", &maximum)];
    let jobs = owner.submit(&mut queue, &specs).unwrap();
    let ids = owner.start(&mut queue, &jobs).unwrap();
    let foreign_jobs = other
        .submit(&mut queue, &[spec("other", b"other")])
        .unwrap();
    let foreign = other.start(&mut queue, &site.areas, &foreign_jobs).unwrap();
    let foreign_id = foreign[0].id();
    let lost = owner.dispatch(&queue, ids[0]).unwrap();
    let sibling = owner.dispatch(&queue, ids[1]).unwrap();
    drop(lost);
    let before = site.bytes();
    assert!(owner.interrupt(&mut queue, &[ids[0], foreign_id]).is_err());
    assert!(owner.interrupt(&mut queue, &[ids[0], ids[0]]).is_err());
    assert_eq!(before, site.bytes());
    owner.interrupt(&mut queue, &ids[..1]).unwrap();
    let state = owner.inspect(&queue).unwrap();
    assert_eq!(state.attempts[1].condition, CustodyCondition::Running);
    assert_eq!(state.attempts[2].condition, CustodyCondition::NoGuard);
    assert!(matches!(
        owner.prepare(&queue, &[retry(ids[0]), retry(foreign_id)]),
        Err(CustodyPreparationError::Selection(BatchError::MissingGuard(id))) if id == foreign_id
    ));
    let receipt = echo(&mut owner, &mut queue, sibling);
    assert_eq!(receipt.captured_bytes, Some(MAX_PAYLOAD_BYTES as u64));
    let before = site.bytes();
    let abandoned = owner
        .prepare(&queue, &[retry(ids[0])])
        .unwrap()
        .begin_observation(ids[0])
        .unwrap();
    let batch = owner
        .prepare(&queue, &[retry(ids[0]), finish(ids[1])])
        .unwrap();
    let other_tree = batch.begin_observation(ids[1]).unwrap();
    assert!(matches!(
        batch.record(
            &mut queue,
            vec![abandoned.complete(EMPTY), other_tree.complete(EMPTY)]
        ),
        Err(BatchError::ObservationsMismatch)
    ));
    assert_eq!(before, site.bytes());
    settle(&mut owner, &mut queue, &[retry(ids[0])]);
    assert_eq!(owner.refresh(&queue).unwrap(), 1);
    assert_eq!(queue.get(foreign_id.job_id).unwrap().state, State::Running);
    assert!(foreign[0].request(&queue).is_ok());
    let next = owner.start(&mut queue, &[1]).unwrap()[0];
    let dispatch = owner.dispatch(&queue, next).unwrap();
    echo(&mut owner, &mut queue, dispatch);
    settle(&mut owner, &mut queue, &[finish(next), finish(ids[1])]);
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert_eq!(site.echoes().len(), 1);
    queue.cancel(foreign_id.job_id).unwrap();
    site.clean(&mut queue, foreign);
}

#[test]
fn foreign_return_with_identical_identifiers_refuses_the_whole_publication() {
    let (site, mut queue, mut owner) = setup();
    let (other, mut second, mut foreign) = setup();
    let specs = [spec("a", b"same"), spec("b", b"same")];
    owner.submit(&mut queue, &specs).unwrap();
    foreign.submit(&mut second, &specs).unwrap();
    let jobs = [1, 2];
    let ids = owner.start(&mut queue, &jobs).unwrap();
    assert_eq!(foreign.start(&mut second, &jobs).unwrap(), ids);
    let before = site.bytes();
    let original = other.bytes();
    let first = owner.dispatch(&queue, ids[0]).unwrap();
    let last = owner.dispatch(&queue, ids[1]).unwrap();
    let wrong = foreign.dispatch(&second, ids[1]).unwrap();
    assert_eq!(last.request(), wrong.request());
    let (_, reply) = run_fixture("attempt-echo", first.request());
    let valid = first.complete(
        EMPTY,
        Completion::Exited {
            exit: reply.status,
            frame: Some(&reply.stdout),
        },
    );
    let bad = wrong.complete(EMPTY, Completion::LaunchFailed);
    assert!(matches!(
        owner.record(&mut queue, vec![valid, bad]),
        Err(FixtureError::ContractConflict)
    ));
    assert_eq!(before, site.bytes());
    assert_eq!(original, other.bytes());
    assert!(site.echoes().iter().all(|path| !path.exists()));
    assert!(owner.dispatch(&queue, ids[0]).is_err());
    assert!(owner.refresh(&second).is_err());
    assert!(owner.prepare(&second, &[finish(ids[0])]).is_err());
    owner.interrupt(&mut queue, &ids[..1]).unwrap();
    echo(&mut owner, &mut queue, last);
    settle(&mut owner, &mut queue, &[retry(ids[0]), finish(ids[1])]);
    assert!(site.echoes().is_empty());
    assert_eq!(original, other.bytes());
    foreign.interrupt(&mut second, &ids).unwrap();
    settle(&mut foreign, &mut second, &[retry(ids[0]), retry(ids[1])]);
}

#[test]
fn independent_readers_can_release_frames_and_return_results_in_reverse_order() {
    let (site, mut queue, mut owner) = setup();
    let specs = [
        spec("binary", b"one\0\xff"),
        spec("invalid", b"two"),
        spec("rejected", b"three"),
    ];
    let jobs = owner.submit(&mut queue, &specs).unwrap();
    let ids = owner.start(&mut queue, &jobs).unwrap();
    let mut readers = Vec::new();
    for (&id, mode) in ids
        .iter()
        .zip(["attempt-echo", "attempt-truncated", "attempt-reject"])
    {
        let delivery = owner.dispatch(&queue, id).unwrap();
        readers.push(std::thread::spawn(move || {
            let (_, result) = run_fixture(mode, delivery.request());
            delivery.complete(
                EMPTY,
                Completion::Exited {
                    exit: result.status,
                    frame: Some(&result.stdout),
                },
            )
        }));
    }
    let returns = readers
        .into_iter()
        .rev()
        .map(|thread| thread.join().unwrap())
        .collect();
    let receipts = owner.record(&mut queue, returns).unwrap();
    assert!(receipts.iter().map(|r| r.id).eq(ids.iter().copied()));
    assert!(receipts
        .iter()
        .map(|r| r.state)
        .eq([State::Succeeded, State::Failed, State::Failed]));
    assert!(receipts
        .iter()
        .map(|r| r.captured_bytes)
        .eq([Some(5), None, None]));
    assert!(matches!(receipts[1].reply, super::Reply::Malformed(_)));
    assert_eq!(site.echoes().iter().filter(|path| path.exists()).count(), 1);
    let requests = ids.iter().copied().map(finish).collect::<Vec<_>>();
    settle(&mut owner, &mut queue, &requests);
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert!(site.echoes().is_empty());
}

#[test]
fn incomplete_observation_in_the_last_return_blocks_all_effects_then_allows_cancellation() {
    let (site, mut queue, mut owner) = setup();
    let specs = [spec("first", b"keep"), spec("second", b"unconfirmed")];
    let jobs = owner.submit(&mut queue, &specs).unwrap();
    let ids = owner.start(&mut queue, &jobs).unwrap();
    let first = owner.dispatch(&queue, ids[0]).unwrap();
    let second = owner.dispatch(&queue, ids[1]).unwrap();
    let (_, reply) = run_fixture("attempt-echo", first.request());
    let valid = first.complete(
        EMPTY,
        Completion::Exited {
            exit: reply.status,
            frame: Some(&reply.stdout),
        },
    );
    let incomplete = second.complete(ProcessCleanup::Unconfirmed, Completion::LaunchFailed);
    let before = site.bytes();
    assert!(matches!(
        owner.record(&mut queue, vec![valid, incomplete]),
        Err(FixtureError::Custody(ReleaseError::Observation(
            RecoveryError::CleanupUnconfirmed
        )))
    ));
    assert_eq!(site.bytes(), before);
    assert!(site.echoes().iter().all(|path| !path.exists()));
    assert!(owner.dispatch(&queue, ids[1]).is_err());
    queue.cancel_batch(&jobs).unwrap();
    let requests = [finish(ids[0]), finish(ids[1])];
    let before = site.bytes();
    let selection = owner.prepare(&queue, &requests).unwrap();
    assert!(record_trees(selection, &mut queue, ProcessCleanup::Unconfirmed).is_err());
    assert_eq!(site.bytes(), before);
    assert_eq!(owner.refresh(&queue).unwrap(), 2);
    settle(&mut owner, &mut queue, &requests);
    assert!(queue
        .jobs()
        .iter()
        .all(|job| job.state == State::Cancelled && job.attempts == 1));
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert!(site.echoes().is_empty());
}

#[test]
fn a_full_custodian_can_reconcile_and_reuse_all_slots_but_never_adopt_an_old_key() {
    use biolab_core::exchange_log::MAX_PAIRS;
    let (site, mut queue, mut owner) = setup();
    let keys: Vec<_> = (0..=MAX_PAIRS).map(|i| format!("job-{i}")).collect();
    let payload = vec![0x40; MAX_PAYLOAD_BYTES];
    let specs: Vec<_> = keys.iter().map(|key| spec(key, &payload)).collect();
    assert!(matches!(
        owner.submit(&mut queue, &specs),
        Err(FixtureError::BatchSize)
    ));
    let jobs = owner.submit(&mut queue, &specs[..MAX_PAIRS]).unwrap();
    let initial = owner.start(&mut queue, &jobs).unwrap();
    let original = site.bytes();
    assert!(matches!(
        owner.start(&mut queue, &jobs[..1]),
        Err(FixtureError::BatchSize)
    ));
    assert!(matches!(
        owner.submit(&mut queue, &specs[MAX_PAIRS..]),
        Err(FixtureError::BatchSize)
    ));
    assert_eq!(site.bytes(), original);
    let lost = owner.dispatch(&queue, initial[0]).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let requests = initial.iter().copied().map(retry).collect::<Vec<_>>();
    settle(&mut owner, &mut queue, &requests);
    let second = owner.start(&mut queue, &jobs).unwrap();
    assert_eq!(second.len(), MAX_PAIRS);
    assert!(second.iter().all(|id| id.attempt == 2));
    assert!(owner
        .record(
            &mut queue,
            vec![lost.complete(EMPTY, Completion::LaunchFailed)]
        )
        .is_err());
    assert_eq!(owner.inspect(&queue).unwrap().attempts.len(), MAX_PAIRS);
    queue.cancel_batch(&jobs).unwrap();
    let requests = second.iter().copied().map(finish).collect::<Vec<_>>();
    settle(&mut owner, &mut queue, &requests);
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert!(site.echoes().is_empty());
    let mut other = FixtureCustodian::new(&queue, &site.areas, "1", CATALOG).unwrap();
    assert!(matches!(
        other.submit(&mut queue, &specs[..1]),
        Err(FixtureError::MissingContract)
    ));
}

#[test]
fn losing_the_custodian_preserves_the_original_area_and_forbids_adoption() {
    let (site, mut queue, mut owner) = setup();
    let spec = spec("prior", b"opaque");
    owner.submit(&mut queue, &[spec]).unwrap();
    let id = owner.start(&mut queue, &[1]).unwrap()[0];
    let dispatch = owner.dispatch(&queue, id).unwrap();
    echo(&mut owner, &mut queue, dispatch);
    let image = site.bytes();
    let path = site.echoes().pop().unwrap();
    drop(owner);
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let mut successor = FixtureCustodian::new(&queue, &site.areas, "1", CATALOG).unwrap();
    assert_eq!(
        successor.inspect(&queue).unwrap().attempts[0].condition,
        CustodyCondition::NoGuard
    );
    assert!(matches!(
        successor.submit(&mut queue, &[spec]),
        Err(FixtureError::MissingContract)
    ));
    assert!(successor.dispatch(&queue, id).is_err());
    assert!(successor.prepare(&queue, &[finish(id)]).is_err());
    assert!(successor
        .prepare_after_refusal(&queue, &[finish(id)])
        .is_err());
    assert_eq!(successor.refresh(&queue).unwrap(), 0);
    assert_eq!(site.bytes(), image);
    assert_eq!(fs::read(&path).unwrap(), spec.payload);
}
