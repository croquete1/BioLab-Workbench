//! Recusas reais de remoção e de publicação na fronteira do dono.
use super::{
    with_blocked_unlink, ProcessCleanup, Queue, ReconcileAction, ReconcileRequest, State,
    TaskWorkspace,
};
use biolab_core::exchange::{encode_response, Response, Status};
use biolab_core::queue::{
    fixture::{CaptureEcho, Completion, FixtureCustodian, FixtureSpec, ECHO_FILE},
    TrackedSnapshot,
};
use biolab_core::recovery::{AttemptId, BatchError, Reconciliation, ReleaseError};
use biolab_core::workspace::WorkspaceError;
use std::fs;
use std::path::PathBuf;
use std::process::ExitStatus;

const DESCRIPTOR: &[u8] = include_bytes!("adapter-descriptor-v1.tsv");
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

struct Case {
    owner: FixtureCustodian,
    path: PathBuf,
    areas: PathBuf,
    ids: Vec<AttemptId>,
    _root: TaskWorkspace,
}

impl Case {
    fn new() -> (Self, Queue) {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "custody-refusal").unwrap();
        let path = root.path().join("queue");
        let areas = root.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let mut queue = Queue::create_tracked(&path, &areas).unwrap();
        let mut owner = FixtureCustodian::new(&queue, &areas, "1", DESCRIPTOR).unwrap();
        let specs = ["a", "b"].map(|key| FixtureSpec {
            key,
            descriptor: DESCRIPTOR,
            payload: b"binary\0",
            capture: CaptureEcho::File { max_bytes: 7 },
        });
        let jobs = owner.submit(&mut queue, &specs).unwrap();
        let ids = owner.start(&mut queue, &jobs).unwrap();
        (
            Self {
                owner,
                path,
                areas,
                ids,
                _root: root,
            },
            queue,
        )
    }

    fn image(&self) -> Vec<u8> {
        fs::read(&self.path).unwrap()
    }

    fn echo(&self, id: AttemptId) -> PathBuf {
        let report = TrackedSnapshot::parse(&self.image())
            .unwrap()
            .inspect_areas(&self.areas)
            .unwrap();
        let row = report
            .areas
            .iter()
            .find(|row| {
                row.attempt
                    .as_ref()
                    .is_some_and(|entry| (entry.job_id, entry.attempt) == (id.job_id, id.attempt))
            })
            .unwrap();
        self.areas.join(&row.name).join(ECHO_FILE)
    }

    fn deliver(
        &mut self,
        queue: &mut Queue,
        index: usize,
    ) -> Result<(), biolab_core::queue::fixture::FixtureError> {
        let dispatch = self.owner.dispatch(queue, self.ids[index])?;
        let request = dispatch.request();
        let bytes = encode_response(
            request,
            &Response {
                request_id: request.request_id,
                status: Status::Ok,
                payload: request.payload.clone(),
            },
        );
        let returned = dispatch.complete(
            EMPTY,
            Completion::Exited {
                exit: ExitStatus::default(),
                frame: Some(&bytes),
            },
        );
        self.owner.record(queue, vec![returned]).map(|_| ())
    }
}

fn record(batch: Reconciliation<'_>, queue: &mut Queue) -> Result<(), BatchError> {
    let events = batch
        .requests()
        .map(|r| batch.begin_observation(r.id).unwrap().complete(EMPTY))
        .collect();
    batch.record(queue, events)
}

#[test]
fn refused_second_removal_keeps_both_guards_for_explicit_continuation() {
    let (mut case, mut queue) = Case::new();
    case.owner.interrupt(&mut queue, &case.ids[..1]).unwrap();
    case.deliver(&mut queue, 1).unwrap();
    let requests = [
        ReconcileRequest {
            id: case.ids[0],
            action: ReconcileAction::Retry,
        },
        ReconcileRequest {
            id: case.ids[1],
            action: ReconcileAction::Finish,
        },
    ];
    let first = case.echo(case.ids[0]);
    let second = case.echo(case.ids[1]);
    let before = case.image();
    assert!(case.owner.prepare_after_refusal(&queue, &requests).is_err());
    let batch = case.owner.prepare(&queue, &requests).unwrap();
    let failure = with_blocked_unlink(&second, || record(batch, &mut queue));
    assert!(matches!(
        failure,
        Err(BatchError::Release(ReleaseError::Workspace(
            WorkspaceError::Io(_)
        )))
    ));
    assert_eq!(case.image(), before);
    assert!(!first.parent().unwrap().try_exists().unwrap());
    assert_eq!(fs::read(&second).unwrap(), b"binary\0");
    drop(queue);
    let mut queue = Queue::open_tracked(&case.path).unwrap();
    assert_eq!(case.owner.refresh(&queue).unwrap(), 2);
    assert!(case.owner.prepare(&queue, &requests).is_err());
    let batch = case.owner.prepare_after_refusal(&queue, &requests).unwrap();
    assert_eq!(batch.continuations().count(), 1);
    let stale = batch.begin_observation(case.ids[0]).unwrap();
    drop(batch);
    let batch = case.owner.prepare_after_refusal(&queue, &requests).unwrap();
    let other = batch.begin_observation(case.ids[1]).unwrap();
    assert!(matches!(
        batch.record(
            &mut queue,
            vec![stale.complete(EMPTY), other.complete(EMPTY)]
        ),
        Err(BatchError::ObservationsMismatch)
    ));
    assert_eq!(case.image(), before);
    let batch = case.owner.prepare_after_refusal(&queue, &requests).unwrap();
    record(batch, &mut queue).unwrap();
    assert_eq!(case.owner.refresh(&queue).unwrap(), 0);
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
    assert_eq!(queue.get(2).unwrap().state, State::Succeeded);
    assert!(fs::read_dir(&case.areas).unwrap().next().is_none());
}

#[test]
fn refused_publication_after_capture_cannot_replay_or_drop_the_echo() {
    let (mut case, mut queue) = Case::new();
    let path = case.path.clone();
    let before = case.image();
    let output = case.echo(case.ids[0]);
    assert!(with_blocked_unlink(&path, || case.deliver(&mut queue, 0)).is_err());
    assert_eq!(case.image(), before);
    assert_eq!(fs::read(&output).unwrap(), b"binary\0");
    assert!(case.owner.dispatch(&queue, case.ids[0]).is_err());
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert!(queue
        .jobs()
        .iter()
        .all(|job| job.state == State::Interrupted));
    assert_eq!(case.owner.refresh(&queue).unwrap(), 2);
    let requests = case
        .ids
        .iter()
        .map(|&id| ReconcileRequest {
            id,
            action: ReconcileAction::Retry,
        })
        .collect::<Vec<_>>();
    let image = case.image();
    let batch = case.owner.prepare(&queue, &requests).unwrap();
    assert!(with_blocked_unlink(&path, || record(batch, &mut queue)).is_err());
    assert_eq!(case.image(), image);
    assert!(fs::read_dir(&case.areas).unwrap().next().is_none());
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(case.owner.refresh(&queue).unwrap(), 2);
    let batch = case.owner.prepare(&queue, &requests).unwrap();
    record(batch, &mut queue).unwrap();
    assert_eq!(case.owner.refresh(&queue).unwrap(), 0);
    let ids = case.owner.start(&mut queue, &[1, 2]).unwrap();
    assert!(ids.iter().all(|id| id.attempt == 2));
    queue.cancel_batch(&[1, 2]).unwrap();
    let requests = ids
        .iter()
        .map(|&id| ReconcileRequest {
            id,
            action: ReconcileAction::Finish,
        })
        .collect::<Vec<_>>();
    record(case.owner.prepare(&queue, &requests).unwrap(), &mut queue).unwrap();
    assert_eq!(case.owner.refresh(&queue).unwrap(), 0);
    assert!(fs::read_dir(&case.areas).unwrap().next().is_none());
}
