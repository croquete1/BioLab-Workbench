//! Testes da fila persistente (F02.2): estados, idempotência, gravação atómica e recuperação.
//! Identificadores sintéticos; nenhuma tarefa é executada.

use biolab_core::queue::{
    AttemptOutcome, ProcessCleanup, Queue, QueueError, RecoveryError, State, HEADER,
};
use biolab_core::workspace::{OutputPlan, Quota, OWNER_MARKER};
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

#[path = "queue/continuity.rs"]
mod continuity;

const LOCK_MARKER: &[u8] = b"biolab-queue-lock\t2\n";

struct Dir(PathBuf);

impl Dir {
    fn new() -> Self {
        static N: AtomicU64 = AtomicU64::new(0);
        let path = std::env::temp_dir().join(format!(
            "biolab-queue-test-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn file(&self) -> PathBuf {
        self.0.join("queue.tsv")
    }
}

impl Drop for Dir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn reopening_projection(before: &[u8], dir: &Dir) -> Option<biolab_core::queue::ReopeningSummary> {
    let mut pair = before.to_vec();
    pair.extend_from_slice(b"---\n");
    pair.extend_from_slice(&fs::read(dir.file()).unwrap());
    biolab_core::queue::check_reopening(&pair).unwrap()
}

fn assert_description(dir: &Dir, fixture: &str) {
    // Exercitar o transporte da CLI sobre os bytes persistidos, sem converter o TSV no teste.
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(["describe-queue", "1"])
        .stdin(fs::File::open(dir.file()).unwrap())
        .output()
        .unwrap();
    assert!(output.status.success());
    assert!(output.stderr.is_empty());
    assert_eq!(output.stdout, fixture.replace("\r\n", "\n").as_bytes());
}

#[test]
fn shared_recovery_descriptions_match_persisted_queue_and_second_open() {
    let dir = Dir::new();
    let before = include_str!("fixtures/queue-before-v1.tsv").replace("\r\n", "\n");
    let expected = before.replace("\trunning\t", "\tinterrupted\t");
    assert_ne!(before, expected);
    fs::write(dir.file(), &before).unwrap();
    assert_description(&dir, include_str!("fixtures/queue-before-v1.json"));
    assert_eq!(fs::read(dir.file()).unwrap(), before.as_bytes());

    let recovered_jobs = biolab_core::queue::parse_document(expected.as_bytes()).unwrap();
    for _ in 0..2 {
        let queue = Queue::open(&dir.file()).unwrap();
        assert_eq!(queue.jobs(), recovered_jobs);
        drop(queue);
        assert_eq!(fs::read(dir.file()).unwrap(), expected.as_bytes());
        let report = reopening_projection(before.as_bytes(), &dir).unwrap();
        assert_eq!(report.running_to_interrupted, 2);
        assert_eq!(report.cancelled, 2);
        assert_eq!(report.failed, 1);
        assert_eq!(report.total_attempts, 3007);
        assert_description(&dir, include_str!("fixtures/queue-reopened-v1.json"));
    }
}

// O cwd pertence ao processo inteiro; só o processo filho o pode mudar.
#[test]
fn relative_queue_stays_bound_to_open_directory() {
    let dir = Dir::new();
    let original = dir.0.join("original");
    let other = dir.0.join("other");
    fs::create_dir(&original).unwrap();
    fs::create_dir(&other).unwrap();
    fs::write(other.join("queue.tsv"), b"fila alheia").unwrap();
    fs::write(other.join("queue.tsv.lock"), b"bloqueio alheio").unwrap();

    // Capturar o relatório do filho: não intercalar a sua saída com libtest.
    let output = std::process::Command::new(std::env::current_exe().unwrap())
        .current_dir(&original)
        .env("BIOLAB_QUEUE_CWD_TEST_CHILD", "1")
        .args(["--ignored", "--exact", "relative_queue_child"])
        .output()
        .unwrap();
    assert!(output.status.success());
    let report = std::str::from_utf8(&output.stdout).unwrap();
    assert_eq!(
        report
            .lines()
            .filter(|line| *line == "test relative_queue_child ... ok")
            .count(),
        1
    );
    assert_eq!(
        report
            .lines()
            .filter(|line| line
                .starts_with("test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured;"))
            .count(),
        1
    );
    assert_eq!(fs::read(other.join("queue.tsv")).unwrap(), b"fila alheia");
    assert_eq!(
        fs::read(other.join("queue.tsv.lock")).unwrap(),
        b"bloqueio alheio"
    );
    assert_eq!(
        fs::read(original.join("queue.tsv.lock")).unwrap(),
        LOCK_MARKER
    );
    let queue = Queue::open(&original.join("queue.tsv")).unwrap();
    assert_eq!(queue.jobs().len(), 2);
    assert_eq!(queue.jobs()[1].key, "second");
}

#[test]
#[ignore = "executado em subprocesso pelo teste de mudança de cwd"]
fn relative_queue_child() {
    // Uma execução genérica de testes ignorados não deve escrever no checkout.
    if std::env::var("BIOLAB_QUEUE_CWD_TEST_CHILD").as_deref() != Ok("1") {
        return;
    }
    let mut queue = Queue::open(std::path::Path::new("queue.tsv")).unwrap();
    queue.submit("first", "x").unwrap();
    std::env::set_current_dir("../other").unwrap();
    queue.submit("second", "x").unwrap();
    drop(queue);
}

#[test]
fn submit_is_idempotent_by_key_and_rejects_conflicts() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    let a = queue.submit("job-a", "fixture-adapter").unwrap();
    assert_eq!(queue.submit("job-a", "fixture-adapter").unwrap(), a);
    assert!(matches!(
        queue.submit("job-a", "other-adapter"),
        Err(QueueError::KeyConflict)
    ));
    let b = queue.submit("job-b", "fixture-adapter").unwrap();
    assert_eq!((a, b), (1, 2));
    assert_eq!(queue.jobs().len(), 2);
    for key in ["", "Job", "../x", "a b"] {
        assert!(matches!(
            queue.submit(key, "fixture-adapter"),
            Err(QueueError::InvalidKey)
        ));
    }
    assert!(matches!(
        queue.submit("job-c", "Bad"),
        Err(QueueError::InvalidAdapter)
    ));
}

#[test]
fn batch_matches_individual_submissions_and_reopen() {
    let dir = Dir::new();
    let other = Dir::new();
    let mut batch = Queue::open(&dir.file()).unwrap();
    let mut individual = Queue::open(&other.file()).unwrap();
    for queue in [&mut batch, &mut individual] {
        assert_eq!(queue.submit("existing", "x").unwrap(), 1);
    }
    let requests = [("b", "y"), ("existing", "x"), ("c", "x"), ("b", "y")];
    let expected: Vec<_> = requests
        .iter()
        .map(|(key, adapter)| individual.submit(key, adapter).unwrap())
        .collect();
    assert_eq!(batch.submit_batch(&requests).unwrap(), expected);
    assert_eq!(expected, [2, 1, 3, 2]);
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(
        fs::read(dir.file()).unwrap(),
        fs::read(other.file()).unwrap()
    );
    drop(batch);
    let mut batch = Queue::open(&dir.file()).unwrap();
    assert_eq!(batch.submit_batch(&requests).unwrap(), expected);
    assert_eq!(batch.start_next().unwrap(), Some(1));
}

#[test]
fn invalid_batch_never_persists_prefix_or_consumes_ids() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("existing", "x").unwrap();
    let before = fs::read(dir.file()).unwrap();
    for (requests, error) in [
        ([("new", "x"), ("existing", "y")], "conflict"),
        ([("new", "x"), ("new", "y")], "conflict"),
        ([("new", "x"), ("Bad", "x")], "key"),
        ([("new", "x"), ("another", "Bad")], "adapter"),
    ] {
        let result = queue.submit_batch(&requests);
        assert!(matches!(
            (result, error),
            (Err(QueueError::KeyConflict), "conflict")
                | (Err(QueueError::InvalidKey), "key")
                | (Err(QueueError::InvalidAdapter), "adapter")
        ));
        assert_eq!(queue.jobs().len(), 1);
        assert_eq!(fs::read(dir.file()).unwrap(), before);
    }
    let oversized = vec![("existing", "x"); biolab_core::queue::MAX_JOBS + 1];
    assert!(matches!(
        queue.submit_batch(&oversized),
        Err(QueueError::Full)
    ));
    assert_eq!(queue.submit_batch(&[("new", "x")]).unwrap(), [2]);
}

#[test]
fn batch_capacity_and_id_exhaustion_are_atomic() {
    use biolab_core::queue::{MAX_JOBS, MAX_JOB_ID};
    use std::fmt::Write as _;

    let dir = Dir::new();
    let mut fixture = format!("{HEADER}\n");
    for id in 1..MAX_JOBS {
        writeln!(fixture, "{id}\tjob-{id}\tx\tqueued\t0").unwrap();
    }
    fs::write(dir.file(), &fixture).unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert!(matches!(
        queue.submit_batch(&[("a", "x"), ("b", "x")]),
        Err(QueueError::Full)
    ));
    assert_eq!(fs::read(dir.file()).unwrap(), fixture.as_bytes());
    assert_eq!(queue.jobs().len(), MAX_JOBS - 1);
    assert_eq!(
        queue.submit_batch(&[("a", "x"), ("a", "x")]).unwrap(),
        [MAX_JOBS as u64; 2]
    );
    assert_eq!(
        queue.submit_batch(&[("a", "x")]).unwrap(),
        [MAX_JOBS as u64]
    );
    drop(queue);

    let fixture = format!("{HEADER}\n{}\ta\tx\tqueued\t0\n", MAX_JOB_ID - 1);
    fs::write(dir.file(), &fixture).unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert!(matches!(
        queue.submit_batch(&[("b", "x"), ("c", "x")]),
        Err(QueueError::Full)
    ));
    assert_eq!(fs::read(dir.file()).unwrap(), fixture.as_bytes());
    assert_eq!(queue.submit_batch(&[("b", "x")]).unwrap(), [MAX_JOB_ID]);
    assert_eq!(queue.submit_batch(&[("b", "x")]).unwrap(), [MAX_JOB_ID]);
    assert!(matches!(
        queue.submit_batch(&[("c", "x")]),
        Err(QueueError::Full)
    ));
}

#[test]
fn cancel_batch_matches_individual_cancellation_and_reopen() {
    let dir = Dir::new();
    let other = Dir::new();
    let initial = format!(
        "{HEADER}\n2\ta\tx\tinterrupted\t1\n9\tb\tx\tqueued\t0\n21\tc\tx\tqueued\t0\n22\td\tx\tqueued\t0\n"
    );
    fs::write(dir.file(), &initial).unwrap();
    fs::write(other.file(), &initial).unwrap();
    let mut batch = Queue::open(&dir.file()).unwrap();
    let mut individual = Queue::open(&other.file()).unwrap();
    for queue in [&mut batch, &mut individual] {
        assert_eq!(queue.start_next().unwrap(), Some(9));
    }
    batch.cancel_batch(&[21, 2, 9, 21]).unwrap();
    for id in [21, 2, 9] {
        individual.cancel(id).unwrap();
    }
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(
        fs::read(dir.file()).unwrap(),
        fs::read(other.file()).unwrap()
    );
    assert_eq!(batch.submit("a", "x").unwrap(), 2);
    drop(batch);
    let mut batch = Queue::open(&dir.file()).unwrap();
    assert_eq!(batch.get(2).unwrap().attempts, 1);
    assert_eq!(batch.get(9).unwrap().attempts, 1);
    assert_eq!(batch.start_next().unwrap(), Some(22));
    assert_eq!(batch.submit("e", "x").unwrap(), 23);
}

#[test]
fn invalid_cancel_batch_preserves_every_job() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue
        .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x")])
        .unwrap();
    queue.cancel(2).unwrap();
    let before = fs::read(dir.file()).unwrap();
    let jobs = queue.jobs().to_vec();
    assert!(matches!(
        queue.cancel_batch(&[1, 99]),
        Err(QueueError::UnknownJob)
    ));
    assert!(matches!(
        queue.cancel_batch(&[1, 2]),
        Err(QueueError::InvalidTransition {
            from: State::Cancelled,
            to: State::Cancelled
        })
    ));
    let oversized = vec![1; biolab_core::queue::MAX_JOBS + 1];
    assert!(matches!(
        queue.cancel_batch(&oversized),
        Err(QueueError::Full)
    ));
    queue.cancel_batch(&[]).unwrap();
    assert_eq!(queue.jobs(), jobs);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    assert_eq!(queue.start_next().unwrap(), Some(1));
}

#[test]
fn abrupt_owner_exit_recovers_without_removing_sidecar() {
    check_quota_after_exit();
    let dir = Dir::new();
    // O filho termina sem Drop; a sua saída não pertence ao relatório exterior.
    let output = std::process::Command::new(std::env::current_exe().unwrap())
        .current_dir(&dir.0)
        .env("BIOLAB_QUEUE_ABRUPT_TEST_CHILD", "1")
        .args(["--ignored", "--exact", "abrupt_queue_child"])
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(37));

    let before = fs::read(dir.file()).unwrap();
    let lock = lock_path(&dir);
    assert_eq!(fs::read(&lock).unwrap(), LOCK_MARKER);
    let jobs = biolab_core::queue::parse_document(&before).unwrap();
    assert_eq!(jobs[0].state, State::Running);
    assert_eq!(jobs[1].state, State::Queued);

    // O SO libertou o handle, não o nome. Nenhuma remoção manual.
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    assert_eq!(queue.get(1).unwrap().attempts, 1);
    let summary = reopening_projection(&before, &dir).unwrap();
    assert_eq!(summary.running_to_interrupted, 1);
    assert_eq!(summary.job_count, 2);
    assert_eq!(queue.start_next().unwrap(), Some(2));
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    // Já houve uma intervenção após a reabertura.
    assert!(reopening_projection(&before, &dir).is_none());
    drop(queue);
    assert_eq!(fs::read(&lock).unwrap(), LOCK_MARKER);
    let reopened = Queue::open(&dir.file()).unwrap();
    assert_eq!(reopened.get(2).unwrap().state, State::Interrupted);
}

fn check_quota_after_exit() {
    let dir = Dir::new();
    let ledger = dir.0.join("biolab-quota-v1.blq");
    let cli = env!("CARGO_BIN_EXE_biolab-core");
    let init = || {
        std::process::Command::new(cli)
            .arg("init-quota-ledger")
            .arg(&ledger)
            .output()
            .unwrap()
    };
    assert!(init().status.success());
    assert!(!init().status.success());
    let original = fs::read(&ledger).unwrap();
    let mut expected = original.clone();
    let offset = expected.len() - 640;
    for (mode, count) in [
        ("partial", 5),
        ("restart", 7),
        ("growth", 10),
        ("scratch-debit", 13),
    ] {
        expected[offset..offset + count].fill(0xa5);
        let folder = dir.0.join(mode);
        fs::create_dir(&folder).unwrap();
        let result = std::process::Command::new(std::env::current_exe().unwrap())
            .current_dir(folder)
            .env("BIOLAB_QUEUE_ABRUPT_TEST_CHILD", mode)
            .args(["--ignored", "--exact", "abrupt_queue_child"])
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(37), "{result:?}");
        assert_eq!(fs::read(&ledger).unwrap(), expected);
    }
}

fn quota_child(partial: bool) -> ! {
    let folder = std::env::current_dir().unwrap();
    let ledger = folder.parent().unwrap().join("biolab-quota-v1.blq");
    biolab_core::queue::use_quota_ledger(&ledger).unwrap();
    let mut queue = Queue::open(&folder.join("queue.tsv")).unwrap();
    queue.submit("probe", "worker").unwrap();
    if partial {
        let root = folder.join("areas");
        fs::create_dir(&root).unwrap();
        let plan = OutputPlan::new(
            &["data"],
            Quota {
                max_files: 1,
                max_total_bytes: 65537,
                max_entries: 4,
            },
        )
        .unwrap();
        let job = queue.get(1).unwrap().clone();
        let mut owner = queue.start_custodied(&job, &root, plan).unwrap();
        let mut write = owner.begin_output(&queue, "data", 65537).unwrap();
        write.append(&queue, b"x").unwrap();
        std::process::exit(37);
    }
    std::process::exit(37);
}

#[test]
#[ignore = "executado em subprocesso pelo teste de saída abrupta"]
fn abrupt_queue_child() {
    match std::env::var("BIOLAB_QUEUE_ABRUPT_TEST_CHILD").as_deref() {
        Ok("archive" | "archive-full") if !cfg!(debug_assertions) => {
            use biolab_core::queue::history::{
                save_capture, save_report, HistoryError, RecoveryHistory,
            };
            let root = std::env::current_dir().unwrap();
            let platform = if cfg!(windows) { "windows" } else { "unix" };
            let text = format!("biolab-recovery-history\t1\t0\nstorage\t8\t1\t8\t2\t8\t10\nbiolab-tracked-queue\t1\t{platform}\t7\t8\t0\nbiolab-queue\t1\n---\n");
            let history = RecoveryHistory::parse(text.as_bytes()).unwrap();
            let archive = root.join("capture.tsv");
            let report = root.join("report.json");
            if std::env::var("BIOLAB_QUEUE_ABRUPT_TEST_CHILD").unwrap() == "archive-full" {
                assert!(matches!(
                    save_capture(&archive, text.as_bytes()),
                    Err(HistoryError::PublicationCapacity)
                ));
                assert!(matches!(
                    save_report(&history, &report, "{}"),
                    Err(HistoryError::PublicationCapacity)
                ));
                assert!(fs::read_dir(root).unwrap().next().is_none());
            } else {
                save_capture(&archive, text.as_bytes()).unwrap();
                let body = format!("{{\"value\":\"{}\"}}", "x".repeat(65536));
                save_report(&history, &report, &body).unwrap();
                assert_eq!(fs::read_to_string(archive).unwrap(), text);
                assert_eq!(fs::read_to_string(report).unwrap(), body);
                assert_eq!(fs::read_dir(root).unwrap().count(), 2);
            }
            std::process::exit(37);
        }
        Ok("outside-work") if !cfg!(debug_assertions) => {
            use biolab_core::queue::scratch::{ScratchError, ScratchQueue};
            use biolab_core::workspace::{TaskWorkspace, WorkspaceError};
            let root = std::env::current_dir().unwrap();
            assert!(matches!(
                TaskWorkspace::create(&root, "outside"),
                Err(WorkspaceError::InvalidRoot)
            ));
            assert!(matches!(
                ScratchQueue::create(&root.join("queue.tsv"), &root),
                Err(ScratchError::Storage(WorkspaceError::InvalidRoot))
            ));
            assert!(fs::read_dir(root).unwrap().next().is_none());
            std::process::exit(37);
        }
        Ok("strict-last") if !cfg!(debug_assertions) => {
            assert!(matches!(
                Queue::create_simple(std::path::Path::new("queue.tsv")),
                Err(QueueError::PublicationCapacity)
            ));
            assert!(!std::path::Path::new("queue.tsv").try_exists().unwrap());
            assert_eq!(
                fs::read("queue.tsv.lock").unwrap(),
                b"biolab-queue-lock\t?\n"
            );
            std::process::exit(37);
        }
        Ok("strict-denied") if !cfg!(debug_assertions) => {
            assert!(matches!(
                Queue::create_simple(std::path::Path::new("queue.tsv")),
                Err(QueueError::PublicationCapacity)
            ));
            assert!(fs::read_dir(".").unwrap().next().is_none());
            std::process::exit(37);
        }
        Ok("protected") if !cfg!(debug_assertions) => {
            use biolab_core::workspace::{TaskWorkspace, WorkspaceError};
            let root = std::env::current_dir().unwrap();
            let area = TaskWorkspace::create(&root, "protected").unwrap();
            assert!(matches!(
                area.output_path("d/out"),
                Err(WorkspaceError::ForbiddenEntry)
            ));
            assert!(!area.path().join("d").exists());
            area.finish().unwrap();
            let mut queue = Queue::open(&root.join("queue.tsv")).unwrap();
            queue.submit("probe", "worker").unwrap();
            let job = queue.get(1).unwrap().clone();
            let plan = OutputPlan::new(
                &["data"],
                Quota {
                    max_files: 1,
                    max_total_bytes: 64,
                    max_entries: 4,
                },
            )
            .unwrap();
            assert!(matches!(
                queue.start_guarded(&job, &root, plan),
                Err(biolab_core::recovery::ReleaseError::Queue(
                    QueueError::CustodyRequired
                ))
            ));
            assert_eq!(queue.get(1).unwrap(), &job);
            drop(queue);
            let reopened = Queue::open(&root.join("queue.tsv")).unwrap();
            assert_eq!(reopened.get(1).unwrap(), &job);
            std::process::exit(37);
        }
        Ok("moved") => {
            let root = std::env::current_dir().unwrap();
            let area = biolab_core::workspace::TaskWorkspace::create(&root, "original").unwrap();
            std::fs::rename(area.path(), root.join("moved")).unwrap();
            area.finish().unwrap();
            std::process::exit(37);
        }
        Ok("scratch-debit") => {
            use biolab_core::queue::scratch::ScratchQueue;
            let folder = std::env::current_dir().unwrap();
            let ledger = folder.parent().unwrap().join("biolab-quota-v1.blq");
            biolab_core::queue::use_quota_ledger(&ledger).unwrap();
            let path = folder.join("queue.tsv");
            let root = folder.join("slots");
            fs::create_dir(&root).unwrap();
            drop(ScratchQueue::create(&path, &root).unwrap());
            drop(ScratchQueue::open(&path, &root).unwrap());
            std::process::exit(37);
        }
        Ok("growth" | "growth-denied") => {
            let folder = std::env::current_dir().unwrap();
            let ledger = folder.parent().unwrap().join("biolab-quota-v1.blq");
            let denied =
                std::env::var("BIOLAB_QUEUE_ABRUPT_TEST_CHILD").as_deref() == Ok("growth-denied");
            if !denied {
                biolab_core::queue::use_quota_ledger(&ledger).unwrap();
            }
            let path = folder.join("queue.tsv");
            let mut queue = Queue::create_simple(&path).unwrap();
            let keys: Vec<_> = (0..3000).map(|i| format!("request-{i}")).collect();
            let batch: Vec<_> = keys.iter().map(|k| (k.as_str(), "worker")).collect();
            if denied {
                let before = fs::read(&path).unwrap();
                assert!(matches!(
                    queue.submit_batch(&batch),
                    Err(QueueError::PublicationCapacity)
                ));
                assert_eq!(fs::read(&path).unwrap(), before);
                assert!(queue.jobs().is_empty());
                assert_eq!(fs::read_dir(&folder).unwrap().count(), 2);
                std::process::exit(37);
            }
            queue.submit_batch(&batch).unwrap();
            drop(queue);
            let mut reopened = Queue::open(&path).unwrap();
            reopened.cancel(1).unwrap();
            assert!((65537..=131072).contains(&fs::metadata(path).unwrap().len()));
            std::process::exit(37);
        }
        Ok("partial") => quota_child(true),
        Ok("restart") => quota_child(false),
        Ok("1") => (),
        _ => return,
    }
    let mut queue = Queue::open(std::path::Path::new("queue.tsv")).unwrap();
    queue
        .submit_batch(&[("running", "x"), ("waiting", "x")])
        .unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(1));
    // Não executar Drop: reproduzir uma sessão que termina sem libertar o lock.
    std::process::exit(37);
}

#[test]
fn sparse_ids_preserve_exact_bytes_and_lookup_after_mutations() {
    let dir = Dir::new();
    let path = dir.file();
    fs::write(
        &path,
        format!("{HEADER}\n2\ta\tx\tqueued\t0\n9\tb\tx\tqueued\t0\n21\tc\tx\tqueued\t0\n"),
    )
    .unwrap();
    let mut queue = Queue::open(&path).unwrap();
    for missing in [0, 1, 3, 8, 10, 20, 22, u64::MAX] {
        assert!(queue.get(missing).is_none());
        assert!(matches!(queue.cancel(missing), Err(QueueError::UnknownJob)));
    }
    assert_eq!(queue.get(2).unwrap().key, "a");
    assert_eq!(queue.get(21).unwrap().key, "c");
    queue.cancel(9).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(2));
    assert_eq!(queue.submit("d", "x").unwrap(), 22);
    assert_eq!(queue.submit("b", "x").unwrap(), 9);
    assert_eq!(
        fs::read_to_string(&path).unwrap(),
        format!(
            "{HEADER}\n2\ta\tx\trunning\t1\n9\tb\tx\tcancelled\t0\n21\tc\tx\tqueued\t0\n22\td\tx\tqueued\t0\n"
        )
    );
    drop(queue);
    let queue = Queue::open(&path).unwrap();
    assert_eq!(queue.get(2).unwrap().state, State::Interrupted);
    assert_eq!(queue.get(9).unwrap().state, State::Cancelled);
    assert_eq!(queue.get(22).unwrap().key, "d");
}

#[test]
fn lifecycle_follows_the_closed_transition_table() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    let a = queue.submit("a", "x").unwrap();
    let b = queue.submit("b", "x").unwrap();
    let c = queue.submit("c", "x").unwrap();
    assert!(matches!(
        queue.succeed(a),
        Err(QueueError::InvalidTransition {
            from: State::Queued,
            to: State::Succeeded
        })
    ));
    assert_eq!(queue.start_next().unwrap(), Some(a));
    assert_eq!(queue.get(a).unwrap().attempts, 1);
    queue.succeed(a).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(b));
    queue.fail(b).unwrap();
    queue.cancel(c).unwrap();
    assert_eq!(queue.start_next().unwrap(), None);
    // Estados terminais não mudam.
    for id in [a, b, c] {
        assert!(queue.get(id).unwrap().state.is_terminal());
        for attempt in [
            queue.cancel(id),
            queue.requeue(id),
            queue.succeed(id),
            queue.fail(id),
            queue.interrupt(id),
        ] {
            assert!(matches!(attempt, Err(QueueError::InvalidTransition { .. })));
        }
    }
    assert!(matches!(queue.cancel(99), Err(QueueError::UnknownJob)));
}

#[test]
fn start_batch_matches_individual_starts_and_preserves_attempt_numbers() {
    let dir = Dir::new();
    let other = Dir::new();
    let initial = format!(
        "{HEADER}\n2\ta\tx\tinterrupted\t3\n9\tb\tx\tqueued\t0\n21\tc\tx\tsucceeded\t1\n30\td\tx\tqueued\t999\n40\te\tx\tqueued\t0\n"
    );
    fs::write(dir.file(), &initial).unwrap();
    fs::write(other.file(), &initial).unwrap();
    let mut batch = Queue::open(&dir.file()).unwrap();
    let mut individual = Queue::open(&other.file()).unwrap();
    for queue in [&mut batch, &mut individual] {
        queue.requeue(2).unwrap();
    }
    let before = fs::read(dir.file()).unwrap();
    assert!(batch.start_batch(0).unwrap().is_empty());
    assert!(matches!(
        batch.start_batch(biolab_core::queue::MAX_JOBS + 1),
        Err(QueueError::Full)
    ));
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    let started = batch.start_batch(3).unwrap();
    assert_eq!(started, vec![(2, 4), (9, 1), (30, 1000)]);
    for &(id, attempt) in &started {
        assert_eq!(individual.start_next().unwrap(), Some(id));
        assert_eq!(individual.get(id).unwrap().attempts, attempt);
    }
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(
        fs::read(dir.file()).unwrap(),
        fs::read(other.file()).unwrap()
    );
    assert!(matches!(
        batch.record_attempt_outcome(2, 3, AttemptOutcome::Succeeded),
        Err(QueueError::StaleAttempt { .. })
    ));
    for (id, attempt) in started {
        batch
            .record_attempt_outcome(id, attempt, AttemptOutcome::Succeeded)
            .unwrap();
    }
    assert_eq!(batch.start_batch(10).unwrap(), vec![(40, 1)]);
    let before = fs::read(dir.file()).unwrap();
    assert!(batch.start_batch(1).unwrap().is_empty());
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    drop(batch);
    let batch = Queue::open(&dir.file()).unwrap();
    assert_eq!(batch.get(40).unwrap().state, State::Interrupted);
    assert_eq!(batch.get(40).unwrap().attempts, 1);
    assert_eq!(batch.get(30).unwrap().state, State::Succeeded);
}

#[test]
fn start_batch_refuses_entire_prefix_if_a_selected_job_is_exhausted() {
    let dir = Dir::new();
    let initial =
        format!("{HEADER}\n2\ta\tx\tqueued\t0\n9\tb\tx\tqueued\t1000\n21\tc\tx\tqueued\t0\n");
    fs::write(dir.file(), &initial).unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    let before = queue.jobs().to_vec();
    assert!(matches!(
        queue.start_batch(3),
        Err(QueueError::TooManyAttempts)
    ));
    assert_eq!(queue.jobs(), before);
    assert_eq!(fs::read(dir.file()).unwrap(), initial.as_bytes());
    assert_eq!(queue.start_batch(1).unwrap(), vec![(2, 1)]);
    let before = fs::read(dir.file()).unwrap();
    assert!(matches!(
        queue.start_batch(1),
        Err(QueueError::TooManyAttempts)
    ));
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    queue.cancel(9).unwrap();
    assert_eq!(queue.start_batch(10).unwrap(), vec![(21, 1)]);
}

#[test]
fn attempt_outcomes_reject_delayed_and_future_results_after_restart() {
    for (outcome, expected_state) in [
        (AttemptOutcome::Succeeded, State::Succeeded),
        (AttemptOutcome::Failed, State::Failed),
        (AttemptOutcome::Interrupted, State::Interrupted),
    ] {
        let dir = Dir::new();
        let mut queue = Queue::open(&dir.file()).unwrap();
        let id = queue.submit("a", "x").unwrap();
        assert!(matches!(
            queue.record_attempt_outcome(id, 0, outcome),
            Err(QueueError::InvalidTransition {
                from: State::Queued,
                ..
            })
        ));
        assert_eq!(queue.start_next().unwrap(), Some(id));
        queue
            .record_attempt_outcome(id, 1, AttemptOutcome::Interrupted)
            .unwrap();
        assert!(matches!(
            queue.record_attempt_outcome(id, 1, outcome),
            Err(QueueError::InvalidTransition {
                from: State::Interrupted,
                ..
            })
        ));
        drop(queue);
        let mut queue = Queue::open(&dir.file()).unwrap();
        queue.requeue(id).unwrap();
        assert_eq!(queue.start_next().unwrap(), Some(id));
        let before = fs::read(dir.file()).unwrap();
        let jobs = queue.jobs().to_vec();
        for reported in [0, 1, 3, u32::MAX] {
            assert!(matches!(
                queue.record_attempt_outcome(id, reported, outcome),
                Err(QueueError::StaleAttempt { reported: value, current: 2 })
                    if value == reported
            ));
            assert_eq!(queue.jobs(), jobs);
            assert_eq!(fs::read(dir.file()).unwrap(), before);
        }
        assert!(matches!(
            queue.record_attempt_outcome(99, 2, outcome),
            Err(QueueError::UnknownJob)
        ));
        queue.record_attempt_outcome(id, 2, outcome).unwrap();
        assert_eq!(queue.get(id).unwrap().state, expected_state);
        assert_eq!(queue.get(id).unwrap().attempts, 2);
        let after = fs::read(dir.file()).unwrap();
        assert!(matches!(
            queue.record_attempt_outcome(id, 2, outcome),
            Err(QueueError::InvalidTransition { .. })
        ));
        assert_eq!(fs::read(dir.file()).unwrap(), after);
        drop(queue);
        let queue = Queue::open(&dir.file()).unwrap();
        assert_eq!(queue.get(id).unwrap().state, expected_state);
        assert_eq!(queue.get(id).unwrap().attempts, 2);
    }
}

#[test]
fn explicit_interruptions_are_selective_and_persist_without_reopen() {
    let dir = Dir::new();
    let other = Dir::new();
    let mut batch = Queue::open(&dir.file()).unwrap();
    let mut individual = Queue::open(&other.file()).unwrap();
    for queue in [&mut batch, &mut individual] {
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x"), ("d", "x")])
            .unwrap();
        for id in 1..=3 {
            assert_eq!(queue.start_next().unwrap(), Some(id));
        }
    }
    let before = fs::read(dir.file()).unwrap();
    let jobs = batch.jobs().to_vec();
    for ids in [&[1, 4][..], &[1, 99][..]] {
        assert!(batch.interrupt_batch(ids).is_err());
        assert_eq!(batch.jobs(), jobs);
        assert_eq!(fs::read(dir.file()).unwrap(), before);
    }
    assert!(matches!(
        batch.interrupt_batch(&[1, 4]),
        Err(QueueError::InvalidTransition {
            from: State::Queued,
            to: State::Interrupted
        })
    ));
    assert!(matches!(
        batch.interrupt_batch(&[1, 99]),
        Err(QueueError::UnknownJob)
    ));
    assert!(matches!(
        batch.interrupt_batch(&vec![1; biolab_core::queue::MAX_JOBS + 1]),
        Err(QueueError::Full)
    ));
    batch.interrupt_batch(&[]).unwrap();
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    batch.interrupt_batch(&[3, 1, 3]).unwrap();
    individual.interrupt(3).unwrap();
    individual.interrupt(1).unwrap();
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(
        fs::read(dir.file()).unwrap(),
        fs::read(other.file()).unwrap()
    );
    assert_eq!(
        fs::read_to_string(dir.file()).unwrap(),
        format!("{HEADER}\n1\ta\tx\tinterrupted\t1\n2\tb\tx\trunning\t1\n3\tc\tx\tinterrupted\t1\n4\td\tx\tqueued\t0\n")
    );
    let before = fs::read(dir.file()).unwrap();
    assert!(matches!(
        batch.interrupt_batch(&[2, 1]),
        Err(QueueError::InvalidTransition {
            from: State::Interrupted,
            to: State::Interrupted
        })
    ));
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    assert_eq!(batch.get(2).unwrap().state, State::Running);
    batch.succeed(2).unwrap();
    assert_eq!(batch.submit("a", "x").unwrap(), 1);
    drop(batch);
    let mut batch = Queue::open(&dir.file()).unwrap();
    assert_eq!(batch.get(1).unwrap().state, State::Interrupted);
    assert_eq!(batch.get(3).unwrap().state, State::Interrupted);
    assert_eq!(batch.start_next().unwrap(), Some(4));
    assert_eq!(batch.start_next().unwrap(), None);
    batch.requeue(1).unwrap();
    assert_eq!(batch.start_next().unwrap(), Some(1));
    assert_eq!(batch.get(1).unwrap().attempts, 2);
    assert_eq!(batch.get(3).unwrap().attempts, 1);
}

#[test]
fn state_survives_reopen_and_running_becomes_interrupted() {
    let dir = Dir::new();
    {
        let mut queue = Queue::open(&dir.file()).unwrap();
        queue.submit("done", "x").unwrap();
        queue.submit("crash", "x").unwrap();
        queue.submit("waiting", "x").unwrap();
        let done = queue.start_next().unwrap().unwrap();
        queue.succeed(done).unwrap();
        queue.start_next().unwrap();
        // Processo termina aqui sem registar o resultado de "crash".
    }
    let mut queue = Queue::open(&dir.file()).unwrap();
    let states: Vec<_> = queue
        .jobs()
        .iter()
        .map(|job| (job.key.as_str(), job.state, job.attempts))
        .collect();
    assert_eq!(
        states,
        vec![
            ("done", State::Succeeded, 1),
            ("crash", State::Interrupted, 1),
            ("waiting", State::Queued, 0),
        ]
    );
    // A recuperação ficou gravada; uma interrupção nunca é concluída automaticamente.
    assert!(fs::read_to_string(dir.file())
        .unwrap()
        .contains("\tinterrupted\t1\n"));
    assert!(matches!(
        queue.succeed(2),
        Err(QueueError::InvalidTransition { .. })
    ));
    queue.requeue(2).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(2));
    assert_eq!(queue.get(2).unwrap().attempts, 2);
    // Ids continuam a crescer depois de reabrir.
    assert_eq!(queue.submit("new", "x").unwrap(), 4);
    // Idempotência também após reabrir.
    assert_eq!(queue.submit("done", "x").unwrap(), 1);
}

// Estes quatro cenários exigem 128 nomes ocupados na mesma instalação.
// Manter os ficheiros reais sem somar quatro reservas de colisão independentes.
static COLLISION_BATCH: std::sync::Mutex<()> = std::sync::Mutex::new(());

fn save_candidate(dir: &Dir, attempt: u32) -> PathBuf {
    let mut path = dir.file().into_os_string();
    path.push(format!(".tmp-{}-{attempt}", std::process::id()));
    PathBuf::from(path)
}

#[test]
fn cleanup_is_bound_to_the_opening_even_when_the_files_are_identical() {
    let first = Dir::new();
    let other = Dir::new();
    let data = format!("{HEADER}\n1\ta\tx\tinterrupted\t1\n2\tb\ty\tinterrupted\t1000\n");
    fs::write(first.file(), &data).unwrap();
    fs::write(other.file(), &data).unwrap();
    let queue = Queue::open(&first.file()).unwrap();
    assert!(matches!(
        queue.interrupted_attempt(1, 1, "wrong"),
        Err(QueueError::InvalidAdapter)
    ));
    assert!(matches!(
        queue.interrupted_attempt(1, 2, "x"),
        Err(QueueError::StaleAttempt { .. })
    ));
    assert!(matches!(
        queue.interrupted_attempt(2, 1000, "y"),
        Err(QueueError::TooManyAttempts)
    ));
    let old = queue.interrupted_attempt(1, 1, "x").unwrap();
    drop(queue);
    for path in [first.file(), other.file()] {
        let mut current = Queue::open(&path).unwrap();
        assert!(matches!(
            current.requeue_observed(&[(&old, ProcessCleanup::ConfirmedEmpty)]),
            Err(RecoveryError::DifferentOpening)
        ));
        assert_eq!(current.start_next().unwrap(), None);
        assert_eq!(fs::read(path).unwrap(), data.as_bytes());
    }
}

#[test]
fn unconfirmed_or_stale_cleanup_never_requeues_a_prefix_or_a_new_attempt() {
    use ProcessCleanup::{ConfirmedEmpty, ProcessesRemaining, Unconfirmed};
    let dir = Dir::new();
    let path = dir.file();
    let mut queue = Queue::open(&path).unwrap();
    queue.submit_batch(&[("a", "x"), ("b", "y")]).unwrap();
    queue.start_batch(2).unwrap();
    assert!(matches!(
        queue.interrupted_attempt(1, 1, "x"),
        Err(QueueError::InvalidTransition { .. })
    ));
    queue.interrupt_batch(&[1, 2]).unwrap();
    let a = queue.interrupted_attempt(1, 1, "x").unwrap();
    let b = queue.interrupted_attempt(2, 1, "y").unwrap();
    let before = fs::read(&path).unwrap();
    let jobs = queue.jobs().to_vec();
    let first = (&a, ConfirmedEmpty);
    assert!(matches!(
        queue.requeue_observed(&[first, (&b, Unconfirmed)]),
        Err(RecoveryError::CleanupUnconfirmed)
    ));
    assert!(matches!(
        queue.requeue_observed(&[first, (&b, ProcessesRemaining)]),
        Err(RecoveryError::ProcessesRemaining)
    ));
    assert!(matches!(
        queue.requeue_observed(&[first, first]),
        Err(RecoveryError::Queue(QueueError::DuplicateOutcome))
    ));
    assert!(matches!(
        queue.requeue_observed(&vec![first; biolab_core::queue::MAX_JOBS + 1]),
        Err(RecoveryError::Queue(QueueError::Full))
    ));
    let _batch = COLLISION_BATCH.lock().unwrap();
    for candidate in 0..128 {
        fs::write(save_candidate(&dir, candidate), b"occupied").unwrap();
    }
    queue.requeue_observed(&[]).unwrap();
    assert!(matches!(
        queue.requeue_observed(&[(&b, ConfirmedEmpty), first]),
        Err(RecoveryError::Queue(QueueError::Io(_)))
    ));
    assert_eq!(queue.jobs(), jobs);
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(&path).unwrap(), before);
    fs::remove_file(save_candidate(&dir, 127)).unwrap();
    queue
        .requeue_observed(&[(&b, ConfirmedEmpty), first])
        .unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
    queue.interrupt_batch(&[1, 2]).unwrap();
    let current = queue.interrupted_attempt(2, 2, "y").unwrap();
    let before = fs::read(&path).unwrap();
    assert!(matches!(
        queue.requeue_observed(&[(&current, ConfirmedEmpty), first]),
        Err(RecoveryError::Queue(QueueError::StaleAttempt {
            reported: 1,
            current: 2,
        }))
    ));
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(&path).unwrap(), before);
}

#[test]
fn concurrent_cancellation_cannot_be_undone_by_an_in_flight_cleanup() {
    use std::sync::{Barrier, Mutex};
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    queue.start_next().unwrap();
    queue.interrupt(1).unwrap();
    let observation = queue.interrupted_attempt(1, 1, "x").unwrap();
    let queue = Mutex::new(queue);
    let ready = Barrier::new(2);
    std::thread::scope(|scope| {
        let cancellation = scope.spawn(|| {
            ready.wait();
            queue.lock().unwrap().cancel(1).unwrap();
        });
        ready.wait();
        let result = queue
            .lock()
            .unwrap()
            .requeue_observed(&[(&observation, ProcessCleanup::ConfirmedEmpty)]);
        cancellation.join().unwrap();
        assert!(matches!(
            result,
            Ok(())
                | Err(RecoveryError::Queue(QueueError::InvalidTransition {
                    from: State::Cancelled,
                    to: State::Queued
                }))
        ));
    });
    drop(queue);
    let mut reopened = Queue::open(&dir.file()).unwrap();
    assert_eq!(reopened.get(1).unwrap().state, State::Cancelled);
    assert_eq!(reopened.get(1).unwrap().attempts, 1);
    assert_eq!(reopened.start_next().unwrap(), None);
}

#[test]
fn requeue_batch_restores_fifo_after_recovery_and_rejects_stale_results() {
    let dir = Dir::new();
    let path = dir.file();
    fs::write(
        &path,
        format!("{HEADER}\n2\ta\tx\trunning\t1\n5\tb\tx\tqueued\t0\n9\tc\tx\trunning\t999\n"),
    )
    .unwrap();
    let mut queue = Queue::open(&path).unwrap();
    queue.requeue_batch(&[9, 2, 9]).unwrap();
    let expected =
        format!("{HEADER}\n2\ta\tx\tqueued\t1\n5\tb\tx\tqueued\t0\n9\tc\tx\tqueued\t999\n");
    assert_eq!(fs::read(&path).unwrap(), expected.as_bytes());
    assert_eq!(queue.start_batch(3).unwrap(), [(2, 2), (5, 1), (9, 1000)]);
    assert!(matches!(
        queue.record_attempt_outcome(2, 1, AttemptOutcome::Succeeded),
        Err(QueueError::StaleAttempt { .. })
    ));
    drop(queue);
    let mut reopened = Queue::open(&path).unwrap();
    assert!(matches!(
        reopened.requeue_batch(&[2, 9]),
        Err(QueueError::TooManyAttempts)
    ));
    assert_eq!(reopened.start_next().unwrap(), None);
    reopened.requeue_batch(&[5, 2]).unwrap();
    drop(reopened);
    let mut again = Queue::open(&path).unwrap();
    assert_eq!(again.start_batch(3).unwrap(), [(2, 3), (5, 2)]);
}

#[test]
fn requeue_batch_never_commits_a_prefix_on_error() {
    let dir = Dir::new();
    let path = dir.file();
    let before = format!(
        "{HEADER}\n1\ta\tx\tinterrupted\t1\n2\tb\tx\tinterrupted\t2\n3\tc\tx\tcancelled\t0\n"
    );
    fs::write(&path, &before).unwrap();
    let mut queue = Queue::open(&path).unwrap();
    let jobs = queue.jobs().to_vec();
    assert!(matches!(
        queue.requeue_batch(&[1, 2, 4]),
        Err(QueueError::UnknownJob)
    ));
    assert!(matches!(
        queue.requeue_batch(&[1, 2, 3]),
        Err(QueueError::InvalidTransition { .. })
    ));
    assert!(matches!(
        queue.requeue_batch(&vec![1; biolab_core::queue::MAX_JOBS + 1]),
        Err(QueueError::Full)
    ));
    let _batch = COLLISION_BATCH.lock().unwrap();
    for attempt in 0..128 {
        fs::write(save_candidate(&dir, attempt), b"occupied").unwrap();
    }
    queue.requeue_batch(&[]).unwrap();
    assert!(matches!(
        queue.requeue_batch(&[2, 1]),
        Err(QueueError::Io(_))
    ));
    assert_eq!(queue.jobs(), jobs);
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(&path).unwrap(), before.as_bytes());
    fs::remove_file(save_candidate(&dir, 127)).unwrap();
    queue.requeue_batch(&[2]).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(2));
}

#[test]
fn failed_save_leaves_memory_and_disk_unchanged() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    let before = fs::read(dir.file()).unwrap();
    // Ocupar todos os candidatos do lote, incluindo um diretório com sentinela.
    let _batch = COLLISION_BATCH.lock().unwrap();
    for attempt in 0..128 {
        let candidate = save_candidate(&dir, attempt);
        if attempt == 0 {
            fs::create_dir(&candidate).unwrap();
            fs::write(candidate.join("x"), b"x").unwrap();
        } else {
            fs::write(candidate, b"alheio").unwrap();
        }
    }
    assert!(matches!(queue.submit("b", "x"), Err(QueueError::Io(_))));
    assert!(matches!(queue.start_next(), Err(QueueError::Io(_))));
    assert!(matches!(
        queue.submit_batch(&[("b", "x"), ("c", "x")]),
        Err(QueueError::Io(_))
    ));
    // Mesmo sem nomes temporários livres, lotes sem alterações não escrevem.
    assert!(queue.submit_batch(&[]).unwrap().is_empty());
    assert_eq!(
        queue.submit_batch(&[("a", "x"), ("a", "x")]).unwrap(),
        [1, 1]
    );
    assert_eq!(queue.jobs().len(), 1);
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    assert_eq!(fs::read(save_candidate(&dir, 0).join("x")).unwrap(), b"x");
    for attempt in 1..128 {
        assert_eq!(fs::read(save_candidate(&dir, attempt)).unwrap(), b"alheio");
    }
    // Libertar um único nome permite retomar sem remover os outros.
    fs::remove_file(save_candidate(&dir, 127)).unwrap();
    assert_eq!(queue.submit("b", "x").unwrap(), 2);
    assert_eq!(fs::read(save_candidate(&dir, 1)).unwrap(), b"alheio");
    assert!(!save_candidate(&dir, 127).exists());
    drop(queue);
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 2);
}

#[test]
fn preexisting_temporary_files_are_preserved() {
    let dir = Dir::new();
    let mut legacy = dir.file().into_os_string();
    legacy.push(format!(".tmp-{}", std::process::id()));
    let legacy = PathBuf::from(legacy);
    fs::write(&legacy, b"partial").unwrap();
    let occupied = save_candidate(&dir, 0);
    fs::write(&occupied, b"alheio").unwrap();
    let occupied_dir = save_candidate(&dir, 1);
    fs::create_dir(&occupied_dir).unwrap();
    let sentinel = occupied_dir.join("x");
    fs::write(&sentinel, b"x").unwrap();

    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    assert_eq!(fs::read(&legacy).unwrap(), b"partial");
    assert_eq!(fs::read(&occupied).unwrap(), b"alheio");
    assert_eq!(fs::read(&sentinel).unwrap(), b"x");
    assert!(!save_candidate(&dir, 2).exists());
    drop(queue);
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 1);
}

#[test]
fn corrupt_files_are_rejected_fail_closed() {
    let cases: Vec<(&str, String)> = vec![
        ("header", "biolab-queue\t2\n".into()),
        ("empty", String::new()),
        ("fields", format!("{HEADER}\n1\ta\tx\tqueued\n")),
        ("state", format!("{HEADER}\n1\ta\tx\tpaused\t0\n")),
        ("id zero", format!("{HEADER}\n0\ta\tx\tqueued\t0\n")),
        (
            "id order",
            format!("{HEADER}\n2\ta\tx\tqueued\t0\n1\tb\tx\tqueued\t0\n"),
        ),
        (
            "dup key",
            format!("{HEADER}\n1\ta\tx\tqueued\t0\n2\ta\tx\tqueued\t0\n"),
        ),
        ("bad key", format!("{HEADER}\n1\tA\tx\tqueued\t0\n")),
        ("attempts", format!("{HEADER}\n1\ta\tx\tsucceeded\t0\n")),
        ("leading zero", format!("{HEADER}\n01\ta\tx\tqueued\t0\n")),
        ("crlf", format!("{HEADER}\r\n1\ta\tx\tqueued\t0\r\n")),
        ("utf8", "\u{ff}".into()),
        // Sem `\n` final a última linha pode estar truncada: `12` tentativas lidas como `1`.
        ("truncated header", HEADER.into()),
        ("truncated row", format!("{HEADER}\n1\ta\tx\tfailed\t1")),
    ];
    for (name, content) in cases {
        let dir = Dir::new();
        fs::write(dir.file(), content.as_bytes()).unwrap();
        let result = Queue::open(&dir.file());
        assert!(matches!(result, Err(QueueError::Corrupt { .. })), "{name}");
        // O ficheiro inválido nunca é reescrito.
        assert_eq!(fs::read(dir.file()).unwrap(), content.as_bytes(), "{name}");
    }
    let dir = Dir::new();
    fs::create_dir(dir.file()).unwrap();
    assert!(matches!(
        Queue::open(&dir.file()),
        Err(QueueError::Corrupt { .. })
    ));
    assert!(!lock_path(&dir).exists());
}

#[test]
fn queued_after_requeue_and_cancelled_records_are_valid() {
    let dir = Dir::new();
    fs::write(
        dir.file(),
        format!("{HEADER}\n1\ta\tx\tqueued\t2\n3\tb\tx\tcancelled\t0\n"),
    )
    .unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.submit("c", "x").unwrap(), 4);
}

#[test]
fn retry_limit_preserves_interrupted_state_and_allows_later_jobs() {
    let dir = Dir::new();
    fs::write(
        dir.file(),
        format!("{HEADER}\n1\ta\tx\tinterrupted\t999\n2\tb\tx\tqueued\t0\n"),
    )
    .unwrap();
    {
        let mut queue = Queue::open(&dir.file()).unwrap();
        queue.requeue(1).unwrap();
        assert_eq!(queue.start_next().unwrap(), Some(1));
        assert_eq!(queue.get(1).unwrap().attempts, 1_000);
        // Simular interrupção na última tentativa, sem executar tarefas.
    }
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    let before = fs::read(dir.file()).unwrap();
    let jobs = queue.jobs().to_vec();
    assert!(matches!(queue.requeue(1), Err(QueueError::TooManyAttempts)));
    assert_eq!(queue.jobs(), jobs);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    // A tarefa esgotada fica interrompida, não bloqueia a tarefa seguinte.
    assert_eq!(queue.submit("a", "x").unwrap(), 1);
    assert_eq!(queue.start_next().unwrap(), Some(2));
    queue.cancel(1).unwrap();
    queue.succeed(2).unwrap();
    drop(queue);
    let queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Cancelled);
    assert_eq!(queue.get(1).unwrap().attempts, 1_000);
    assert_eq!(queue.get(2).unwrap().state, State::Succeeded);
}

#[test]
fn legacy_exhausted_queued_job_remains_readable_and_explicitly_cancellable() {
    let dir = Dir::new();
    let content = format!("{HEADER}\n1\ta\tx\tqueued\t1000\n2\tb\tx\tqueued\t0\n");
    fs::write(dir.file(), &content).unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    let jobs = queue.jobs().to_vec();
    // Não saltar a primeira tarefa nem alterar o seu estado implicitamente.
    assert!(matches!(
        queue.start_next(),
        Err(QueueError::TooManyAttempts)
    ));
    assert_eq!(queue.jobs(), jobs);
    assert_eq!(fs::read(dir.file()).unwrap(), content.as_bytes());
    queue.cancel(1).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(2));
    assert_eq!(queue.get(1).unwrap().attempts, 1_000);
}

fn lock_path(dir: &Dir) -> PathBuf {
    dir.0.join("queue.tsv.lock")
}

#[test]
fn second_open_is_refused_while_the_queue_is_held() {
    let dir = Dir::new();
    let mut first = Queue::open(&dir.file()).unwrap();
    first.submit("a", "x").unwrap();
    assert!(lock_path(&dir).exists());
    assert!(matches!(Queue::open(&dir.file()), Err(QueueError::Locked)));
    // A recusa não altera o ficheiro nem o bloqueio do dono.
    first.submit("b", "x").unwrap();
    drop(first);
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 2);
}

#[test]
fn stale_lock_fails_closed_until_removed_manually() {
    let dir = Dir::new();
    {
        let mut queue = Queue::open(&dir.file()).unwrap();
        queue.submit("a", "x").unwrap();
    }
    // Simula uma sessão que terminou sem libertar o bloqueio.
    fs::write(lock_path(&dir), b"12345\n").unwrap();
    let error = Queue::open(&dir.file()).unwrap_err();
    assert!(matches!(error, QueueError::LockNeedsReview));
    assert!(error.to_string().contains(".lock"));
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), b"12345\n");
    // Apenas a fixture controlada, sem escritores, pode simular migração manual.
    fs::remove_file(lock_path(&dir)).unwrap();
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 1);
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
}

#[test]
fn lock_is_released_when_open_fails() {
    let dir = Dir::new();
    fs::write(dir.file(), b"invalid").unwrap();
    assert!(matches!(
        Queue::open(&dir.file()),
        Err(QueueError::Corrupt { .. })
    ));
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    fs::write(dir.file(), format!("{HEADER}\n")).unwrap();
    assert!(Queue::open(&dir.file()).unwrap().jobs().is_empty());
}

#[test]
fn concurrent_opens_admit_exactly_one_owner() {
    let dir = Dir::new();
    let path = dir.file();
    let barrier = std::sync::Barrier::new(8);
    let owners = std::thread::scope(|scope| {
        let handles: Vec<_> = (0..8)
            .map(|_| {
                scope.spawn(|| {
                    barrier.wait();
                    let result = Queue::open(&path);
                    let owned = result.is_ok();
                    // Manter o bloqueio até todos terem tentado.
                    barrier.wait();
                    owned
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|handle| handle.join().unwrap())
            .filter(|owned| *owned)
            .count()
    });
    assert_eq!(owners, 1);
}

#[test]
fn legacy_protocol_cannot_acquire_a_v2_sidecar_even_between_sessions() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    let old_writer = || {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(lock_path(&dir))
    };
    assert_eq!(
        old_writer().unwrap_err().kind(),
        std::io::ErrorKind::AlreadyExists
    );
    drop(queue);
    assert_eq!(
        old_writer().unwrap_err().kind(),
        std::io::ErrorKind::AlreadyExists
    );
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 1);
}

#[test]
fn unrecognized_sidecars_are_preserved_without_recovery() {
    let contents = format!("{HEADER}\n1\ta\tx\trunning\t1\n");
    let invalid = [
        Vec::new(),
        b"12345\n".to_vec(),
        LOCK_MARKER[..LOCK_MARKER.len() - 1].to_vec(),
        vec![b'x'; LOCK_MARKER.len()],
        [LOCK_MARKER, b"x"].concat(),
    ];
    for marker in invalid {
        let dir = Dir::new();
        fs::write(dir.file(), &contents).unwrap();
        fs::write(lock_path(&dir), &marker).unwrap();
        assert!(matches!(
            Queue::open(&dir.file()),
            Err(QueueError::LockNeedsReview)
        ));
        assert_eq!(fs::read(lock_path(&dir)).unwrap(), marker);
        assert_eq!(fs::read(dir.file()).unwrap(), contents.as_bytes());
    }
}

#[test]
fn sidecar_names_are_reserved_as_queue_destinations() {
    let dir = Dir::new();
    let queue = Queue::open(&dir.file()).unwrap();
    for name in ["queue.tsv.lock", "other.LOCK", "third.lock."] {
        assert!(matches!(
            Queue::open(&dir.0.join(name)),
            Err(QueueError::Io(error)) if error.kind() == std::io::ErrorKind::InvalidInput
        ));
    }
    drop(queue);
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    assert!(Queue::open(&dir.file()).unwrap().jobs().is_empty());
}

#[test]
fn directory_alias_cannot_acquire_another_handle() {
    let dir = Dir::new();
    let owner = Queue::open(&dir.file()).unwrap();
    let alias = dir.0.join(".").join("queue.tsv");
    assert!(matches!(Queue::open(&alias), Err(QueueError::Locked)));
    #[cfg(unix)]
    {
        let link = dir.0.join("alias");
        std::os::unix::fs::symlink(&dir.0, &link).unwrap();
        assert!(matches!(
            Queue::open(&link.join("queue.tsv")),
            Err(QueueError::Locked)
        ));
        fs::remove_file(link).unwrap();
    }
    drop(owner);
    assert!(Queue::open(&alias).is_ok());
}

#[cfg(unix)]
#[test]
fn preexisting_sidecar_link_is_not_followed_or_modified() {
    let dir = Dir::new();
    let alias = dir.0.join("alias");
    std::os::unix::fs::symlink(&dir.0, &alias).unwrap();
    let other_path = alias.join("queue.tsv");
    assert!(Queue::open(&other_path).is_err());
    assert!(Queue::create_simple(&other_path).is_err());
    assert!(!lock_path(&dir).exists());
    assert!(!dir.file().exists());
    let target = dir.0.join("external-marker");
    fs::write(&target, LOCK_MARKER).unwrap();
    std::os::unix::fs::symlink(&target, lock_path(&dir)).unwrap();
    assert!(matches!(
        Queue::open(&dir.file()),
        Err(QueueError::LockNeedsReview)
    ));
    assert_eq!(fs::read(&target).unwrap(), LOCK_MARKER);
    assert!(fs::symlink_metadata(lock_path(&dir))
        .unwrap()
        .file_type()
        .is_symlink());
    assert!(!dir.file().exists());
}

#[test]
fn forced_owner_death_releases_handle_and_recovers_running_metadata() {
    force_owner_loss(false, false);
}

#[test]
fn forced_owner_death_allows_cancellation_while_worker_is_still_alive() {
    force_owner_loss(true, true);
}

fn partial_output_plan() -> OutputPlan {
    OutputPlan::new(
        &["result.bin"],
        Quota {
            max_files: 1,
            max_total_bytes: 7,
            max_entries: 2,
        },
    )
    .unwrap()
}

#[test]
fn forced_owner_death_preserves_orphan_during_sibling_cleanup() {
    let dir = force_owner_loss(true, false);
    let areas = dir.0.join("areas");
    let mut entries = fs::read_dir(&areas).unwrap();
    let orphan = entries.next().unwrap().unwrap();
    assert!(entries.next().is_none());
    assert!(orphan.file_type().unwrap().is_dir());
    let old = orphan.path();
    drop(orphan);
    drop(entries);
    let token = fs::read(old.join(OWNER_MARKER)).unwrap();
    assert!(!token.is_empty());
    assert_eq!(fs::read(old.join("result.bin")).unwrap(), b"partial");

    let mut queue = Queue::open(&dir.file()).unwrap();
    let before = fs::read(dir.file()).unwrap();
    queue.requeue_released(&[]).unwrap();
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    queue.cancel(1).unwrap();

    // O novo supervisor não adota a pasta antiga, mesmo com o mesmo plano.
    let id = queue.submit("other", "x").unwrap();
    assert_eq!(id, 2);
    let job = queue.get(id).unwrap().clone();
    let mut next = queue
        .start_guarded(&job, &areas, partial_output_plan())
        .unwrap();
    assert_ne!(
        next.path().canonicalize().unwrap(),
        old.canonicalize().unwrap()
    );
    fs::write(next.output_path("result.bin").unwrap(), b"new").unwrap();
    queue.cancel(id).unwrap();
    // Nesta segunda tarefa de metadados não se lançou qualquer processo.
    next.finish(ProcessCleanup::ConfirmedEmpty).unwrap();
    assert!(!next.path().try_exists().unwrap());
    assert_eq!(fs::read(old.join(OWNER_MARKER)).unwrap(), token);
    assert_eq!(fs::read(old.join("result.bin")).unwrap(), b"partial");
    drop(queue);
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(queue.jobs().len(), 2);
    assert!(queue
        .jobs()
        .iter()
        .all(|job| job.attempts == 1 && job.state == State::Cancelled));
    // Só a fixture exterior limpa a área preservada, depois de ambos os waits.
    drop(queue);
    let path = dir.0.clone();
    drop(dir);
    assert!(!path.try_exists().unwrap());
}

fn cancel_before_worker_exit(dir: &Dir, before: &[u8]) {
    let mut entries = fs::read_dir(dir.0.join("areas")).unwrap();
    let area = entries.next().unwrap().unwrap().path();
    assert!(entries.next().is_none());
    let marker = fs::read(area.join(OWNER_MARKER)).unwrap();
    assert!(!marker.is_empty());
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.get(1).unwrap().state, State::Interrupted);
    assert_eq!(
        reopening_projection(before, dir)
            .unwrap()
            .running_to_interrupted,
        1
    );
    assert_eq!(queue.start_next().unwrap(), None);
    queue.cancel(1).unwrap();
    let cancelled = fs::read(dir.file()).unwrap();
    drop(queue);
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.submit("running", "x").unwrap(), 1);
    assert!(matches!(
        queue.record_attempt_outcome(1, 1, AttemptOutcome::Succeeded),
        Err(QueueError::InvalidTransition {
            from: State::Cancelled,
            to: State::Succeeded,
        })
    ));
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(dir.file()).unwrap(), cancelled);
    assert_eq!(fs::read(area.join(OWNER_MARKER)).unwrap(), marker);
    assert_eq!(fs::read(area.join("result.bin")).unwrap(), b"partial");
}

fn force_owner_loss(guarded: bool, hold_worker: bool) -> Dir {
    use std::time::{Duration, Instant};

    let dir = Dir::new();
    let mut child = std::process::Command::new(std::env::current_exe().unwrap())
        .current_dir(&dir.0)
        .env(
            "BIOLAB_QUEUE_KILL_TEST_CHILD",
            if guarded { "guarded" } else { "1" },
        )
        .args(["--ignored", "--exact", "queue_kill_child"])
        // Só o dono mantém o extremo de escrita do canal de vida.
        .stdout(std::process::Stdio::piped())
        .env("RUST_TEST_NOCAPTURE", "1")
        .stderr(std::process::Stdio::inherit())
        .spawn()
        .unwrap();
    // O teste conserva os dois handles para poder recolher ambos mesmo em falha.
    let mut worker = std::process::Command::new(std::env::current_exe().unwrap())
        .current_dir(&dir.0)
        .env(
            "BIOLAB_QUEUE_KILL_TEST_CHILD",
            if hold_worker { "hold" } else { "worker" },
        )
        .args(["--ignored", "--exact", "queue_kill_child"])
        .stdin(child.stdout.take().unwrap())
        .stdout(std::process::Stdio::null())
        .env("RUST_TEST_NOCAPTURE", "1")
        .stderr(std::process::Stdio::inherit())
        .spawn()
        .unwrap_or_else(|error| {
            let _ = child.kill();
            let _ = child.wait();
            panic!("falha ao criar trabalhador de teste: {error}");
        });
    let deadline = Instant::now() + Duration::from_secs(10);
    let ready = dir.0.join("ready");
    let listening = dir.0.join("listening");
    while !(ready.exists() && listening.exists()) && Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(10));
    }
    // Capturar observações antes de terminar o filho; as asserções são feitas
    // depois de kill/wait para não deixar processos de teste vivos em erro.
    let was_ready = ready.exists() && listening.exists() && matches!(worker.try_wait(), Ok(None));
    let denied = was_ready && matches!(Queue::open(&dir.file()), Err(QueueError::Locked));
    let before = fs::read(dir.file());
    let killed = child.kill();
    let status = child.wait();
    // Adiar qualquer pânico até recolher o trabalhador, mesmo se a fila falhar.
    let check = hold_worker.then(|| {
        let snapshot = before.as_deref().ok();
        std::panic::catch_unwind(|| {
            let deadline = Instant::now() + Duration::from_secs(10);
            while !dir.0.join("eof").exists() && Instant::now() < deadline {
                std::thread::sleep(Duration::from_millis(10));
            }
            assert!(dir.0.join("eof").exists());
            cancel_before_worker_exit(&dir, snapshot.unwrap());
        })
    });
    let alive = matches!(worker.try_wait(), Ok(None));
    let release = hold_worker.then(|| fs::write(dir.0.join("release"), b"1"));
    let deadline = Instant::now() + Duration::from_secs(10);
    while matches!(worker.try_wait(), Ok(None)) && Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(10));
    }
    if !matches!(worker.try_wait(), Ok(Some(_))) {
        let _ = worker.kill();
    }
    let worker_status = worker.wait().unwrap();
    if let Some(result) = check {
        result.unwrap_or_else(|error| std::panic::resume_unwind(error));
        assert!(alive);
        release.unwrap().unwrap();
    }
    assert!(was_ready, "processo de teste não inicializou");
    assert!(denied);
    killed.unwrap();
    assert!(!status.unwrap().success());
    assert!(worker_status.success());
    assert_eq!(fs::read(dir.0.join("eof")).unwrap(), b"1");
    let before = before.unwrap();
    let jobs = biolab_core::queue::parse_document(&before).unwrap();
    assert_eq!(jobs[0].state, State::Running);
    let reopened = Queue::open(&dir.file()).unwrap();
    let expected = if hold_worker {
        State::Cancelled
    } else {
        State::Interrupted
    };
    assert_eq!(reopened.get(1).unwrap().state, expected);
    assert_eq!(reopened.get(1).unwrap().attempts, 1);
    drop(reopened);
    if !hold_worker {
        let summary = reopening_projection(&before, &dir).unwrap();
        assert_eq!(summary.running_to_interrupted, 1);
        assert_eq!(summary.total_attempts, 1);
    }
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    dir
}

#[test]
#[ignore = "executado em subprocesso pelo teste de morte forçada"]
fn queue_kill_child() {
    let mode = std::env::var("BIOLAB_QUEUE_KILL_TEST_CHILD");
    if matches!(mode.as_deref(), Ok("worker" | "hold")) {
        use std::io::Read;
        fs::write("listening", b"1").unwrap();
        let mut bytes = Vec::new();
        std::io::stdin().take(1025).read_to_end(&mut bytes).unwrap();
        assert!(bytes.len() <= 1024);
        fs::write("eof", b"1").unwrap();
        if mode.as_deref() == Ok("hold") {
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(30);
            while !std::path::Path::new("release").exists() {
                assert!(std::time::Instant::now() < deadline);
                std::thread::sleep(std::time::Duration::from_millis(10));
            }
        }
        return;
    }
    let guarded = match mode.as_deref() {
        Ok("1") => false,
        Ok("guarded") => true,
        _ => return,
    };
    let mut queue = Queue::open(std::path::Path::new("queue.tsv")).unwrap();
    queue.submit("running", "x").unwrap();
    let _guard = if guarded {
        let areas = std::path::Path::new("areas");
        fs::create_dir(areas).unwrap();
        let job = queue.get(1).unwrap().clone();
        let area = queue
            .start_guarded(&job, areas, partial_output_plan())
            .unwrap();
        fs::write(area.output_path("result.bin").unwrap(), b"partial").unwrap();
        Some(area)
    } else {
        assert_eq!(queue.start_next().unwrap(), Some(1));
        None
    };
    fs::write("ready", b"1").unwrap();
    // Limite de segurança do teste se o pai terminar inesperadamente.
    std::thread::sleep(std::time::Duration::from_secs(30));
    std::process::exit(38);
}

#[test]
fn id_range_is_bounded_and_the_queue_stays_reopenable() {
    use biolab_core::queue::MAX_JOB_ID;
    // Regressão: com o id máximo anterior, submeter transbordava `next_id` (pânico em debug)
    // e gravava um id que a leitura rejeitava, deixando a fila impossível de reabrir.
    let dir = Dir::new();
    fs::write(
        dir.file(),
        format!("{HEADER}\n{}\ta\tx\tqueued\t0\n", MAX_JOB_ID - 1),
    )
    .unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    assert_eq!(queue.submit("b", "x").unwrap(), MAX_JOB_ID);
    assert!(matches!(queue.submit("c", "x"), Err(QueueError::Full)));
    // A idempotência continua a funcionar com o intervalo esgotado.
    assert_eq!(queue.submit("b", "x").unwrap(), MAX_JOB_ID);
    drop(queue);
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 2);

    let dir = Dir::new();
    let content = format!("{HEADER}\n{}\ta\tx\tqueued\t0\n", MAX_JOB_ID + 1);
    fs::write(dir.file(), &content).unwrap();
    assert!(matches!(
        Queue::open(&dir.file()),
        Err(QueueError::Corrupt { line: 2 })
    ));
}

#[test]
fn incomplete_final_line_is_rejected_without_recovery_or_rewrite() {
    for (content, line) in [
        (HEADER.to_owned(), 1),
        (format!("{HEADER}\n1\ta\tx\tqueued\t0"), 2),
        (
            format!("{HEADER}\n1\ta\tx\trunning\t1\n2\tb\tx\tqueued\t0"),
            3,
        ),
    ] {
        let dir = Dir::new();
        fs::write(dir.file(), &content).unwrap();
        assert!(matches!(
            biolab_core::queue::parse_document(content.as_bytes()),
            Err(QueueError::Corrupt { line: actual }) if actual == line
        ));
        assert!(matches!(
            Queue::open(&dir.file()),
            Err(QueueError::Corrupt { line: actual }) if actual == line
        ));
        assert_eq!(fs::read(dir.file()).unwrap(), content.as_bytes());
        assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
    }
}

#[test]
fn maximum_queue_and_late_duplicate_preserve_order_and_validation() {
    use biolab_core::queue::{parse_document, MAX_JOBS};
    use std::fmt::Write;
    let mut content = format!("{HEADER}\n");
    for id in 1..=MAX_JOBS {
        writeln!(content, "{id}\tjob-{id}\tx\tqueued\t0").unwrap();
    }
    let jobs = parse_document(content.as_bytes()).unwrap();
    assert_eq!(jobs.len(), MAX_JOBS);
    assert_eq!(jobs[0].id, 1);
    assert_eq!(jobs[MAX_JOBS - 1].id, MAX_JOBS as u64);
    let last = format!("{MAX_JOBS}\tjob-{MAX_JOBS}\tx\tqueued\t0\n");
    let duplicate = content.strip_suffix(&last).unwrap().to_owned()
        + &format!("{MAX_JOBS}\tjob-1\tx\tqueued\t0\n");
    assert!(matches!(
        parse_document(duplicate.as_bytes()),
        Err(QueueError::Corrupt { line }) if line == MAX_JOBS + 1
    ));
    writeln!(content, "{}\textra\tx\tqueued\t0", MAX_JOBS + 1).unwrap();
    assert!(matches!(
        parse_document(content.as_bytes()),
        Err(QueueError::Corrupt { line }) if line == MAX_JOBS + 2
    ));
}

#[test]
fn extra_fields_and_oversized_files_are_rejected() {
    use biolab_core::queue::{parse_document, MAX_FILE_BYTES};
    let content = format!("{HEADER}\n1\ta\tx\tqueued\t0{}\n", "\t".repeat(65_536));
    assert!(matches!(
        parse_document(content.as_bytes()),
        Err(QueueError::Corrupt { line: 2 })
    ));
    let dir = Dir::new();
    let bytes = vec![b'x'; MAX_FILE_BYTES as usize + 1];
    fs::write(dir.file(), &bytes).unwrap();
    assert!(matches!(
        Queue::open(&dir.file()),
        Err(QueueError::FileTooLarge)
    ));
    assert!(matches!(
        parse_document(&bytes),
        Err(QueueError::FileTooLarge)
    ));
    assert_eq!(fs::read(dir.file()).unwrap(), bytes);
    assert_eq!(fs::read(lock_path(&dir)).unwrap(), LOCK_MARKER);
}

/// Links preexistentes nos nomes candidatos, incluindo um link pendente, não são
/// seguidos, substituídos nem removidos. Só Unix: criar links simbólicos no
/// Windows exige privilégio ou modo de programador, indisponíveis no CI.
#[cfg(unix)]
#[test]
fn preexisting_temporary_links_are_preserved() {
    use std::os::unix::fs::symlink;
    let dir = Dir::new();
    let target = dir.file().with_file_name("alvo");
    fs::write(&target, b"alvo").unwrap();
    let link = save_candidate(&dir, 0);
    symlink(&target, &link).unwrap();
    let dangling_target = dir.file().with_file_name("inexistente");
    let dangling = save_candidate(&dir, 1);
    symlink(&dangling_target, &dangling).unwrap();

    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    assert_eq!(fs::read_link(&link).unwrap(), target);
    assert_eq!(fs::read(&target).unwrap(), b"alvo");
    assert_eq!(fs::read_link(&dangling).unwrap(), dangling_target);
    assert!(!dangling_target.exists());
    assert!(!save_candidate(&dir, 2).exists());
    drop(queue);
    assert_eq!(Queue::open(&dir.file()).unwrap().jobs().len(), 1);
}

// Comparar submissões individuais e em lote com os mesmos bytes finais.
#[test]
#[ignore = "benchmark manual opt-in, inclui sincronizações reais"]
fn queue_batch_baseline_manual() {
    use std::time::Instant;

    const SAMPLES: usize = 31;
    for size in [10, 100] {
        let keys: Vec<_> = (0..size).map(|id| format!("job-{id}")).collect();
        let requests: Vec<_> = keys.iter().map(|key| (key.as_str(), "x")).collect();
        let mut individual_times = Vec::with_capacity(SAMPLES);
        let mut batch_times = Vec::with_capacity(SAMPLES);
        for sample in 0..=SAMPLES {
            let a = Dir::new();
            let b = Dir::new();
            let mut individual = Queue::open(&a.file()).unwrap();
            let mut batch = Queue::open(&b.file()).unwrap();
            let mut measure_individual = || {
                let start = Instant::now();
                for &(key, adapter) in &requests {
                    individual.submit(key, adapter).unwrap();
                }
                start.elapsed().as_nanos()
            };
            let mut measure_batch = || {
                let start = Instant::now();
                assert_eq!(batch.submit_batch(&requests).unwrap().len(), size);
                start.elapsed().as_nanos()
            };
            let (single_ns, batch_ns) = if sample % 2 == 0 {
                (measure_individual(), measure_batch())
            } else {
                let batch_ns = measure_batch();
                (measure_individual(), batch_ns)
            };
            assert_eq!(individual.jobs(), batch.jobs());
            assert_eq!(fs::read(a.file()).unwrap(), fs::read(b.file()).unwrap());
            if sample != 0 {
                individual_times.push(single_ns);
                batch_times.push(batch_ns);
            }
        }
        for (operation, mut times) in [("individual", individual_times), ("batch", batch_times)] {
            times.sort_unstable();
            println!(
                "QUEUE_BATCH os={} size={size} operation={operation} samples={SAMPLES} median_ns={} p95_ns={}",
                std::env::consts::OS,
                times[SAMPLES / 2],
                times[(SAMPLES * 95).div_ceil(100) - 1]
            );
        }
    }
}

// Mede software local com identificadores sintéticos. Sem limiar temporal no CI.
#[test]
#[ignore = "benchmark manual opt-in, inclui I/O e sincronização do disco"]
fn queue_baseline_manual() {
    use std::fmt::Write as _;
    use std::hint::black_box;
    use std::time::Instant;

    const SAMPLES: usize = 31;
    const LOOKUPS: usize = 1024;
    println!(
        "QUEUE_BASELINE os={} arch={} debug_assertions={}",
        std::env::consts::OS,
        std::env::consts::ARCH,
        cfg!(debug_assertions)
    );
    for rows in [100_u64, 1_000, 9_999] {
        let mut fixture = format!("{HEADER}\n");
        for id in 1..=rows {
            writeln!(fixture, "{id}\tjob-{id}\tx\tqueued\t0").unwrap();
        }
        let mut lookup = Vec::with_capacity(SAMPLES);
        let mut submit = Vec::with_capacity(SAMPLES);
        let mut transition = Vec::with_capacity(SAMPLES);
        // Primeira amostra aquece o percurso; reconstruir a mesma fila fora da medição.
        for sample in 0..=SAMPLES {
            let dir = Dir::new();
            fs::write(dir.file(), &fixture).unwrap();
            let mut queue = Queue::open(&dir.file()).unwrap();
            let start = Instant::now();
            for index in 0..LOOKUPS {
                let id = (index as u64 * 97) % rows + 1;
                black_box(queue.get(black_box(id)).unwrap());
            }
            let lookup_ns = start.elapsed().as_nanos();
            let start = Instant::now();
            assert_eq!(queue.submit("new", "x").unwrap(), rows + 1);
            let submit_ns = start.elapsed().as_nanos();
            let start = Instant::now();
            queue.cancel(rows).unwrap();
            let transition_ns = start.elapsed().as_nanos();
            let visible =
                biolab_core::queue::parse_document(&fs::read(dir.file()).unwrap()).unwrap();
            assert_eq!(queue.jobs(), visible);
            assert_eq!(queue.get(rows).unwrap().state, State::Cancelled);
            if sample != 0 {
                lookup.push(lookup_ns);
                submit.push(submit_ns);
                transition.push(transition_ns);
            }
        }
        for (operation, mut times) in [
            ("lookup_batch_1024", lookup),
            ("submit", submit),
            ("cancel", transition),
        ] {
            times.sort_unstable();
            println!(
                "QUEUE_BASELINE rows={rows} operation={operation} samples={SAMPLES} median_ns={} p95_ns={}",
                times[SAMPLES / 2],
                times[(SAMPLES * 95).div_ceil(100) - 1]
            );
        }
    }
}

// Compara transições individuais e em lote com persistência real e bytes idênticos.
#[test]
#[ignore = "benchmark manual opt-in, inclui sincronizações reais"]
fn queue_transition_batch_baseline_manual() {
    use std::fmt::Write as _;
    use std::time::Instant;

    const SAMPLES: usize = 31;
    println!(
        "QUEUE_TRANSITION_BATCH os={} arch={} debug_assertions={}",
        std::env::consts::OS,
        std::env::consts::ARCH,
        cfg!(debug_assertions)
    );

    for size in [10_usize, 100] {
        let mut fixture = format!("{HEADER}\n");
        for id in 1..=size {
            writeln!(fixture, "{id}\tjob-{id}\tx\tqueued\t0").unwrap();
        }
        let ids: Vec<_> = (1..=size as u64).collect();
        let mut individual_start = Vec::with_capacity(SAMPLES);
        let mut batch_start = Vec::with_capacity(SAMPLES);
        let mut individual_cancel = Vec::with_capacity(SAMPLES);
        let mut batch_cancel = Vec::with_capacity(SAMPLES);

        for sample in 0..=SAMPLES {
            let individual_dir = Dir::new();
            let batch_dir = Dir::new();
            fs::write(individual_dir.file(), &fixture).unwrap();
            fs::write(batch_dir.file(), &fixture).unwrap();
            let mut individual = Queue::open(&individual_dir.file()).unwrap();
            let mut batch = Queue::open(&batch_dir.file()).unwrap();

            let mut start_individual = || {
                let start = Instant::now();
                for _ in &ids {
                    let _started = individual.start_next().unwrap();
                }
                start.elapsed().as_nanos()
            };
            let mut start_batch = || {
                let start = Instant::now();
                let started = batch.start_batch(size).unwrap();
                let elapsed = start.elapsed().as_nanos();
                assert_eq!(
                    started,
                    ids.iter().copied().map(|id| (id, 1)).collect::<Vec<_>>()
                );
                elapsed
            };
            let (individual_start_ns, batch_start_ns) = if sample % 2 == 0 {
                (start_individual(), start_batch())
            } else {
                let batch_ns = start_batch();
                (start_individual(), batch_ns)
            };
            assert_eq!(individual.jobs(), batch.jobs());
            assert_eq!(
                fs::read(individual_dir.file()).unwrap(),
                fs::read(batch_dir.file()).unwrap()
            );

            let mut cancel_individual = || {
                let start = Instant::now();
                for id in &ids {
                    individual.cancel(*id).unwrap();
                }
                start.elapsed().as_nanos()
            };
            let mut cancel_batch = || {
                let start = Instant::now();
                batch.cancel_batch(&ids).unwrap();
                start.elapsed().as_nanos()
            };
            let (individual_cancel_ns, batch_cancel_ns) = if sample % 2 == 0 {
                (cancel_individual(), cancel_batch())
            } else {
                let batch_ns = cancel_batch();
                (cancel_individual(), batch_ns)
            };
            assert_eq!(individual.jobs(), batch.jobs());
            assert_eq!(
                fs::read(individual_dir.file()).unwrap(),
                fs::read(batch_dir.file()).unwrap()
            );

            if sample != 0 {
                individual_start.push(individual_start_ns);
                batch_start.push(batch_start_ns);
                individual_cancel.push(individual_cancel_ns);
                batch_cancel.push(batch_cancel_ns);
            }
        }

        for (operation, mut times) in [
            ("individual_start", individual_start),
            ("batch_start", batch_start),
            ("individual_cancel", individual_cancel),
            ("batch_cancel", batch_cancel),
        ] {
            times.sort_unstable();
            println!(
                "QUEUE_TRANSITION_BATCH size={size} operation={operation} samples={SAMPLES} median_ns={} p95_ns={}",
                times[SAMPLES / 2],
                times[(SAMPLES * 95).div_ceil(100) - 1]
            );
        }
    }
}

#[test]
fn dense_prefix_and_sparse_high_ids_resolve_without_aliasing() {
    use biolab_core::queue::MAX_JOB_ID;

    let dir = Dir::new();
    let path = dir.file();
    let first = MAX_JOB_ID - 10;
    let second = first + 1;
    let third = first + 4;
    fs::write(
        &path,
        format!(
            "{HEADER}\n{first}\ta\tx\tqueued\t0\n{second}\tb\tx\tqueued\t0\n{third}\tc\tx\tqueued\t0\n"
        ),
    )
    .unwrap();
    let mut queue = Queue::open(&path).unwrap();
    for missing in [0, first - 1, first + 2, first + 3, MAX_JOB_ID, u64::MAX] {
        assert!(queue.get(missing).is_none());
    }
    for (id, key) in [(first, "a"), (second, "b"), (third, "c")] {
        assert_eq!(queue.get(id).unwrap().key, key);
    }
    assert_eq!(queue.submit("d", "x").unwrap(), third + 1);
    queue.cancel_batch(&[second]).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(first));
    queue
        .record_attempt_outcomes(&[(first, 1, AttemptOutcome::Succeeded)])
        .unwrap();
    assert_eq!(queue.get(first).unwrap().state, State::Succeeded);
    assert_eq!(queue.get(second).unwrap().state, State::Cancelled);
    assert_eq!(queue.start_next().unwrap(), Some(third));
}

#[test]
fn singleton_batches_match_individual_mutations_and_rejections() {
    let a = Dir::new();
    let b = Dir::new();
    let mut batch = Queue::open(&a.file()).unwrap();
    let mut individual = Queue::open(&b.file()).unwrap();
    for queue in [&mut batch, &mut individual] {
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x"), ("d", "x")])
            .unwrap();
        queue.start_batch(3).unwrap();
    }
    let before = fs::read(a.file()).unwrap();
    assert!(matches!(
        batch.record_attempt_outcomes(&[(1, 0, AttemptOutcome::Failed)]),
        Err(QueueError::StaleAttempt { .. })
    ));
    assert!(matches!(
        batch.cancel_batch(&[99]),
        Err(QueueError::UnknownJob)
    ));
    assert!(matches!(
        batch.interrupt_batch(&[4]),
        Err(QueueError::InvalidTransition { .. })
    ));
    assert_eq!(fs::read(a.file()).unwrap(), before);
    assert_eq!(batch.jobs(), individual.jobs());

    batch.interrupt_batch(&[1]).unwrap();
    individual.interrupt(1).unwrap();
    batch
        .record_attempt_outcomes(&[(2, 1, AttemptOutcome::Failed)])
        .unwrap();
    individual
        .record_attempt_outcome(2, 1, AttemptOutcome::Failed)
        .unwrap();
    batch.cancel_batch(&[3]).unwrap();
    individual.cancel(3).unwrap();
    batch.cancel_batch(&[4]).unwrap();
    individual.cancel(4).unwrap();
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(fs::read(a.file()).unwrap(), fs::read(b.file()).unwrap());
}

#[test]
fn batch_outcomes_match_individual_and_reopen() {
    let a = Dir::new();
    let b = Dir::new();
    let mut batch = Queue::open(&a.file()).unwrap();
    let mut individual = Queue::open(&b.file()).unwrap();
    for queue in [&mut batch, &mut individual] {
        queue
            .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x"), ("d", "x")])
            .unwrap();
        queue.start_batch(3).unwrap();
    }
    let outcomes = [
        (3, 1, AttemptOutcome::Interrupted),
        (1, 1, AttemptOutcome::Succeeded),
        (2, 1, AttemptOutcome::Failed),
    ];
    batch.record_attempt_outcomes(&outcomes).unwrap();
    for (id, attempt, outcome) in outcomes {
        individual
            .record_attempt_outcome(id, attempt, outcome)
            .unwrap();
    }
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(fs::read(a.file()).unwrap(), fs::read(b.file()).unwrap());
    assert_eq!(batch.get(4).unwrap().state, State::Queued);
    drop(batch);
    let mut batch = Queue::open(&a.file()).unwrap();
    assert_eq!(batch.jobs(), individual.jobs());
    assert_eq!(batch.start_next().unwrap(), Some(4));
}

#[test]
fn process_reports_are_bound_to_running_attempts_and_atomic_on_write_failure() {
    use biolab_core::queue::{ProcessEnd, ProcessReport, MAX_JOBS};
    let dir = Dir::new();
    let path = dir.file();
    let mut queue = Queue::open(&path).unwrap();
    queue.submit_batch(&[("a", "x"), ("b", "y")]).unwrap();
    queue.start_batch(2).unwrap();
    queue.check_process_cancellation(1, 1, "x").unwrap();
    queue.interrupt(1).unwrap();
    assert!(matches!(
        queue.check_process_cancellation(1, 1, "x"),
        Err(QueueError::InvalidTransition { .. })
    ));
    queue.requeue(1).unwrap();
    assert_eq!(queue.start_next().unwrap(), Some(1));
    let before = fs::read(&path).unwrap();
    let original = queue.jobs().to_vec();
    let a = ProcessReport {
        id: 1,
        attempt: 2,
        adapter_id: "x",
        end: ProcessEnd::LaunchFailed,
    };
    let b = ProcessReport {
        id: 2,
        attempt: 1,
        adapter_id: "y",
        ..a
    };
    for attempt in [1, 3] {
        assert!(matches!(
            queue.check_process_cancellation(1, attempt, "x"),
            Err(QueueError::StaleAttempt { .. })
        ));
        assert!(matches!(
            queue.record_process_reports(&[b, ProcessReport { attempt, ..a }]),
            Err(QueueError::StaleAttempt { .. })
        ));
    }
    assert!(matches!(
        queue.check_process_cancellation(1, 2, "y"),
        Err(QueueError::InvalidAdapter)
    ));
    assert!(matches!(
        queue.record_process_reports(&[
            b,
            ProcessReport {
                adapter_id: "y",
                ..a
            }
        ]),
        Err(QueueError::InvalidAdapter)
    ));
    assert!(matches!(
        queue.record_process_reports(&[a, b, a]),
        Err(QueueError::DuplicateOutcome)
    ));
    assert!(matches!(
        queue.record_process_reports(&vec![a; MAX_JOBS + 1]),
        Err(QueueError::Full)
    ));
    let _batch = COLLISION_BATCH.lock().unwrap();
    for attempt in 0..128 {
        fs::write(save_candidate(&dir, attempt), b"occupied").unwrap();
    }
    queue.record_process_reports(&[]).unwrap();
    assert!(matches!(
        queue.record_process_reports(&[b, a]),
        Err(QueueError::Io(_))
    ));
    assert_eq!(queue.jobs(), original);
    assert_eq!(fs::read(&path).unwrap(), before);
    fs::remove_file(save_candidate(&dir, 127)).unwrap();
    queue.record_process_reports(&[b, a]).unwrap();
    assert!(queue.jobs().iter().all(|job| job.state == State::Failed));
}

#[test]
fn invalid_outcome_batch_preserves_all_jobs_and_bytes() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue
        .submit_batch(&[("a", "x"), ("b", "x"), ("c", "x")])
        .unwrap();
    queue.start_batch(2).unwrap();
    queue.interrupt(2).unwrap();
    queue.requeue(2).unwrap();
    queue.start_next().unwrap();
    let before = fs::read(dir.file()).unwrap();
    let jobs = queue.jobs().to_vec();
    let valid = (1, 1, AttemptOutcome::Succeeded);
    for (invalid, expected) in [
        ((2, 1, AttemptOutcome::Failed), "stale"),
        ((99, 1, AttemptOutcome::Failed), "unknown"),
        ((3, 0, AttemptOutcome::Failed), "state"),
        (valid, "duplicate"),
        ((1, 1, AttemptOutcome::Failed), "duplicate"),
    ] {
        let result = queue.record_attempt_outcomes(&[valid, invalid]);
        assert!(matches!(
            (result, expected),
            (
                Err(QueueError::StaleAttempt {
                    reported: 1,
                    current: 2
                }),
                "stale"
            ) | (Err(QueueError::UnknownJob), "unknown")
                | (
                    Err(QueueError::InvalidTransition {
                        from: State::Queued,
                        to: State::Failed
                    }),
                    "state"
                )
                | (Err(QueueError::DuplicateOutcome), "duplicate")
        ));
        assert_eq!(queue.jobs(), jobs);
        assert_eq!(fs::read(dir.file()).unwrap(), before);
    }
    let oversized = vec![valid; biolab_core::queue::MAX_JOBS + 1];
    assert!(matches!(
        queue.record_attempt_outcomes(&oversized),
        Err(QueueError::Full)
    ));
    queue.record_attempt_outcomes(&[]).unwrap();
    assert_eq!(queue.jobs(), jobs);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    queue
        .record_attempt_outcomes(&[valid, (2, 2, AttemptOutcome::Failed)])
        .unwrap();
    assert_eq!(queue.get(2).unwrap().state, State::Failed);
}
