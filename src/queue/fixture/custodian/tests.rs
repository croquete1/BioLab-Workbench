//! Falhas depois de substituir o documento e antes de confirmar a pasta.
use super::*;
use crate::exchange::{encode_response, Response, Status};
use crate::queue::fixture::CaptureEcho;
use crate::queue::State;
use crate::recovery::{CustodyCondition, ReconcileAction};
use crate::workspace::TaskWorkspace;
use std::fs;
use std::io;
use std::process::ExitStatus;

const DESCRIPTOR: &[u8] = include_bytes!("../../../../tests/fixtures/adapter-descriptor-v1.tsv");
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

fn refuse_sync(_: &Path) -> io::Result<()> {
    Err(io::Error::other("simulação depois da substituição"))
}

fn spec() -> FixtureSpec<'static> {
    FixtureSpec {
        key: "key",
        descriptor: DESCRIPTOR,
        payload: b"binary\0",
        capture: CaptureEcho::File { max_bytes: 7 },
    }
}

fn uncertain<T>(result: Result<T, FixtureError>) {
    assert!(matches!(
        result,
        Err(FixtureError::Custody(ReleaseError::Queue(
            QueueError::DurabilityUncertain(_)
        )))
    ));
}

fn reconcile(
    owner: &mut FixtureCustodian,
    queue: &mut Queue,
    request: ReconcileRequest,
) -> Result<(), BatchError> {
    let batch = owner.prepare(queue, &[request]).unwrap();
    let pending = batch.begin_observation(request.id).unwrap();
    batch.record(queue, vec![pending.complete(EMPTY)])
}

#[test]
fn keep_all_originals_until_each_uncertain_publication_is_reopened() {
    let site = TaskWorkspace::create(&std::env::temp_dir(), "custodian").unwrap();
    let path = site.path().join("queue");
    let areas = site.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    let mut owner = FixtureCustodian::new(&queue, &areas, "1", DESCRIPTOR).unwrap();
    let first = AttemptId {
        job_id: 1,
        attempt: 1,
    };
    queue.sync_directory = refuse_sync;
    uncertain(owner.submit(&mut queue, &[spec()]));
    let submitted = fs::read(&path).unwrap();
    assert!(owner.start(&mut queue, &[1]).is_err());
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(owner.submit(&mut queue, &[spec()]).unwrap(), [1]);
    assert_eq!(fs::read(&path).unwrap(), submitted);

    queue.sync_directory = refuse_sync;
    uncertain(owner.start(&mut queue, &[1]));
    assert_eq!(owner.held.len(), 1);
    assert!(owner.dispatch(&queue, first).is_err());
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert!(matches!(
        owner.dispatch(&queue, first),
        Err(FixtureError::Sealed)
    ));
    let retry = ReconcileRequest {
        id: first,
        action: ReconcileAction::Retry,
    };
    let before_retry = fs::read(&path).unwrap();
    queue.sync_directory = refuse_sync;
    assert!(reconcile(&mut owner, &mut queue, retry).is_err());
    assert!(owner.refresh(&queue).is_err());
    assert_eq!(owner.held.len(), 1);
    let after_retry = fs::read(&path).unwrap();
    drop(queue);
    // Restaurar só o documento anterior não restabelece a guarda removida.
    fs::write(&path, &before_retry).unwrap();
    let stale = Queue::open_tracked(&path).unwrap();
    assert!(owner.refresh(&stale).is_err());
    assert_eq!(owner.held.len(), 1);
    drop(stale);
    fs::write(&path, &after_retry).unwrap();
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert!(owner.prepare(&queue, &[retry]).is_err());
    assert_eq!(queue.get(1).unwrap().state, State::Queued);

    let second = owner.start(&mut queue, &[1]).unwrap()[0];
    assert_eq!(second.attempt, 2);
    let dispatch = owner.dispatch(&queue, second).unwrap();
    let response = encode_response(
        dispatch.request(),
        &Response {
            request_id: dispatch.request().request_id,
            status: Status::Ok,
            payload: spec().payload.to_vec(),
        },
    );
    let returned = dispatch.complete(
        EMPTY,
        Completion::Exited {
            exit: ExitStatus::default(),
            frame: Some(&response),
        },
    );
    queue.sync_directory = refuse_sync;
    uncertain(owner.record(&mut queue, vec![returned]));
    let visible = fs::read(&path).unwrap();
    assert_eq!(owner.held.len(), 1);
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Succeeded);
    assert!(owner.dispatch(&queue, second).is_err());
    assert!(owner.start(&mut queue, &[1]).is_err());
    assert!(matches!(
        owner.check_log(&queue, &[second], "1", &mut &[][..]),
        Err(LogReviewError::Selection)
    ));
    assert_eq!(fs::read(&path).unwrap(), visible);
    let finish = ReconcileRequest {
        id: second,
        action: ReconcileAction::Finish,
    };
    assert!(matches!(
        owner.inspect(&queue).unwrap().attempts[0].condition,
        CustodyCondition::AwaitingObservation {
            action: ReconcileAction::Finish,
            already_removed: false
        }
    ));
    queue.sync_directory = refuse_sync;
    assert!(matches!(
        reconcile(&mut owner, &mut queue, finish),
        Err(BatchError::Release(ReleaseError::Queue(
            QueueError::DurabilityUncertain(_)
        )))
    ));
    assert!(owner.refresh(&queue).is_err());
    assert_eq!(owner.held.len(), 1);
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(owner.refresh(&queue).unwrap(), 0);
    assert!(owner.prepare(&queue, &[finish]).is_err());
    assert_eq!(owner.submit(&mut queue, &[spec()]).unwrap(), [1]);
    assert_eq!(queue.get(1).unwrap().attempts, 2);
    assert!(fs::read_dir(&areas).unwrap().next().is_none());
    drop(owner);
    drop(queue);
    site.finish().unwrap();
}
