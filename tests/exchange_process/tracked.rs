//! Integração entre o inventário passivo e as observações da fixture local.
//! Os filhos não recebem o caminho da fila nem das áreas sob custódia.
#[path = "tracked/observer.rs"]
mod observer;

use super::{observe_echo, start_fixture, with_supervisor_loss};
use biolab_core::queue::{
    AreaStatus, ProcessCleanup, Queue, QueueError, RecoveryError, State, TrackedSnapshot,
};
use biolab_core::recovery::{CustodiedAttempt, ReleaseError};
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace};
use std::fs;
use std::path::Path;

fn launch(path: &Path, areas: &Path) -> (Queue, [CustodiedAttempt; 2]) {
    fs::create_dir(areas).unwrap();
    let mut queue = Queue::create_tracked(path, areas).unwrap();
    queue
        .submit_batch(&[("first", "fixture-adapter"), ("second", "fixture-adapter")])
        .unwrap();
    let quota = Quota {
        max_files: 1,
        max_total_bytes: 3,
        max_entries: 2,
    };
    let jobs = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), OutputPlan::new(&["item"], quota).unwrap()))
        .collect();
    let owners = queue.start_custodied_batch(areas, jobs).unwrap();
    (queue, owners.try_into().ok().unwrap())
}

#[test]
fn supervisor_loss_keeps_the_orphan_and_only_a_fresh_observation_requeues_the_survivor() {
    for mode in ["observe", "observation-failure"] {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "orphan-test").unwrap();
        let tree = TaskWorkspace::create(&std::env::temp_dir(), "observer").unwrap();
        let path = root.path().join("queue");
        let areas = root.path().join("areas");
        let (queue, [mut live, mut lost]) = launch(&path, &areas);
        live.write_output(&queue, "item", b"one").unwrap();
        let mut partial = lost.begin_output(&queue, "item", 3).unwrap();
        partial.append(&queue, b"p").unwrap();
        drop(partial);
        drop(lost);
        let before = fs::read(&path).unwrap();
        let (result, cleanup) = with_supervisor_loss(mode, tree.path(), || {
            drop(queue);
            let mut queue = Queue::open_tracked(&path)?;
            let bytes = fs::read(&path).map_err(QueueError::from)?;
            let pair = [before.as_slice(), b"===\n", &bytes].concat();
            let after =
                TrackedSnapshot::parse_reopening(&pair)?.ok_or(QueueError::BindingMismatch)?;
            let seen = after.inspect_areas(&areas)?;
            let held =
                queue.release_custodied(live.recovery(&queue)?, ProcessCleanup::ProcessesRemaining);
            queue.cancel_reviewed(&after, &[2])?;
            let active = live.recovery(&queue)?;
            Ok::<_, ReleaseError>((queue, seen, held, active))
        });
        let (mut queue, seen, held, active) = result.unwrap();
        assert_eq!((seen.interrupted, seen.matching_metadata), (2, 2));
        assert!(matches!(
            held,
            Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
        ));
        let old = areas.join(&seen.areas[1].name).join("item");
        let surviving = areas.join(&seen.areas[0].name).join("item");
        let original = fs::read(&path).unwrap();
        let result = queue.recover_custodied(vec![(active, cleanup)]);
        if mode == "observe" {
            result.unwrap();
            assert!(!surviving.exists());
            let job = queue.get(1).unwrap().clone();
            assert_eq!(job.state, State::Queued);
            let quota = Quota {
                max_files: 0,
                max_total_bytes: 0,
                max_entries: 1,
            };
            let mut retry = queue
                .start_custodied(&job, &areas, OutputPlan::new(&[], quota).unwrap())
                .unwrap();
            assert_eq!(queue.get(1).unwrap().attempts, 2);
            queue.succeed(1).unwrap();
            // A segunda tentativa é apenas administrativa e não tem produtor.
            queue
                .finish_custodied(vec![(
                    retry.terminal(&queue).unwrap(),
                    ProcessCleanup::ConfirmedEmpty,
                )])
                .unwrap();
        } else {
            assert!(matches!(
                result,
                Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
            ));
            assert_eq!(fs::read(&path).unwrap(), original);
            assert_eq!(fs::read(surviving).unwrap(), b"one");
        }
        drop(live);
        drop(queue);
        let reopened = Queue::open_tracked(&path).unwrap();
        let report = reopened.inspect_areas(&areas).unwrap();
        assert_eq!(report.pending_terminal, 1);
        assert_eq!(report.interrupted, usize::from(mode != "observe"));
        assert_eq!(report.unassigned, 0);
        let orphan = report.areas.last().unwrap();
        assert_eq!(orphan.name, seen.areas[1].name);
        assert_eq!(orphan.status, AreaStatus::MetadataMatchUnverified);
        assert_eq!(orphan.attempt.as_ref().unwrap().state, State::Cancelled);
        assert_eq!(fs::read(old).unwrap(), b"p");
        drop(reopened);
        tree.finish().unwrap();
        root.finish().unwrap();
    }
}

#[test]
fn terminal_records_survive_a_live_sibling_until_both_processes_are_reaped() {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "tracked-tree").unwrap();
    let path = root.path().join("queue");
    let areas = root.path().join("areas");
    let (mut queue, [mut first, mut second]) = launch(&path, &areas);
    first.write_output(&queue, "item", b"a").unwrap();
    second.write_output(&queue, "item", b"b").unwrap();
    let mut left = start_fixture("echo");
    let mut right = start_fixture("echo");
    let a = left.0.as_mut().unwrap();
    let b = right.0.as_mut().unwrap();
    queue.cancel_batch(&[1, 2]).unwrap();
    let before = fs::read(&path).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(observe_echo(a), ProcessCleanup::ProcessesRemaining);
    a.kill().unwrap();
    a.wait().unwrap();
    let result = queue.finish_custodied(vec![
        (first.terminal(&queue).unwrap(), observe_echo(a)),
        (second.terminal(&queue).unwrap(), observe_echo(b)),
    ]);
    assert!(matches!(
        result,
        Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
    ));
    let report = queue.inspect_areas(&areas).unwrap();
    assert_eq!(report.pending_terminal, 2);
    for (area, payload) in report.areas.iter().zip([b"a", b"b"]) {
        assert_eq!(
            fs::read(areas.join(&area.name).join("item")).unwrap(),
            payload
        );
    }
    assert_eq!(fs::read(&path).unwrap(), before);
    assert_eq!(observe_echo(b), ProcessCleanup::ProcessesRemaining);
    b.kill().unwrap();
    b.wait().unwrap();
    queue
        .finish_custodied(vec![
            (second.terminal(&queue).unwrap(), observe_echo(b)),
            (first.terminal(&queue).unwrap(), observe_echo(a)),
        ])
        .unwrap();
    drop(queue);
    let queue = Queue::open_tracked(&path).unwrap();
    assert!(queue.inspect_areas(&areas).unwrap().areas.is_empty());
    assert!(queue
        .jobs()
        .iter()
        .all(|job| job.state == State::Cancelled && job.attempts == 1));
    assert!(fs::read_dir(areas).unwrap().next().is_none());
    drop(queue);
    root.finish().unwrap();
}
