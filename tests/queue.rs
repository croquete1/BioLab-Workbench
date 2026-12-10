//! Testes da fila persistente (F02.2): estados, idempotência, gravação atómica e recuperação.
//! Identificadores sintéticos; nenhuma tarefa é executada.

use biolab_core::queue::{Queue, QueueError, State, HEADER};
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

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
        ] {
            assert!(matches!(attempt, Err(QueueError::InvalidTransition { .. })));
        }
    }
    assert!(matches!(queue.cancel(99), Err(QueueError::UnknownJob)));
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

#[test]
fn failed_save_leaves_memory_and_disk_unchanged() {
    let dir = Dir::new();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    let before = fs::read(dir.file()).unwrap();
    // Um diretório no lugar do temporário faz a gravação falhar.
    let temporary = format!("{}.tmp-{}", dir.file().display(), std::process::id());
    fs::create_dir(&temporary).unwrap();
    fs::write(PathBuf::from(&temporary).join("x"), b"x").unwrap();
    assert!(matches!(queue.submit("b", "x"), Err(QueueError::Io(_))));
    assert!(matches!(queue.start_next(), Err(QueueError::Io(_))));
    assert_eq!(queue.jobs().len(), 1);
    assert_eq!(queue.get(1).unwrap().state, State::Queued);
    assert_eq!(fs::read(dir.file()).unwrap(), before);
    fs::remove_dir_all(&temporary).unwrap();
    assert_eq!(queue.submit("b", "x").unwrap(), 2);
}

#[test]
fn stale_temporary_from_interrupted_save_is_replaced() {
    let dir = Dir::new();
    let temporary = format!("{}.tmp-{}", dir.file().display(), std::process::id());
    fs::write(&temporary, b"partial").unwrap();
    let mut queue = Queue::open(&dir.file()).unwrap();
    queue.submit("a", "x").unwrap();
    assert!(!PathBuf::from(&temporary).exists());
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
