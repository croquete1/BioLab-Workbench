//! Percurso completo de uma operação sintética. Os filhos só recebem um frame.
#[path = "contracts/continuity.rs"]
mod continuity;
#[path = "contracts/custodian.rs"]
mod custodian;
#[path = "../../examples/support/fixture_log.rs"]
mod envelope;
#[path = "contracts/limits.rs"]
mod limits;
#[path = "contracts/review.rs"]
mod review;
#[path = "../fixtures/scratch_capacity.rs"]
pub(crate) mod schedule;

use super::{run_fixture, stop_waiting_fixture, Invocation};
use biolab_core::exchange::{ExchangeError, Status, MAX_PAYLOAD_BYTES};
use biolab_core::queue::{
    fixture::{
        record_fixture_batch, CaptureEcho, Completion, FixtureAttempt, FixtureContracts,
        FixtureError, FixtureObservation, FixtureSpec, Reply, ECHO_FILE,
    },
    ProcessCleanup, Queue, QueueError, State, TrackedSnapshot,
};
use biolab_core::recovery::ReleaseError;
use biolab_core::workspace::TaskWorkspace;
use std::fs;
use std::path::PathBuf;

const CATALOG: &[u8] = include_bytes!("../fixtures/adapter-catalog-v1.tsv");
const DESCRIPTOR: &[u8] = include_bytes!("../fixtures/adapter-descriptor-v1.tsv");
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

struct Site {
    path: PathBuf,
    areas: PathBuf,
    _root: TaskWorkspace,
}

impl Site {
    fn new() -> (Self, Queue, FixtureContracts) {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "contract").unwrap();
        let path = root.path().join("queue");
        let areas = root.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let queue = Queue::create_tracked(&path, &areas).unwrap();
        let contracts = FixtureContracts::new(&queue, "1", CATALOG).unwrap();
        (
            Self {
                path,
                areas,
                _root: root,
            },
            queue,
            contracts,
        )
    }

    fn bytes(&self) -> Vec<u8> {
        fs::read(&self.path).unwrap()
    }

    fn echoes(&self) -> Vec<PathBuf> {
        TrackedSnapshot::parse(&self.bytes())
            .unwrap()
            .inspect_areas(&self.areas)
            .unwrap()
            .areas
            .iter()
            .map(|area| self.areas.join(&area.name).join(ECHO_FILE))
            .collect()
    }

    fn clean(&self, queue: &mut Queue, attempts: Vec<FixtureAttempt>) {
        let mut guards: Vec<_> = attempts
            .into_iter()
            .map(FixtureAttempt::into_custody)
            .collect();
        let observations = guards
            .iter_mut()
            .map(|owner| (owner.terminal(queue).unwrap(), EMPTY))
            .collect();
        queue.finish_custodied(observations).unwrap();
        assert_eq!(fs::read_dir(&self.areas).unwrap().count(), 0);
        assert!(self.echoes().is_empty());
    }
}

fn spec<'a>(key: &'a str, payload: &'a [u8]) -> FixtureSpec<'a> {
    FixtureSpec {
        key,
        descriptor: DESCRIPTOR,
        payload,
        capture: CaptureEcho::File {
            max_bytes: payload.len() as u64,
        },
    }
}

fn observe<'a>(
    queue: &Queue,
    attempt: &'a mut FixtureAttempt,
    invocation: &Invocation,
) -> FixtureObservation<'a> {
    attempt
        .observe(queue)
        .unwrap()
        .complete(
            EMPTY,
            Completion::Exited {
                exit: invocation.status,
                frame: Some(&invocation.stdout),
            },
        )
        .unwrap()
}

fn run(attempt: &FixtureAttempt, queue: &Queue, mode: &str) -> Invocation {
    let request = attempt.request(queue).unwrap();
    assert_eq!(attempt.descriptor().adapter_id, request.adapter_id);
    assert_eq!(
        attempt.descriptor().adapter_version,
        request.adapter_version
    );
    run_fixture(mode, request).1
}

#[test]
fn native_echo_rejection_failure_and_nonzero_exit_commit_together() {
    let (site, mut queue, mut contracts) = Site::new();
    let maximum = vec![0xff; MAX_PAYLOAD_BYTES];
    let entries = [
        spec("binary", &maximum),
        spec("empty", b""),
        spec("rejected", b"no-copy"),
        spec("bad", b"not-complete"),
        spec("nonzero", b"valid-reply"),
        FixtureSpec {
            capture: CaptureEcho::MetadataOnly,
            ..spec("metadata", b"opaque")
        },
    ];
    let ids = contracts.submit(&mut queue, &entries).unwrap();
    let mut attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
    let files = site.echoes();
    let modes = [
        "attempt-echo",
        "attempt-echo",
        "attempt-reject",
        "attempt-truncated",
        "attempt-exit-nonzero",
        "attempt-echo",
    ];
    let before = site.bytes();
    let pending = attempts
        .iter_mut()
        .zip(modes)
        .map(|(attempt, mode)| {
            let invocation = run(attempt, &queue, mode);
            observe(&queue, attempt, &invocation)
        })
        .collect();
    assert_eq!(site.bytes(), before);
    assert!(files.iter().all(|file| !file.exists()));
    let receipts = record_fixture_batch(&mut queue, pending).unwrap();
    assert_eq!(receipts[0].captured_bytes, Some(MAX_PAYLOAD_BYTES as u64));
    assert_eq!(receipts[1].captured_bytes, Some(0));
    assert_eq!(receipts[2].reply, Reply::Valid(Status::Rejected));
    assert_eq!(
        receipts[3].reply,
        Reply::Malformed(ExchangeError::TruncatedPayload)
    );
    assert_eq!(receipts[4].reply, Reply::Valid(Status::Ok));
    assert!(receipts[2..]
        .iter()
        .all(|item| item.captured_bytes.is_none()));
    let states = [
        State::Succeeded,
        State::Succeeded,
        State::Failed,
        State::Failed,
        State::Failed,
        State::Succeeded,
    ];
    for (receipt, expected) in receipts.iter().zip(states) {
        assert_eq!(receipt.state, expected);
        assert_eq!(queue.get(receipt.id.job_id).unwrap().state, expected);
    }
    assert!(attempts
        .iter_mut()
        .all(|item| matches!(item.observe(&queue), Err(FixtureError::Sealed))));
    assert_eq!(fs::read(&files[0]).unwrap(), maximum);
    assert_eq!(fs::metadata(&files[1]).unwrap().len(), 0);
    assert!(files[2..].iter().all(|file| !file.exists()));
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    assert_eq!(contracts.submit(&mut queue, &entries).unwrap(), ids);
    site.clean(&mut queue, attempts);
    assert!(queue.jobs().iter().map(|job| job.state).eq(states));
}

#[test]
fn conflicting_keys_do_not_change_any_row_and_new_observers_cannot_adopt() {
    let (site, mut queue, mut contracts) = Site::new();
    let entry = spec("first", b"same");
    assert_eq!(
        contracts.submit(&mut queue, &[entry, entry]).unwrap(),
        [1, 1]
    );
    let before = site.bytes();
    let changed = FixtureSpec {
        capture: CaptureEcho::MetadataOnly,
        ..entry
    };
    for other in [
        spec("first", b"diff"),
        changed,
        FixtureSpec {
            capture: CaptureEcho::File { max_bytes: 9 },
            ..entry
        },
    ] {
        assert!(matches!(
            contracts.submit(&mut queue, &[spec("new", b""), other]),
            Err(FixtureError::ContractConflict)
        ));
    }
    assert!(matches!(
        contracts.submit(&mut queue, &[spec("new", b"a"), spec("new", b"b")]),
        Err(FixtureError::ContractConflict)
    ));
    assert_eq!(queue.jobs().len(), 1);
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let mut other = FixtureContracts::new(&queue, "1", CATALOG).unwrap();
    assert!(matches!(
        other.submit(&mut queue, &[entry]),
        Err(FixtureError::MissingContract)
    ));
    assert!(matches!(
        other.start(&mut queue, &site.areas, &[1]),
        Err(FixtureError::MissingContract)
    ));
    assert_eq!(contracts.submit(&mut queue, &[entry]).unwrap(), [1]);
    assert_eq!(site.bytes(), before);
    assert!(site.echoes().is_empty());
}

#[test]
fn checks_catalog_output_and_all_payloads_before_registering_the_first_key() {
    let (site, mut queue, mut contracts) = Site::new();
    let original = site.bytes();
    let first = spec("one", b"private");
    let other = spec("two", b"123");
    let cpu = include_bytes!("../fixtures/exchange-demo-v1.tsv");
    let oversized = vec![1; MAX_PAYLOAD_BYTES + 1];
    let changed = String::from_utf8_lossy(DESCRIPTOR).replace("2048", "2049");
    for invalid in [
        spec("bad name", b""),
        spec("too-big", &oversized),
        FixtureSpec {
            descriptor: cpu,
            ..other
        },
        FixtureSpec {
            descriptor: changed.as_bytes(),
            ..other
        },
        FixtureSpec {
            descriptor: b"private",
            ..other
        },
        FixtureSpec {
            capture: CaptureEcho::File { max_bytes: 2 },
            ..other
        },
        FixtureSpec {
            capture: CaptureEcho::File { max_bytes: 65537 },
            ..other
        },
    ] {
        let error = contracts.submit(&mut queue, &[first, invalid]).unwrap_err();
        assert!(!format!("{error} {error:?}").contains("private"));
        assert_eq!(site.bytes(), original);
    }
    let mut zero = FixtureContracts::new(&queue, "1", cpu).unwrap();
    let no_disk = FixtureSpec {
        descriptor: cpu,
        ..first
    };
    assert!(matches!(
        zero.submit(&mut queue, &[no_disk]),
        Err(FixtureError::OutputLimit)
    ));
    assert_eq!(site.bytes(), original);
    let no_file = FixtureSpec {
        capture: CaptureEcho::MetadataOnly,
        ..no_disk
    };
    assert_eq!(zero.submit(&mut queue, &[no_file]).unwrap(), [1]);
    assert!(FixtureContracts::new(&queue, "2", CATALOG).is_err());
    let plain = Queue::open(&site.path.with_extension("legacy")).unwrap();
    assert!(matches!(
        FixtureContracts::new(&plain, "1", CATALOG),
        Err(FixtureError::Custody(ReleaseError::Queue(
            QueueError::CustodyRequired
        )))
    ));
}

#[test]
fn bounded_registration_and_fifo_never_create_a_partial_batch() {
    let (site, mut queue, mut contracts) = Site::new();
    let keys: Vec<_> = (1..=33).map(|n| format!("job-{n}")).collect();
    let all: Vec<_> = keys.iter().map(|key| spec(key, b"same")).collect();
    assert!(contracts.submit(&mut queue, &[]).is_err());
    assert!(contracts.submit(&mut queue, &all).is_err());
    assert!(queue.jobs().is_empty());
    let ids = contracts.submit(&mut queue, &all[..32]).unwrap();
    assert_eq!(contracts.submit(&mut queue, &all[..32]).unwrap(), ids);
    let before = site.bytes();
    assert!(matches!(
        contracts.submit(&mut queue, &all[32..]),
        Err(FixtureError::BatchSize)
    ));
    for invalid in [&[][..], &[1, 1], &[1, 3], &[2, 1], &[1, 33]] {
        assert!(contracts.start(&mut queue, &site.areas, invalid).is_err());
        assert_eq!(site.bytes(), before);
        assert_eq!(fs::read_dir(&site.areas).unwrap().count(), 0);
    }
    let mut attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
    let observations = attempts
        .iter_mut()
        .rev()
        .map(|item| {
            item.observe(&queue)
                .unwrap()
                .complete(EMPTY, Completion::LaunchFailed)
                .unwrap()
        })
        .collect();
    let receipts = record_fixture_batch(&mut queue, observations).unwrap();
    assert_eq!(receipts.len(), 32);
    assert!(receipts
        .iter()
        .all(|item| item.state == State::Failed && item.captured_bytes.is_none()));
    site.clean(&mut queue, attempts);
}

#[test]
fn retry_cannot_accept_the_previous_native_echo_after_interruption() {
    let (site, mut queue, mut contracts) = Site::new();
    let specs = [spec("retry", b"private")];
    let ids = contracts.submit(&mut queue, &specs).unwrap();
    let mut first = contracts
        .start(&mut queue, &site.areas, &ids)
        .unwrap()
        .pop()
        .unwrap();
    let previous_id = first.request(&queue).unwrap().request_id;
    let old = run(&first, &queue, "attempt-echo");
    let late = observe(&queue, &mut first, &old);
    drop(queue);
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let before = site.bytes();
    assert!(record_fixture_batch(&mut queue, vec![late]).is_err());
    assert_eq!(site.bytes(), before);
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    let mut owner = first.into_custody();
    let recovery = owner.recovery(&queue).unwrap();
    queue.recover_custodied(vec![(recovery, EMPTY)]).unwrap();
    let mut attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
    let second = &mut attempts[0];
    assert_eq!(second.id().attempt, 2);
    assert_ne!(second.request(&queue).unwrap().request_id, previous_id);
    let forged = observe(&queue, second, &old);
    let receipt = record_fixture_batch(&mut queue, vec![forged]).unwrap()[0];
    assert_eq!(receipt.state, State::Failed);
    assert!(matches!(
        receipt.reply,
        Reply::Malformed(ExchangeError::ResponseMismatch {
            field: "request_id"
        })
    ));
    assert!(!site.echoes()[0].exists());
    site.clean(&mut queue, attempts);
}

#[test]
fn mixed_openings_with_identical_keys_cannot_publish_even_the_first_output() {
    let (left, mut queue, mut contracts) = Site::new();
    let (right, mut other, mut foreign) = Site::new();
    let specs = [spec("one", b"first"), spec("two", b"second")];
    let ids = contracts.submit(&mut queue, &specs).unwrap();
    assert_eq!(foreign.submit(&mut other, &specs).unwrap(), ids);
    assert!(contracts.start(&mut other, &right.areas, &ids).is_err());
    let mut a = contracts.start(&mut queue, &left.areas, &ids).unwrap();
    let mut b = foreign.start(&mut other, &right.areas, &ids).unwrap();
    let first = run(&a[0], &queue, "attempt-echo");
    let last = run(&b[1], &other, "attempt-echo");
    let before = (left.bytes(), right.bytes());
    let observations = vec![
        observe(&queue, &mut a[0], &first),
        observe(&other, &mut b[1], &last),
    ];
    assert!(record_fixture_batch(&mut queue, observations).is_err());
    assert_eq!((left.bytes(), right.bytes()), before);
    for site in [&left, &right] {
        assert!(site.echoes().iter().all(|file| !file.exists()));
    }
    queue.cancel_batch(&ids).unwrap();
    other.cancel_batch(&ids).unwrap();
    left.clean(&mut queue, a);
    right.clean(&mut other, b);
}

#[test]
fn cancellation_and_unrecognised_output_block_an_entire_ready_batch() {
    for cancel in [false, true] {
        let (site, mut queue, mut contracts) = Site::new();
        let specs = [spec("first", b"one"), spec("last", b"two")];
        let ids = contracts.submit(&mut queue, &specs).unwrap();
        let mut attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
        let files = site.echoes();
        let ready = attempts
            .iter_mut()
            .map(|item| {
                let response = run(item, &queue, "attempt-echo");
                observe(&queue, item, &response)
            })
            .collect();
        if cancel {
            queue.cancel(2).unwrap();
        } else {
            fs::write(&files[1], b"not ours").unwrap();
        }
        let before = site.bytes();
        assert!(record_fixture_batch(&mut queue, ready).is_err());
        assert_eq!(site.bytes(), before);
        assert!(!files[0].exists());
        assert_eq!(queue.get(1).unwrap().state, State::Running);
        queue.cancel(1).unwrap();
        if !cancel {
            assert_eq!(fs::read(&files[1]).unwrap(), b"not ours");
            fs::remove_file(&files[1]).unwrap(); // Só o autor deste ficheiro de teste o retira.
            queue.cancel(2).unwrap();
        }
        site.clean(&mut queue, attempts);
    }
}

#[test]
fn inconclusive_tree_blocks_capture_and_native_stop_outcomes_are_distinct() {
    let (site, mut queue, mut contracts) = Site::new();
    let entries = [
        spec("cancel", b"a"),
        spec("retry", b"b"),
        spec("missing", b"c"),
    ];
    let ids = contracts.submit(&mut queue, &entries).unwrap();
    let mut attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
    let invocation = run(&attempts[0], &queue, "attempt-echo");
    let before = site.bytes();
    for tree in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        let pending = attempts[0].observe(&queue).unwrap();
        assert!(pending
            .complete(
                tree,
                Completion::Exited {
                    exit: invocation.status,
                    frame: Some(&invocation.stdout),
                }
            )
            .is_err());
        assert_eq!(site.bytes(), before);
        assert!(site.echoes().iter().all(|file| !file.exists()));
    }
    let completions = [
        Completion::Cancelled(stop_waiting_fixture(None)),
        Completion::Interrupted(stop_waiting_fixture(None)),
        Completion::Exited {
            exit: invocation.status,
            frame: None,
        },
    ];
    let observations = attempts
        .iter_mut()
        .zip(completions)
        .map(|(item, end)| item.observe(&queue).unwrap().complete(EMPTY, end).unwrap())
        .collect();
    let results = record_fixture_batch(&mut queue, observations).unwrap();
    assert!(results.iter().map(|r| r.state).eq([
        State::Cancelled,
        State::Interrupted,
        State::Failed
    ]));
    assert_eq!(results[2].reply, Reply::Missing);
    assert!(site.echoes().iter().all(|file| !file.exists()));
    let mut retry = attempts.remove(1).into_custody();
    queue
        .recover_custodied(vec![(retry.recovery(&queue).unwrap(), EMPTY)])
        .unwrap();
    site.clean(&mut queue, attempts);
    assert_eq!(queue.get(2).unwrap().state, State::Queued);
    let mut final_attempts = contracts.start(&mut queue, &site.areas, &[2]).unwrap();
    let success = run(&final_attempts[0], &queue, "attempt-echo");
    let reply = observe(&queue, &mut final_attempts[0], &success);
    let receipt = record_fixture_batch(&mut queue, vec![reply]).unwrap()[0];
    assert_eq!(receipt.state, State::Succeeded);
    assert_eq!(receipt.id.attempt, 2);
    site.clean(&mut queue, final_attempts);
}

#[test]
fn request_ranges_are_checked_before_persisting_an_oversized_job_id() {
    let (site, mut queue, _) = Site::new();
    queue.submit("existing", "fixture-adapter").unwrap();
    drop(queue);
    let raw = String::from_utf8(site.bytes()).unwrap();
    let boundary = biolab_core::exchange::MAX_REQUEST_ID / 1_000;
    let high = raw.replace(
        "\n1\texisting\t",
        &format!("\n{}\texisting\t", boundary - 1),
    );
    assert_ne!(high, raw);
    fs::write(&site.path, high).unwrap();
    let mut queue = Queue::open_tracked(&site.path).unwrap();
    let mut contracts = FixtureContracts::new(&queue, "1", CATALOG).unwrap();
    let before = site.bytes();
    let items = [spec("last", b"test"), spec("overflow", b"test")];
    assert!(matches!(
        contracts.submit(&mut queue, &items),
        Err(FixtureError::RequestIdExhausted)
    ));
    assert_eq!(site.bytes(), before);
    assert_eq!(
        contracts.submit(&mut queue, &items[..1]).unwrap(),
        [boundary]
    );
    queue.cancel(boundary - 1).unwrap();
    let attempts = contracts
        .start(&mut queue, &site.areas, &[boundary])
        .unwrap();
    let output = run(&attempts[0], &queue, "attempt-echo");
    assert!(output.status.success());
    queue.cancel(boundary).unwrap();
    site.clean(&mut queue, attempts);
}

#[test]
fn same_length_overwrite_revokes_the_echo_guard_even_if_the_bytes_return() {
    let (site, mut queue, mut contracts) = Site::new();
    let ids = contracts
        .submit(&mut queue, &[spec("one", b"alpha"), spec("two", b"bravo")])
        .unwrap();
    let mut tasks = contracts.start(&mut queue, &site.areas, &ids).unwrap();
    let batch = tasks
        .iter_mut()
        .map(|task| {
            let reply = run(task, &queue, "attempt-echo");
            observe(&queue, task, &reply)
        })
        .collect();
    record_fixture_batch(&mut queue, batch).unwrap();
    let mut guards: Vec<_> = tasks
        .into_iter()
        .map(FixtureAttempt::into_custody)
        .collect();
    let before = site.bytes();
    let paths = site.echoes();
    for new_data in [b"other", b"bravo"] {
        fs::write(&paths[1], new_data).unwrap();
        let pending = guards
            .iter_mut()
            .map(|guard| (guard.terminal(&queue).unwrap(), EMPTY))
            .collect();
        assert!(
            queue.finish_custodied(pending).is_err(),
            "a alteração exige preservação"
        );
        assert_eq!(site.bytes(), before);
        assert_eq!(&fs::read(&paths[0]).unwrap(), b"alpha");
        assert_eq!(&fs::read(&paths[1]).unwrap(), new_data);
    }
}
