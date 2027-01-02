//! A testemunha da fixture observa dois processos conhecidos. Os dados da
//! fila e as suas guardas mantêm-se noutro processo e noutro diretório.
use super::{launch, with_supervisor_loss};
use crate::{ChildGuard, FIXTURE_TIMEOUT};
use biolab_core::queue::history::{
    check_recovery_hold, read_history_file, save_capture, Capture, HistoryError, RecoveryHistory,
};
use biolab_core::queue::{
    check_tracked_reopening, ProcessCleanup, Queue, QueueError, RecoveryError, State,
    TrackedSnapshot,
};
use biolab_core::recovery::{BatchError, ReconcileAction, ReconcileRequest, ReleaseError};
use biolab_core::workspace::TaskWorkspace;
use std::fs;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

fn temporary() -> TaskWorkspace {
    TaskWorkspace::create(&std::env::temp_dir(), "observer-loss").unwrap()
}

fn extend(prior: &[u8], decision: &str, queue: &Queue, areas: &Path) -> String {
    Capture::After {
        previous: prior,
        decision,
    }
    .from_queue(queue, areas)
    .unwrap()
}

fn verify_history(raw: &str, path: &Path, areas: &Path, reconciled: bool) {
    let history = RecoveryHistory::parse(raw.as_bytes())
        .unwrap()
        .inspect_current(path, areas)
        .unwrap();
    let remaining = if reconciled { 0 } else { 2 };
    assert_eq!(history.steps().len(), if reconciled { 3 } else { 2 });
    assert_eq!(history.pending(), remaining);
    assert_eq!(history.local().unwrap().matching, remaining);
    assert_eq!(history.attempts()[1].cancelled_at, Some(2));
    for row in history.attempts() {
        assert_eq!(row.interrupted_at, Some(1));
        assert_eq!(row.released_at, reconciled.then_some(3));
    }
}

fn check_payloads(areas: &Path, snapshot: &TrackedSnapshot) {
    let report = snapshot.inspect_areas(areas).unwrap();
    assert_eq!(report.matching_metadata, 2);
    assert_eq!(report.unassigned, 0);
    for (area, payload) in report.areas.iter().zip([b"one".as_slice(), b"p"]) {
        assert_eq!(
            fs::read(areas.join(&area.name).join("item")).unwrap(),
            payload
        );
    }
}

#[test]
fn two_observer_losses_require_both_witnesses_before_mixed_reconciliation() {
    for mode in ["witness", "witness-failure"] {
        let session = temporary();
        let trees = [temporary(), temporary()];
        let path = session.path().join("queue");
        let areas = session.path().join("areas");
        let (queue, [mut a, mut b]) = launch(&path, &areas);
        a.write_output(&queue, "item", b"one").unwrap();
        let mut partial = b.begin_output(&queue, "item", 3).unwrap();
        partial.append(&queue, b"p").unwrap();
        drop(partial);
        let before = fs::read(&path).unwrap();
        let start = Capture::Begin.from_queue(&queue, &areas).unwrap();
        let previous = session.path().join("cancelled.tsv");
        let archive = session.path().join("final.tsv");
        let first = a.attempt_id();
        let second = b.attempt_id();
        let requests = [
            ReconcileRequest {
                id: first,
                action: ReconcileAction::Retry,
            },
            ReconcileRequest {
                id: second,
                action: ReconcileAction::Finish,
            },
        ];
        let mut guards = [b, a];
        let ((outcome, right), left) = with_supervisor_loss("witness", trees[0].path(), || {
            with_supervisor_loss(mode, trees[1].path(), || {
                drop(queue);
                let mut queue = Queue::open_tracked(&path).unwrap();
                let after = fs::read(&path).unwrap();
                let pair = [before.as_slice(), b"===\n", &after].concat();
                let snapshot = TrackedSnapshot::parse_reopening(&pair).unwrap().unwrap();
                let interruption = extend(start.as_bytes(), "interrupt", &queue, &areas);
                queue.cancel_reviewed(&snapshot, &[2]).unwrap();
                let history = extend(interruption.as_bytes(), "cancel\t2/1", &queue, &areas);
                save_capture(&previous, history.as_bytes()).unwrap();
                let cancelled = fs::read(&path).unwrap();
                let unknown = ProcessCleanup::Unconfirmed;
                let [b, a] = &mut guards;
                assert!(matches!(
                    queue.reconcile_custodied(
                        vec![(a.recovery(&queue).unwrap(), unknown)],
                        vec![(b.terminal(&queue).unwrap(), unknown)],
                    ),
                    Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
                ));
                assert_eq!(fs::read(&path).unwrap(), cancelled);
                check_payloads(&areas, &TrackedSnapshot::parse(&cancelled).unwrap());
                let batch = queue
                    .prepare_reconciliation(&areas, &mut guards, &requests)
                    .unwrap()
                    .with_history(Some(&previous), &archive)
                    .unwrap();
                let retry = batch.begin_observation(first).unwrap();
                let terminal = batch.begin_observation(second).unwrap();
                (queue, batch, retry, terminal, cancelled, history)
            })
        });
        let (mut queue, batch, retry, terminal, cancelled, mut history) = outcome;
        assert_eq!(left, ProcessCleanup::ConfirmedEmpty);
        assert_eq!(read_history_file(&previous).unwrap(), history.as_bytes());
        let result = batch.record(
            &mut queue,
            vec![terminal.complete(right), retry.complete(left)],
        );
        let change = Capture::After {
            previous: history.as_bytes(),
            decision: "reconcile\tretry/1/1\tfinish/2/1",
        }
        .from_queue(&queue, &areas);
        if mode == "witness" {
            result.unwrap();
            history = change.unwrap();
            assert_eq!(read_history_file(&archive).unwrap(), history.as_bytes());
            assert_eq!(queue.get(1).unwrap().state, State::Queued);
            assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
        } else {
            assert!(matches!(
                result,
                Err(BatchError::Release(ReleaseError::Observation(
                    RecoveryError::CleanupUnconfirmed
                )))
            ));
            assert!(!archive.try_exists().unwrap());
            assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
            assert_eq!(change, Err(HistoryError::DifferentStorage(3)));
            assert_eq!(fs::read(&path).unwrap(), cancelled);
            check_payloads(&areas, &TrackedSnapshot::parse(&cancelled).unwrap());
        }
        let expected = queue.jobs().to_vec();
        drop(queue);
        verify_history(&history, &path, &areas, mode == "witness");
        let reopened = Queue::open_tracked(&path).unwrap();
        assert_eq!(reopened.jobs(), expected);
        assert!(reopened.jobs().iter().all(|job| job.attempts == 1));
        assert_eq!(reopened.get(2).unwrap().state, State::Cancelled);
        drop(reopened);
        drop(guards);
        for tree in trees {
            tree.finish().unwrap();
        }
        session.finish().unwrap();
    }
}

const OWNER_CASE: &str =
    "tracked::observer::loss_of_every_custodian_preserves_the_interrupted_queue_and_partial_output";
const CHILD_ENV: &str = "BIOLAB_TEST_FIXED_CUSTODIAN";

fn hold_areas() -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", OWNER_CASE]));
    let root = Path::new("batch");
    fs::create_dir(root).unwrap();
    let (queue, [mut a, mut b]) = launch(&root.join("queue"), &root.join("areas"));
    a.write_output(&queue, "item", b"one").unwrap();
    let mut partial = b.begin_output(&queue, "item", 3).unwrap();
    partial.append(&queue, b"p").unwrap();
    let initial = Capture::Begin
        .from_queue(&queue, &root.join("areas"))
        .unwrap();
    save_capture(&root.join("before.tsv"), initial.as_bytes()).unwrap();
    fs::File::create_new(root.join("custodian-ready")).unwrap();
    std::thread::sleep(Duration::from_secs(30));
    panic!("o processo detentor das guardas não foi interrompido")
}

#[test]
fn loss_of_every_custodian_preserves_the_interrupted_queue_and_partial_output() {
    match std::env::var(CHILD_ENV) {
        Ok(value) if value == "hold" => hold_areas(),
        Err(std::env::VarError::NotPresent) => (),
        _ => panic!("modo desconhecido"),
    }
    let session = temporary();
    let tree = temporary();
    let root = session.path().join("batch");
    let path = root.join("queue");
    let areas = root.join("areas");
    let mut command = Command::new(std::env::current_exe().unwrap());
    command
        .args(["--exact", OWNER_CASE])
        .env_clear()
        .env(CHILD_ENV, "hold")
        .env("RUST_TEST_NOCAPTURE", "1")
        .stderr(Stdio::inherit())
        .current_dir(session.path())
        .stdin(Stdio::null())
        .stdout(Stdio::null());
    #[cfg(windows)]
    for name in ["SystemRoot", "WINDIR"] {
        if let Some(value) = std::env::var_os(name) {
            command.env(name, value);
        }
    }
    let mut guard = ChildGuard(Some(command.spawn().unwrap()));
    let owner = guard.0.as_mut().unwrap();
    // Só o arranque do detentor: uma VM sobrecarregada pode exceder o prazo das trocas.
    let deadline = Instant::now() + 6 * FIXTURE_TIMEOUT;
    while !root.join("custodian-ready").exists() {
        let exit = owner.try_wait().unwrap();
        assert!(
            exit.is_none(),
            "o detentor terminou antes de ficar pronto: {exit:?}"
        );
        assert!(
            Instant::now() < deadline,
            "o detentor não ficou pronto a tempo"
        );
        std::thread::sleep(Duration::from_millis(10));
    }
    let before = fs::read(&path).unwrap();
    assert!(matches!(
        Queue::open_tracked(&path),
        Err(QueueError::Locked)
    ));
    let initial = read_history_file(&root.join("before.tsv")).unwrap();
    let ((recorded, history), observed) = with_supervisor_loss("witness", tree.path(), || {
        assert!(owner.try_wait().unwrap().is_none());
        owner.kill().unwrap();
        assert!(!owner.wait().unwrap().success());
        assert_eq!(fs::read(&path).unwrap(), before);
        let mut queue = Queue::open_tracked(&path).unwrap();
        let after = fs::read(&path).unwrap();
        let pair = [before.as_slice(), b"===\n", &after].concat();
        assert!(check_tracked_reopening(&pair).unwrap().is_some());
        let interruption = extend(&initial, "interrupt", &queue, &areas);
        assert!(matches!(
            queue.requeue_batch(&[1, 2]),
            Err(QueueError::CustodyRequired)
        ));
        queue
            .cancel_reviewed(&TrackedSnapshot::parse(&after).unwrap(), &[2])
            .unwrap();
        let history = extend(interruption.as_bytes(), "cancel\t2/1", &queue, &areas);
        (fs::read(&path).unwrap(), history)
    });
    assert_eq!(observed, ProcessCleanup::ConfirmedEmpty);
    verify_history(&history, &path, &areas, false);
    let after = root.join("after.tsv");
    let before = root.join("before.tsv");
    save_capture(&after, history.as_bytes()).unwrap();
    let hold = check_recovery_hold(&before, &after, &path, &areas, &[(2, 1)]).unwrap();
    assert_eq!((hold.newly_interrupted, hold.newly_cancelled), (2, 1));
    assert_eq!((hold.interrupted, hold.pending_terminal), (1, 1));
    assert_eq!(hold.retained_bindings, 2);
    assert_eq!(
        check_recovery_hold(&before, &after, &path, &areas, &[(1, 1)]),
        Err(HistoryError::HoldConflict)
    );
    assert_eq!(
        initial,
        read_history_file(&root.join("before.tsv")).unwrap()
    );
    // Mesmo conhecer a saída dos dois processos não reconstitui as guardas.
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert!(matches!(queue.requeue(1), Err(QueueError::CustodyRequired)));
    let report = queue.inspect_areas(&areas).unwrap();
    assert_eq!((report.interrupted, report.pending_terminal), (1, 1));
    assert_eq!(fs::read(&path).unwrap(), recorded);
    check_payloads(&areas, &TrackedSnapshot::parse(&recorded).unwrap());
    drop(queue);
    tree.finish().unwrap();
    session.finish().unwrap();
}
