//! Perda das duas guardas sem executar os destrutores do supervisor.
#![forbid(unsafe_code)]
use biolab_core::queue::{
    check_tracked_reopening, AreaStatus, ProcessCleanup, Queue, QueueError, State, TrackedSnapshot,
};
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, OWNER_MARKER};
use std::fs;
use std::path::Path;
use std::process::{self, Command, Stdio};
use std::time::{Duration, Instant};

const EXIT_WITHOUT_DROP: i32 = 73;

const MODE: &str = "BIOLAB_TEST_SUPERVISOR_EXIT";
const CASE: &str = "loss::supervisor_loss_never_restarts_or_adopts_unclaimed_areas";

fn supervisor(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", CASE]));
    let dir = Path::new("session");
    fs::create_dir(dir).unwrap();
    let path = dir.join("queue.tsv");
    let mut queue = Queue::open(&path).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    let mut owners = Vec::new();
    for id in 1..=2 {
        let job = queue.get(id).unwrap().clone();
        let base = dir.join(id.to_string());
        fs::create_dir(&base).unwrap();
        let quota = Quota {
            max_total_bytes: 1,
            max_files: 1,
            max_entries: 2,
        };
        let plan = OutputPlan::new(&["item"], quota).unwrap();
        let mut owner = queue.start_custodied(&job, &base, plan).unwrap();
        owner
            .write_output(&queue, "item", &[u8::try_from(id).unwrap()])
            .unwrap();
        owners.push(owner);
    }
    if point != "running" {
        queue.interrupt_batch(&[1, 2]).unwrap();
    }
    fs::copy(&path, dir.join("before.tsv")).unwrap();
    if point == "first" {
        // Percurso com recibos individuais. Nenhum produtor foi iniciado.
        let _receipt = owners[0]
            .recovery(&queue)
            .unwrap()
            .release(ProcessCleanup::ConfirmedEmpty)
            .unwrap();
        process::exit(EXIT_WITHOUT_DROP);
    }
    process::exit(EXIT_WITHOUT_DROP);
}

fn run_child(case: &str, point: &str) -> TaskWorkspace {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "supervisor-exit").unwrap();
    let mut child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", case])
        .env(MODE, point)
        .env("RUST_TEST_NOCAPTURE", "1")
        .stderr(Stdio::inherit())
        .current_dir(root.path())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .spawn()
        .unwrap();
    let deadline = Instant::now() + Duration::from_secs(15);
    loop {
        if let Some(status) = child.try_wait().unwrap() {
            assert_eq!(status.code(), Some(EXIT_WITHOUT_DROP));
            break;
        }
        if Instant::now() >= deadline {
            let _ = child.kill();
            child.wait().unwrap();
            panic!("tempo esgotado");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    root
}

fn check(point: &str) {
    let root = run_child(CASE, point);
    let base = root.path().to_owned();
    let dir = base.join("session");
    let path = dir.join("queue.tsv");
    let before = fs::read(dir.join("before.tsv")).unwrap();
    assert_eq!(fs::read(&path).unwrap(), before);
    let mut reopened = Queue::open(&path).unwrap();
    assert_eq!(reopened.jobs().len(), 2);
    assert!(reopened
        .jobs()
        .iter()
        .all(|job| job.attempts == 1 && job.state == State::Interrupted));
    assert_eq!(reopened.start_next().unwrap(), None);
    let recovered = fs::read(&path).unwrap();
    assert_eq!(recovered != before, point == "running");
    let jobs = reopened.jobs().to_vec();
    drop(reopened);
    let mut reopened = Queue::open(&path).unwrap();
    assert_eq!(reopened.jobs(), jobs);
    assert_eq!(reopened.start_next().unwrap(), None);
    assert_eq!(fs::read(&path).unwrap(), recovered);
    for id in 1u8..=2 {
        let areas = fs::read_dir(dir.join(id.to_string()))
            .unwrap()
            .collect::<Result<Vec<_>, _>>()
            .unwrap();
        if id == 1 && point == "first" {
            assert!(areas.is_empty());
            continue;
        }
        assert_eq!(areas.len(), 1);
        let area = areas[0].path();
        assert!(area.join(OWNER_MARKER).is_file());
        assert_eq!(fs::read(area.join("item")).unwrap(), [id]);
    }
    drop(reopened);
    root.finish().unwrap();
    assert!(!base.try_exists().unwrap());
}
#[test]
fn supervisor_loss_never_restarts_or_adopts_unclaimed_areas() {
    match std::env::var(MODE) {
        Ok(point) if matches!(point.as_str(), "running" | "before" | "first") => supervisor(&point),
        Err(std::env::VarError::NotPresent) => {
            for point in ["running", "before", "first"] {
                check(point);
            }
        }
        _ => panic!("modo desconhecido"),
    }
}

const TRACKED: &str =
    "loss::tracked_crash_preserves_the_identity_of_each_attempt_without_restoring_custody";

fn tracked_child(point: &str) -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", TRACKED]));
    let areas = Path::new("areas");
    fs::create_dir(areas).unwrap();
    let mut queue = Queue::create_tracked(Path::new("queue"), areas).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    let requests = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), super::plan()))
        .collect();
    let mut owners = queue.start_custodied_batch(areas, requests).unwrap();
    owners[0].write_output(&queue, "out/item", b"one").unwrap();
    let (a, b) = owners.split_at_mut(1);
    let mut writer = b[0].begin_output(&queue, "out/item", 3).unwrap();
    writer.append(&queue, b"p").unwrap();
    match point {
        "partial" => (),
        "cancelled" => queue.cancel(1).unwrap(),
        "released" => {
            queue.interrupt_batch(&[1, 2]).unwrap();
            let _receipt = queue
                .release_custodied(a[0].recovery(&queue).unwrap(), super::EMPTY)
                .unwrap();
            process::exit(EXIT_WITHOUT_DROP);
        }
        _ => panic!("ponto de saída inválido"),
    }
    process::exit(EXIT_WITHOUT_DROP)
}

#[test]
fn tracked_crash_preserves_the_identity_of_each_attempt_without_restoring_custody() {
    match std::env::var(MODE) {
        Ok(point) => tracked_child(&point),
        Err(std::env::VarError::NotPresent) => (),
        _ => panic!("modo inválido"),
    }
    for point in ["partial", "released", "cancelled"] {
        let root = run_child(TRACKED, point);
        let path = root.path().join("queue");
        let areas = root.path().join("areas");
        let before = fs::read(&path).unwrap();
        let snapshot = TrackedSnapshot::parse(&before).unwrap();
        let previous = snapshot.inspect_areas(&areas).unwrap();
        let mut queue = Queue::open_tracked(&path).unwrap();
        let after = fs::read(&path).unwrap();
        let pair = [before.as_slice(), b"===\n", &after].concat();
        let summary = check_tracked_reopening(&pair).unwrap().unwrap();
        assert_eq!(summary.running_to_interrupted, previous.running);
        assert_eq!(summary.total_attempts, 2);
        assert!(queue.requeue_batch(&[1, 2]).is_err());
        assert!(queue.requeue(2).is_err());
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        assert_eq!(fs::read(&path).unwrap(), after);
        let report = queue.inspect_areas(&areas).unwrap();
        assert_eq!(report.interrupted, if point == "cancelled" { 1 } else { 2 });
        assert_eq!(report.running, 0);
        assert_eq!(report.areas.len(), 2);
        for (index, area) in report.areas.iter().enumerate() {
            assert_eq!(area.name, previous.areas[index].name);
            let info = area.attempt.as_ref().unwrap();
            assert_eq!((info.job_id, info.attempt), (index as u64 + 1, 1));
            if point == "released" && index == 0 {
                assert_eq!(area.status, AreaStatus::AreaNotSeen);
            } else {
                assert_eq!(area.status, AreaStatus::MetadataMatchUnverified);
                let expected: &[u8] = if index == 0 { b"one" } else { b"p" };
                assert_eq!(
                    fs::read(areas.join(&area.name).join("out/item")).unwrap(),
                    expected
                );
            }
        }
        // A decisão administrativa resolve o estado da tarefa, mas nunca
        // recupera a posse dos ficheiros nem transforma um prefixo em sucesso.
        let current = TrackedSnapshot::parse(&after).unwrap();
        let selected = if point == "cancelled" {
            &[2][..]
        } else {
            &[1, 2][..]
        };
        queue.cancel_reviewed(&current, selected).unwrap();
        let terminal = fs::read(&path).unwrap();
        assert!(matches!(
            queue.cancel_reviewed(&current, selected),
            Err(QueueError::BindingMismatch)
        ));
        drop(queue);
        let mut queue = Queue::open_tracked(&path).unwrap();
        assert_eq!(queue.submit("a", "fixture").unwrap(), 1);
        assert_eq!(queue.submit("b", "fixture").unwrap(), 2);
        assert!(queue.requeue_batch(&[1, 2]).is_err());
        assert_eq!(fs::read(&path).unwrap(), terminal);
        let final_report = queue.inspect_areas(&areas).unwrap();
        assert_eq!(
            (
                final_report.running,
                final_report.interrupted,
                final_report.pending_terminal
            ),
            (0, 0, 2)
        );
        let mut expected = report;
        for area in &mut expected.areas {
            area.attempt.as_mut().unwrap().state = State::Cancelled;
        }
        assert_eq!(final_report.areas, expected.areas);
        for (area, contents) in final_report.areas.iter().zip([b"one".as_slice(), b"p"]) {
            if area.status != AreaStatus::AreaNotSeen {
                assert_eq!(
                    fs::read(areas.join(&area.name).join("out/item")).unwrap(),
                    contents
                );
            }
        }
        drop(queue);
        root.finish().unwrap();
    }
}
