//! Perda das duas guardas sem executar os destrutores do supervisor.
#![forbid(unsafe_code)]
use biolab_core::queue::{ProcessCleanup, Queue, State};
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

fn check(point: &str) {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "supervisor-exit").unwrap();
    let base = root.path().to_owned();
    let mut child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", CASE])
        .env(MODE, point)
        .current_dir(&base)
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
