//! A referência vem exclusivamente dos blocos entregues pela guarda original.
use super::{OutputPlan, Queue, Quota, ReleaseError, State, TaskWorkspace, WorkspaceError, EMPTY};
use biolab_core::queue::Job;
use biolab_core::recovery::{
    CustodiedAttempt, MAX_OUTPUT_CHUNK_BYTES as CHUNK, MAX_RETAINED_OUTPUT_BYTES as LIMIT,
};
use std::fs;
use std::io::{Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

fn setup() -> (TaskWorkspace, PathBuf, PathBuf, Queue) {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "contents").unwrap();
    let path = root.path().join("queue");
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    (root, path, areas, queue)
}

fn plans(queue: &Queue, quotas: [u64; 2]) -> Vec<(Job, OutputPlan)> {
    queue
        .jobs()
        .iter()
        .cloned()
        .zip(quotas)
        .map(|(job, max_total_bytes)| {
            let plan = OutputPlan::new(
                &["d/e/data", "zero"],
                Quota {
                    max_total_bytes,
                    max_files: 2,
                    max_entries: 5,
                },
            )
            .unwrap();
            (job, plan)
        })
        .collect()
}

fn retry(queue: &mut Queue, owners: &mut [CustodiedAttempt]) -> Result<(), ReleaseError> {
    let pending = owners
        .iter_mut()
        .map(|guard| Ok((guard.recovery(queue)?, EMPTY)))
        .collect::<Result<Vec<_>, ReleaseError>>()?;
    queue.recover_custodied(pending)
}

#[test]
fn aggregate_limit_is_checked_before_the_first_area_and_never_downgraded() {
    let (_root, path, areas, mut queue) = setup();
    let before = fs::read(&path).unwrap();
    for quotas in [[LIMIT, 1], [1, u64::MAX], [u64::MAX, 1], [0, LIMIT + 1]] {
        let Err(error) = queue.start_retaining_outputs(&areas, plans(&queue, quotas)) else {
            panic!("excedeu a quota");
        };
        assert!(matches!(
            error.cause(),
            ReleaseError::Workspace(WorkspaceError::QuotaExceeded)
        ));
        assert_eq!(error.retained_count(), 0);
        assert!(queue.jobs().iter().all(|job| job.attempts == 0));
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
    }
    // Uma segunda fila na mesma raiz não duplica o orçamento. Mesmo
    // depois de reabrir o documento, a guarda original ainda possui os bytes.
    let other_path = _root.path().join("other");
    let mut other = Queue::create_tracked(&other_path, &areas).unwrap();
    other
        .submit_batch(&[("c", "fixture"), ("d", "fixture")])
        .unwrap();
    let other_before = fs::read(&other_path).unwrap();
    let quotas = [CHUNK as u64 + 1, LIMIT - CHUNK as u64 - 1];
    let mut owners = queue
        .start_retaining_outputs(&areas, plans(&queue, quotas))
        .unwrap();
    for (owner, bytes) in owners.iter_mut().zip(quotas) {
        let mut writer = owner.begin_output(&queue, "d/e/data", bytes).unwrap();
        let block = vec![42; CHUNK];
        for start in (0..bytes as usize).step_by(CHUNK) {
            writer
                .append(&queue, &block[..CHUNK.min(bytes as usize - start)])
                .unwrap();
        }
        assert_eq!(writer.complete(&queue).unwrap().bytes, bytes);
        owner.write_output(&queue, "zero", b"").unwrap();
    }
    queue.interrupt_batch(&[1, 2]).unwrap();
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    let Err(error) = other.start_retaining_outputs(&areas, plans(&other, [0, 1])) else {
        panic!("a segunda fila ultrapassou o teto da raiz");
    };
    assert!(matches!(
        error.cause(),
        ReleaseError::Workspace(WorkspaceError::QuotaExceeded)
    ));
    assert_eq!(error.retained_count(), 0);
    assert_eq!(fs::read(&other_path).unwrap(), other_before);
    assert_eq!(fs::read_dir(&areas).unwrap().count(), 2);
    retry(&mut queue, &mut owners).unwrap();
    assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
    let mut next = other
        .start_retaining_outputs(&areas, plans(&other, [LIMIT, 0]))
        .unwrap();
    other.interrupt_batch(&[1, 2]).unwrap();
    retry(&mut other, &mut next).unwrap();
    assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
    assert!(queue
        .jobs()
        .iter()
        .all(|job| job.state == State::Queued && job.attempts == 1));
}

fn replace(path: &Path, offset: u64, byte: u8) {
    let mut file = fs::OpenOptions::new().write(true).open(path).unwrap();
    file.seek(SeekFrom::Start(offset)).unwrap();
    file.write_all(&[byte]).unwrap();
    file.sync_all().unwrap();
}

#[test]
fn equal_size_changes_in_any_chunk_preserve_the_whole_batch_after_reopening() {
    for offset in [0, 8191, 8192, CHUNK as u64] {
        let (_root, path, areas, mut queue) = setup();
        let data = vec![b'x'; CHUNK + 1];
        let mut owners = queue
            .start_retaining_outputs(&areas, plans(&queue, [0, data.len() as u64]))
            .unwrap();
        owners[0].write_output(&queue, "zero", b"").unwrap();
        owners[1].write_output(&queue, "d/e/data", &data).unwrap();
        let report = queue.inspect_areas(&areas).unwrap();
        let file = areas.join(&report.areas[1].name).join("d/e/data");
        queue.interrupt_batch(&[1, 2]).unwrap();
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        let before = fs::read(&path).unwrap();
        replace(&file, offset, b'y');
        assert!(matches!(
            retry(&mut queue, &mut owners),
            Err(ReleaseError::Workspace(WorkspaceError::ContentChanged))
        ));
        assert_eq!(fs::read(&file).unwrap()[offset as usize], b'y');
        replace(&file, offset, b'x');
        assert!(retry(&mut queue, &mut owners).is_err());
        assert_eq!(fs::read(&path).unwrap(), before);
        assert_eq!(fs::read(&file).unwrap(), data);
        assert!(areas.join(&report.areas[0].name).join("zero").is_file());
    }
}

#[test]
fn abandoned_partial_output_must_match_the_actual_prefix_even_on_cancellation() {
    for changed in [true, false] {
        let (_root, path, areas, mut queue) = setup();
        let mut owners = queue
            .start_retaining_outputs(&areas, plans(&queue, [1, 12]))
            .unwrap();
        owners[0].write_output(&queue, "d/e/data", b"a").unwrap();
        let mut writer = owners[1].begin_output(&queue, "d/e/data", 12).unwrap();
        writer.append(&queue, b"one").unwrap();
        writer.append(&queue, b"two").unwrap();
        drop(writer);
        queue.cancel(1).unwrap();
        queue.cancel(2).unwrap();
        let report = queue.inspect_areas(&areas).unwrap();
        let file = areas.join(&report.areas[1].name).join("d/e/data");
        let before = fs::read(&path).unwrap();
        let observations = owners
            .iter_mut()
            .map(|guard| (guard.terminal(&queue).unwrap(), EMPTY))
            .collect();
        if changed {
            replace(&file, 3, b'z');
            assert!(matches!(
                queue.finish_custodied(observations),
                Err(ReleaseError::Workspace(WorkspaceError::ContentChanged))
            ));
            assert_eq!(fs::read(&file).unwrap(), b"onezwo");
            assert_eq!(fs::read(&path).unwrap(), before);
            assert_eq!(fs::read_dir(&areas).unwrap().count(), 2);
        } else {
            queue.finish_custodied(observations).unwrap();
            assert_eq!(fs::read_dir(&areas).unwrap().count(), 0);
        }
    }
}
