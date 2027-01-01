pub(in crate::queue::storage) mod creation;
mod decision;

use super::*;
use crate::queue::scratch::{
    check_local_reopening, inspect_local, review_local_publication, review_publication,
    review_reopening, Kind, ScratchError, ScratchQueue,
};
use crate::queue::{Job, ProcessCleanup, Queue, State, MAX_ATTEMPTS};
use crate::recovery::AttemptId;
use crate::workspace::{directory_id, TaskWorkspace};
use std::cell::Cell;
use std::process::{self, Command, Stdio};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stop {
    Never,
    RefuseRename,
    Before,
    After,
    SecondBefore,
    SecondAfter,
    SecondRefusal,
    ThirdBefore,
    ThirdAfter,
    ThirdRefusal,
}

thread_local! {
    static STOP: Cell<Stop> = const { Cell::new(Stop::Never) };
}

// Pontos de paragem apenas no binário de testes. O processo termina sem Drop.
pub(super) fn prepared() -> Result<(), QueueError> {
    match STOP.get() {
        Stop::Before => process::exit(72),
        Stop::RefuseRename => Err(io::Error::other("substituição recusada").into()),
        _ => Ok(()),
    }
}
pub(super) fn settling() {
    match STOP.get() {
        Stop::After => process::exit(73),
        Stop::SecondBefore => STOP.set(Stop::Before),
        Stop::SecondAfter => STOP.set(Stop::After),
        Stop::SecondRefusal => STOP.set(Stop::RefuseRename),
        Stop::ThirdBefore => STOP.set(Stop::SecondBefore),
        Stop::ThirdAfter => STOP.set(Stop::SecondAfter),
        Stop::ThirdRefusal => STOP.set(Stop::SecondRefusal),
        _ => {}
    }
}

const TEST: &str = "queue::storage::checkpoint::tests::owner_exit_either_side_of_rename_uses_only_the_visible_image";
const CHILD: &str = "BIOLAB_TEST_SCRATCH_PUBLICATION";

fn run_child(test: &str, point: &str, root: &Path) -> Option<i32> {
    use std::time::{Duration, Instant};
    // Cada filho termina deliberadamente sem Drop. Não sobrepor estas
    // injeções independentes no mesmo conjunto de reservas nativas.
    static CRASH: std::sync::Mutex<()> = std::sync::Mutex::new(());
    let _guard = CRASH.lock().unwrap();
    let mut child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", test])
        .env(CHILD, point)
        .env("RUST_TEST_NOCAPTURE", "1")
        .stderr(Stdio::inherit())
        .current_dir(root)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .spawn()
        .unwrap();
    let deadline = Instant::now() + Duration::from_secs(30);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                assert_ne!(status.code(), Some(101), "falha no filho {test} em {point}");
                return status.code();
            }
            Ok(None) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(10)),
            _ => {
                let _ = child.kill();
                child.wait().unwrap();
                panic!("não foi possível confirmar a saída do processo de teste");
            }
        }
    }
}

fn crash(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", TEST]));
    let mut store = ScratchQueue::create(Path::new("queue"), Path::new("root")).unwrap();
    store.submit(&["started", "uncertain", "waiting"]).unwrap();
    store.start(&[(1, b"first")]).unwrap();
    STOP.set(match point {
        "before" => Stop::Before,
        "after" => Stop::After,
        _ => panic!(),
    });
    store.start(&[(2, b"second")]).unwrap();
    panic!("faltou interromper a publicação")
}

fn single(queue: &Path) {
    let document = fs::read(queue).unwrap();
    let (id, observed) = read_bounded_file(queue, super::super::MAX_TRACKED_BYTES).unwrap();
    assert_eq!(observed, document);
    let sealed = encode(
        Image {
            file: id,
            data: &document,
        },
        None,
    )
    .unwrap();
    assert_eq!(fs::read(path(queue)).unwrap(), sealed.as_bytes());
}

#[test]
fn owner_exit_either_side_of_rename_uses_only_the_visible_image() {
    if let Ok(point) = std::env::var(CHILD) {
        crash(&point)
    }
    for (point, code, state) in [
        ("before", 72, State::Queued),
        ("after", 73, State::Interrupted),
    ] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "witness").unwrap();
        let root = owner.path().join("root");
        let queue = owner.path().join("queue");
        fs::create_dir(&root).unwrap();
        assert_eq!(run_child(TEST, point, owner.path()), Some(code));
        let record = fs::read_to_string(path(&queue)).unwrap();
        assert_eq!(record.matches("biolab-scratch-queue").count(), 2);
        let residue = fs::read_dir(owner.path())
            .unwrap()
            .map(|e| e.unwrap().path())
            .filter(|p| {
                p.file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("queue.tmp-")
            })
            .map(|p| {
                let data = fs::read(&p).unwrap();
                (p, data)
            })
            .collect::<Vec<_>>();
        assert_eq!(residue.len(), usize::from(point == "before"));
        let visible = fs::read_to_string(&queue).unwrap();
        let pair = format!("{visible}===\n{record}");
        let report = inspect_local(&queue, &root).unwrap();
        let (position, running) = if point == "before" {
            (Publication::Before, 1)
        } else {
            (Publication::After, 2)
        };
        assert_eq!(report.summary.publication, position);
        let local = review_local_publication(&queue, &root).unwrap();
        let copy = review_publication(pair.as_bytes()).unwrap().unwrap();
        assert_eq!(local.summary, report.summary);
        assert_eq!(local.summary, copy.summary);
        assert!(local.local.is_some() && copy.local.is_none());
        assert_eq!(local.change, copy.change);
        assert_eq!(
            local.change,
            Some(PublicationChange::Transition {
                from: State::Queued,
                to: State::Running,
                jobs: vec![AttemptChange {
                    job_id: 2,
                    before: 0,
                    after: 1
                }],
            })
        );
        assert_eq!(report.pending.len(), running);
        assert_eq!(report.summary.running, running);
        assert!(check_local_reopening(&queue, &root, pair.as_bytes())
            .unwrap()
            .is_none());
        assert_eq!(fs::read_to_string(path(&queue)).unwrap(), record);
        assert_eq!(fs::read_to_string(&queue).unwrap(), visible);
        for pass in 0..2 {
            let store = if pass == 0 {
                let review = review_reopening(&queue, &root).unwrap();
                assert_eq!(review.publication(), &local);
                assert_eq!(review.pending(), report.pending);
                ScratchQueue::open_reviewed(review).unwrap()
            } else {
                ScratchQueue::open(&queue, &root).unwrap()
            };
            assert_eq!(store.reserved_bytes(), 0);
            assert_eq!(
                store
                    .jobs()
                    .iter()
                    .map(|j| (j.state, j.attempts))
                    .collect::<Vec<_>>(),
                [
                    (State::Interrupted, 1),
                    (state, u32::from(state == State::Interrupted)),
                    (State::Queued, 0)
                ]
            );
            single(&queue);
            drop(store);
            let checked = check_local_reopening(&queue, &root, pair.as_bytes())
                .unwrap()
                .unwrap();
            assert_eq!(checked.running_to_interrupted, running);
            let recovered = inspect_local(&queue, &root).unwrap();
            let settled = review_local_publication(&queue, &root).unwrap();
            assert_eq!(settled.summary, recovered.summary);
            assert!(settled.change.is_none());
            assert_eq!(recovered.summary.publication, Publication::Settled);
            assert_eq!(recovered.summary.interrupted, running);
            for (p, data) in &residue {
                assert_eq!(fs::read(p).unwrap(), *data);
            }
        }
    }
}

#[test]
fn failure_after_durable_intent_requires_reopen_even_when_the_rename_was_refused() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "intent").unwrap();
    let root = owner.path().join("root");
    let queue = owner.path().join("queue");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["original"]).unwrap();
    let original = fs::read(&queue).unwrap();
    let previous = fs::read(path(&queue)).unwrap();
    STOP.set(Stop::RefuseRename);
    let outcome = store.start(&[(1, b"discard")]);
    STOP.set(Stop::Never);
    assert!(outcome.is_err());
    assert_eq!(store.reserved_bytes(), 0);
    assert!(store.submit(&["other"]).is_err());
    drop(store);
    assert_eq!(fs::read(&queue).unwrap(), original);
    assert_ne!(fs::read(path(&queue)).unwrap(), previous);
    let pending = fs::read(path(&queue)).unwrap();
    let pair = [original.as_slice(), b"===\n", &pending].concat();
    let report = inspect_local(&queue, &root).unwrap();
    assert_eq!(report.summary.publication, Publication::Before);
    assert!(report.pending.is_empty());
    assert!(check_local_reopening(&queue, &root, &pair)
        .unwrap()
        .is_none());
    // A falta da segunda guarda não permite liquidar uma intenção durável.
    let directory = crate::queue::scratch::ScratchDirectory::new(&root).unwrap();
    let refusal = Queue::reopen_scratch(&queue, &directory, Kind::RoundTrip, || {
        Err(ScratchError::UnexpectedEntry)
    });
    assert!(matches!(refusal, Err(ScratchError::UnexpectedEntry)));
    let unexpected = root.join("late");
    let refusal = Queue::reopen_scratch(&queue, &directory, Kind::RoundTrip, || {
        let lease = directory.claim()?;
        fs::write(&unexpected, b"preserve").unwrap();
        Ok(lease)
    });
    assert!(matches!(refusal, Err(ScratchError::UnexpectedEntry)));
    assert_eq!(fs::read(&unexpected).unwrap(), b"preserve");
    fs::remove_file(unexpected).unwrap();
    assert_eq!(fs::read(&queue).unwrap(), original);
    assert_eq!(fs::read(path(&queue)).unwrap(), pending);
    drop(ScratchQueue::open(&queue, &root).unwrap());
    assert_eq!(fs::read(path(&queue)).unwrap(), previous);
    assert_eq!(
        check_local_reopening(&queue, &root, &pair)
            .unwrap()
            .unwrap()
            .running_to_interrupted,
        0
    );
    let mut store = ScratchQueue::open(&queue, &root).unwrap();
    assert_eq!(store.jobs().len(), 1);
    assert_eq!(store.start(&[(1, b"new")]).unwrap()[0].id().attempt, 1);
    single(&queue);
}

#[test]
fn interrupted_retry_and_abandon_report_only_selected_tasks_without_acting_on_them() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "decision").unwrap();
    let root = owner.path().join("root");
    let queue = owner.path().join("queue");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["first", "untouched", "third"]).unwrap();
    store.start(&[(1, b""), (2, b""), (3, b"")]).unwrap();
    drop(store);

    for to in [State::Queued, State::Cancelled] {
        let mut store = ScratchQueue::open(&queue, &root).unwrap();
        let preserved = store.jobs().to_vec();
        let [first, third] =
            [1, 3].map(|job_id| store.review(AttemptId { job_id, attempt: 1 }).unwrap());
        STOP.set(Stop::RefuseRename);
        let refused = if to == State::Queued {
            store.retry(&[
                (&third, ProcessCleanup::ConfirmedEmpty),
                (&first, ProcessCleanup::ConfirmedEmpty),
            ])
        } else {
            store.abandon(&[&third, &first])
        };
        STOP.set(Stop::Never);
        assert!(refused.is_err());
        drop(store);
        let witness = fs::read(path(&queue)).unwrap();
        let visible = fs::read(&queue).unwrap();
        let review = review_local_publication(&queue, &root).unwrap();
        assert_eq!(review.summary.publication, Publication::Before);
        assert_eq!(review.summary.interrupted, 3);
        assert_eq!(
            review.change,
            Some(PublicationChange::Transition {
                from: State::Interrupted,
                to,
                jobs: [1, 3]
                    .map(|job_id| AttemptChange {
                        job_id,
                        before: 1,
                        after: 1
                    })
                    .to_vec(),
            })
        );
        assert_eq!(fs::read(path(&queue)).unwrap(), witness);
        assert_eq!(fs::read(&queue).unwrap(), visible);
        let reopened = ScratchQueue::open(&queue, &root).unwrap();
        assert_eq!(reopened.jobs(), preserved);
        single(&queue);
    }
}

#[test]
fn a_changed_hidden_submission_invalidates_a_review_even_when_reports_are_identical() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "hidden-append").unwrap();
    let root = owner.path().join("slots");
    let queue = owner.path().join("queue");
    let witness = path(&queue);
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["first"]).unwrap();
    STOP.set(Stop::RefuseRename);
    let refused = store.submit(&["first", "second"]);
    STOP.set(Stop::Never);
    assert!(refused.is_err());
    drop(store);

    let old = review_reopening(&queue, &root).unwrap();
    assert_eq!(old.publication().summary.publication, Publication::Before);
    let visible = fs::read(&queue).unwrap();
    let original = fs::read_to_string(&witness).unwrap();
    let changed = original.replace("second", "hidden");
    assert_ne!(original, changed);
    fs::write(&witness, &changed).unwrap();
    let current = review_reopening(&queue, &root).unwrap();
    assert_eq!(old.publication(), current.publication());
    assert_eq!(old.pending(), current.pending());
    assert!(matches!(
        ScratchQueue::open_reviewed(old),
        Err(ScratchError::Queue(QueueError::DocumentChanged))
    ));
    assert_eq!(fs::read(&queue).unwrap(), visible);
    assert_eq!(fs::read_to_string(&witness).unwrap(), changed);
    let store = ScratchQueue::open_reviewed(current).unwrap();
    assert_eq!(store.jobs().len(), 1);
    assert_eq!(store.jobs()[0].key, "first");
    assert_eq!(fs::read(&queue).unwrap(), visible);
    single(&queue);
}

#[test]
fn an_impossible_hidden_image_is_preserved_instead_of_settled_on_reopen() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "hidden").unwrap();
    let root = owner.path().join("root");
    let queue = owner.path().join("queue");
    let witness = path(&queue);
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["waiting"]).unwrap();
    STOP.set(Stop::RefuseRename);
    let outcome = store.start(&[(1, b"discard")]);
    STOP.set(Stop::Never);
    assert!(outcome.is_err());
    drop(store);

    let pending = fs::read(&witness).unwrap();
    let (old, next) = images(&pending).unwrap();
    let next = next.unwrap();
    let record_id = super::super::checked_path(&witness).unwrap();
    for file in [
        (next.file.0 ^ 1, next.file.1),
        super::super::checked_path(&queue.with_extension("lock")).unwrap(),
        directory_id(&root).unwrap(),
        directory_id(owner.path()).unwrap(),
        record_id,
    ] {
        let changed = encode(old, Some(Image { file, ..next })).unwrap();
        fs::write(&witness, &changed).unwrap();
        let observed = inspect_local(&queue, &root);
        let reopened = ScratchQueue::open(&queue, &root);
        assert!(reopened.is_err(), "foi liquidada uma imagem incompatível");
        assert!(observed.is_err());
        assert_eq!(fs::read(&queue).unwrap(), old.data);
        assert_eq!(fs::read(&witness).unwrap(), changed.as_bytes());
        assert_eq!(super::super::checked_path(&witness).unwrap(), record_id);
        assert!(fs::read_dir(&root).unwrap().next().is_none());
    }
    fs::write(&witness, pending).unwrap();
    let store = ScratchQueue::open(&queue, &root).unwrap();
    assert_eq!(store.jobs()[0].state, State::Queued);
    assert_eq!(store.jobs()[0].attempts, 0);
    single(&queue);
}

#[test]
fn only_one_reachable_publication_can_be_pending() {
    let valid_change = |old: &[Job], new: &[Job]| change::describe(old, new).is_some();
    fn job(id: u64, state: State, attempts: u32) -> Job {
        Job {
            id,
            key: format!("key{id}"),
            adapter_id: "scratch-roundtrip".into(),
            state,
            attempts,
        }
    }
    use State::*;
    let old = (1..=4).map(|id| job(id, Queued, 0)).collect::<Vec<_>>();
    assert!(valid_change(&[], &old));
    assert!(!valid_change(&old, &old));
    let mut next = old.clone();
    next[1] = job(2, Running, 1);
    assert!(!valid_change(&old, &next));
    next[0] = job(1, Running, 1);
    assert!(valid_change(&old, &next));
    next[2] = job(3, Running, 1);
    let mut end = next.clone();
    end[0].state = Interrupted;
    assert!(valid_change(&next, &end));
    end[2].state = Interrupted;
    assert!(!valid_change(&next, &end));
    end[1].state = Interrupted;
    assert!(valid_change(&next, &end));
    assert!(!valid_change(&end, &next));
    let changed = [
        job(1, Queued, 1),
        job(2, Queued, 1),
        job(3, Queued, 1),
        job(4, Queued, 0),
    ];
    assert!(valid_change(&end, &changed));
    for bad in [
        job(1, Failed, 1),
        job(1, Running, 2),
        job(2, Running, 1),
        job(1, Cancelled, 1),
    ] {
        let mut copy = next.clone();
        copy[0] = bad;
        assert!(!valid_change(&old, &copy));
    }
    for j in &mut end[..3] {
        j.state = Succeeded;
    }
    assert!(!valid_change(&next, &end));
    assert!(!valid_change(&end, &old));
    assert!(!valid_change(&old, &next[..3]));
}

#[test]
fn last_attempt_can_be_abandoned_but_never_retried_after_publication() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "exhausted").unwrap();
    let root = owner.path().join("root");
    let queue = owner.path().join("queue");
    fs::create_dir(&root).unwrap();
    let mut store = ScratchQueue::create(&queue, &root).unwrap();
    store.submit(&["one"]).unwrap();
    store.start(&[(1, b"last")]).unwrap();
    drop(store);
    // Imagem sintética deste teste. Evita mil ciclos de escrita síncrona.
    let mut text = fs::read_to_string(&queue).unwrap();
    assert!(text.ends_with("\trunning\t1\n"));
    text.truncate(text.len() - 2);
    writeln!(text, "{MAX_ATTEMPTS}").unwrap();
    fs::write(&queue, &text).unwrap();
    let id = super::super::checked_path(&queue).unwrap();
    let record = encode(
        Image {
            file: id,
            data: text.as_bytes(),
        },
        None,
    )
    .unwrap();
    fs::write(path(&queue), record).unwrap();
    let inspected = inspect_local(&queue, &root).unwrap();
    assert_eq!(inspected.pending.len(), 1);
    assert!(inspected.pending[0].attempt_limit_reached);
    let mut store = ScratchQueue::open(&queue, &root).unwrap();
    let review = store
        .review(AttemptId {
            job_id: 1,
            attempt: MAX_ATTEMPTS,
        })
        .unwrap();
    assert!(store
        .retry(&[(&review, ProcessCleanup::ConfirmedEmpty)])
        .is_err());
    store.abandon(&[&review]).unwrap();
    assert_eq!(store.jobs()[0].state, State::Cancelled);
    single(&queue);
}
