//! A testemunha da fixture observa dois processos conhecidos. Os dados da
//! fila e as suas guardas mantêm-se noutro processo e noutro diretório.
use super::{launch, with_supervisor_loss};
use crate::{ChildGuard, FIXTURE_TIMEOUT};
use biolab_core::queue::{
    check_tracked_reopening, ProcessCleanup, Queue, QueueError, RecoveryError, State,
    TrackedSnapshot,
};
use biolab_core::recovery::ReleaseError;
use biolab_core::workspace::TaskWorkspace;
use std::fs;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

fn temporary() -> TaskWorkspace {
    TaskWorkspace::create(&std::env::temp_dir(), "observer-loss").unwrap()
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
        let ((outcome, right), left) = with_supervisor_loss("witness", trees[0].path(), || {
            with_supervisor_loss(mode, trees[1].path(), || {
                drop(queue);
                let mut queue = Queue::open_tracked(&path).unwrap();
                let after = fs::read(&path).unwrap();
                let pair = [before.as_slice(), b"===\n", &after].concat();
                let snapshot = TrackedSnapshot::parse_reopening(&pair).unwrap().unwrap();
                queue.cancel_reviewed(&snapshot, &[2]).unwrap();
                let cancelled = fs::read(&path).unwrap();
                let unknown = ProcessCleanup::Unconfirmed;
                assert!(matches!(
                    queue.reconcile_custodied(
                        vec![(a.recovery(&queue).unwrap(), unknown)],
                        vec![(b.terminal(&queue).unwrap(), unknown)],
                    ),
                    Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
                ));
                assert_eq!(fs::read(&path).unwrap(), cancelled);
                check_payloads(&areas, &TrackedSnapshot::parse(&cancelled).unwrap());
                let retry = a.recovery(&queue).unwrap();
                let terminal = b.terminal(&queue).unwrap();
                (queue, retry, terminal, cancelled)
            })
        });
        let (mut queue, retry, terminal, cancelled) = outcome;
        assert_eq!(left, ProcessCleanup::ConfirmedEmpty);
        let result = queue.reconcile_custodied(vec![(retry, left)], vec![(terminal, right)]);
        if mode == "witness" {
            result.unwrap();
            assert_eq!(queue.get(1).unwrap().state, State::Queued);
            assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
        } else {
            assert!(matches!(
                result,
                Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
            ));
            assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
            assert_eq!(fs::read(&path).unwrap(), cancelled);
            check_payloads(&areas, &TrackedSnapshot::parse(&cancelled).unwrap());
        }
        let expected = queue.jobs().to_vec();
        drop(queue);
        let reopened = Queue::open_tracked(&path).unwrap();
        assert_eq!(reopened.jobs(), expected);
        assert!(reopened.jobs().iter().all(|job| job.attempts == 1));
        assert_eq!(reopened.get(2).unwrap().state, State::Cancelled);
        drop(reopened);
        drop((a, b));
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
    let deadline = Instant::now() + FIXTURE_TIMEOUT;
    while !root.join("custodian-ready").exists() {
        assert!(Instant::now() < deadline && owner.try_wait().unwrap().is_none());
        std::thread::sleep(Duration::from_millis(10));
    }
    let before = fs::read(&path).unwrap();
    assert!(matches!(
        Queue::open_tracked(&path),
        Err(QueueError::Locked)
    ));
    let (recorded, observed) = with_supervisor_loss("witness", tree.path(), || {
        assert!(owner.try_wait().unwrap().is_none());
        owner.kill().unwrap();
        assert!(!owner.wait().unwrap().success());
        assert_eq!(fs::read(&path).unwrap(), before);
        let mut queue = Queue::open_tracked(&path).unwrap();
        let after = fs::read(&path).unwrap();
        let pair = [before.as_slice(), b"===\n", &after].concat();
        assert!(check_tracked_reopening(&pair).unwrap().is_some());
        assert!(matches!(
            queue.requeue_batch(&[1, 2]),
            Err(QueueError::CustodyRequired)
        ));
        queue
            .cancel_reviewed(&TrackedSnapshot::parse(&after).unwrap(), &[2])
            .unwrap();
        fs::read(&path).unwrap()
    });
    assert_eq!(observed, ProcessCleanup::ConfirmedEmpty);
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
