use biolab_core::adapter::{parse_descriptor, AdapterDescriptor, Version};
use biolab_core::exchange::{
    ExchangeError, Request, Response, Status, MAX_FRAME_BYTES, MAX_PAYLOAD_BYTES,
};
use biolab_core::exchange_io::{read_response, write_request, TransportError};
use biolab_core::queue::{
    ProcessCleanup, ProcessEnd, ProcessReport, Queue, QueueError, RecoveryError, State,
};
use biolab_core::recovery::ReleaseError;
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace, WorkspaceError};
use std::fs;
use std::io::{self, Cursor, Read, Write};
use std::path::Path;
use std::process::{Child, ChildStdin, Command, ExitStatus, Stdio};
use std::thread;
use std::time::{Duration, Instant};

#[path = "exchange_process/contracts.rs"]
mod contracts;
#[path = "exchange_process/tracked.rs"]
mod tracked;

const FIXTURE_TIMEOUT: Duration = Duration::from_secs(10);
// Debian fornece python3 sem exigir que exista o alias opcional python.
#[cfg(not(windows))]
fn fixture_python() -> &'static Path {
    Path::new("python3")
}

// Em Windows, `python` pode ser o atalho do gestor de instalações. Com o ambiente
// reduzido da fixture, o atalho escreve avisos em stderr, o canal de controlo da
// testemunha. Resolver uma vez, com o ambiente normal, e arrancar o interpretador.
#[cfg(windows)]
fn fixture_python() -> &'static Path {
    static PYTHON: std::sync::OnceLock<std::path::PathBuf> = std::sync::OnceLock::new();
    PYTHON.get_or_init(|| {
        let script = "import sys; sys.stdout.buffer.write(sys.executable.encode('utf-8'))";
        let output = Command::new("python")
            .args(["-I", "-S", "-B", "-c", script])
            .stdin(Stdio::null())
            .output()
            .expect("Python is available");
        assert!(output.status.success());
        let path = std::path::PathBuf::from(String::from_utf8(output.stdout).unwrap());
        assert!(path.is_absolute());
        path
    })
}

fn descriptor() -> AdapterDescriptor {
    parse_descriptor("1", include_bytes!("fixtures/adapter-descriptor-v1.tsv"))
        .expect("descriptor fixture is valid")
}

fn request(payload: Vec<u8>) -> Request {
    Request {
        request_id: 7,
        adapter_id: "fixture-adapter".to_owned(),
        adapter_version: Version {
            major: 1,
            minor: 2,
            patch: 3,
        },
        operation: "fixture-echo",
        payload,
    }
}

struct ChildGuard(Option<Child>);

impl Drop for ChildGuard {
    fn drop(&mut self) {
        if let Some(child) = self.0.as_mut() {
            if child.try_wait().ok().flatten().is_none() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

struct Invocation {
    stdout: Vec<u8>,
    status: ExitStatus,
    stdout_over_limit: bool,
}

fn local_command(binary: &Path) -> Command {
    let mut command = Command::new(binary);
    command
        .env_clear()
        .env("PATH", std::env::var_os("PATH").unwrap_or_default())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    for name in ["SystemRoot", "WINDIR"] {
        if let Some(value) = std::env::var_os(name) {
            command.env(name, value);
        }
    }
    command
}

fn fixture_command(filename: &str, mode: &str) -> Command {
    let fixture = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join(filename);
    let mut command = local_command(fixture_python());
    command.args(["-I", "-S", "-B"]).arg(fixture).arg(mode);
    command
}

fn start_fixture(mode: &str) -> ChildGuard {
    let child = fixture_command("adapter-process.py", mode)
        .spawn()
        .expect("Python fixture process starts");
    ChildGuard(Some(child))
}

fn finish_fixture(guard: ChildGuard) -> Invocation {
    finish_before(guard, FIXTURE_TIMEOUT)
}

fn finish_before(mut guard: ChildGuard, timeout: Duration) -> Invocation {
    let child = guard.0.as_mut().expect("fixture child exists");
    let stdout = child.stdout.take().expect("fixture stdout is piped");
    let mut reader = Some(thread::spawn(move || {
        let mut bytes = Vec::new();
        stdout
            .take((MAX_FRAME_BYTES + 1) as u64)
            .read_to_end(&mut bytes)
            .map(|_| bytes)
    }));
    let mut captured_stdout = None;
    let deadline = Instant::now() + timeout;
    let status = loop {
        if reader.as_ref().is_some_and(thread::JoinHandle::is_finished) {
            let bytes = reader
                .take()
                .expect("fixture stdout reader exists")
                .join()
                .expect("fixture stdout reader did not panic")
                .expect("fixture stdout is readable");
            if bytes.len() > MAX_FRAME_BYTES {
                let status = match child.try_wait() {
                    Ok(Some(status)) => status,
                    Ok(None) => {
                        let _ = child.kill();
                        child.wait().expect("overflowing fixture process exits")
                    }
                    Err(error) => {
                        let _ = child.kill();
                        let _ = child.wait();
                        panic!("could not observe overflowing fixture process: {error}");
                    }
                };
                guard.0.take();
                return Invocation {
                    stdout: bytes,
                    status,
                    stdout_over_limit: true,
                };
            }
            captured_stdout = Some(bytes);
        }
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if Instant::now() < deadline => {
                thread::sleep(Duration::from_millis(10));
            }
            Ok(None) => {
                let _ = child.kill();
                let _ = child.wait();
                if let Some(reader) = reader.take() {
                    let _ = reader.join();
                }
                panic!("synthetic adapter fixture exceeded its test watchdog");
            }
            Err(error) => {
                let _ = child.kill();
                let _ = child.wait();
                if let Some(reader) = reader.take() {
                    let _ = reader.join();
                }
                panic!("could not observe synthetic adapter fixture: {error}");
            }
        }
    };
    let stdout = match captured_stdout {
        Some(bytes) => bytes,
        None => reader
            .take()
            .expect("fixture stdout reader exists")
            .join()
            .expect("fixture stdout reader did not panic")
            .expect("fixture stdout is readable"),
    };
    assert!(
        stdout.len() <= MAX_FRAME_BYTES,
        "fixture stdout exceeds frame limit"
    );
    guard.0.take();
    Invocation {
        stdout,
        status,
        stdout_over_limit: false,
    }
}

#[test]
fn integrated_queue_observes_quota_and_original_processes_before_publication() {
    // O dono externo concorre agora pelas mesmas 32 parcelas da bateria.
    let _capacity = contracts::disposable::schedule::full();
    let mut command = local_command(fixture_python());
    // O controlador compila os dois alvos fixos com Cargo offline. Conservar
    // a toolchain desta bateria, nunca relançar os testes a partir do teste.
    for key in [
        "HOME",
        "USERPROFILE",
        // Localização das Build Tools MSVC só no controlador de compilação.
        #[cfg(windows)]
        "LIB",
        #[cfg(windows)]
        "INCLUDE",
        #[cfg(windows)]
        "LIBPATH",
        "ProgramFiles",
        "ProgramFiles(x86)",
        "ProgramW6432",
        "PROGRAMDATA",
        "SystemDrive",
        "APPDATA",
        "LOCALAPPDATA",
        "TMP",
        "TEMP",
        "TMPDIR",
        "CARGO_HOME",
        "CARGO_TARGET_DIR",
        "CARGO_BUILD_JOBS",
        "CARGO_INCREMENTAL",
        "RUSTUP_HOME",
        "RUSTUP_TOOLCHAIN",
    ] {
        if let Some(value) = std::env::var_os(key) {
            command.env(key, value);
        }
    }
    command
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .args([
            "-I",
            "-S",
            "-B",
            "-X",
            "utf8",
            "-W",
            "error",
            "scripts/verify_local_delivery.py",
            "--test-diagnostic",
        ])
        .stdin(Stdio::null());
    if !cfg!(debug_assertions) {
        command.arg("--release");
    }
    let tmpfs = cfg!(target_os = "linux") && std::env::var_os("BIOLAB_TEST_ECHO_TMPFS").is_some();
    let evidence = if tmpfs {
        assert_eq!(std::env::var("BIOLAB_TEST_ECHO_TMPFS").unwrap(), "2097152");
        command.arg("--prove-tmpfs");
        "tmpfs=2097152 waitpid=ECHILD"
    } else if cfg!(windows) {
        "aplicação-Windows=2097152 Job=0"
    } else {
        "reservas=2097152 waitpid=ECHILD"
    };
    let child = ChildGuard(Some(command.spawn().unwrap()));
    let output = finish_before(child, Duration::from_secs(300));
    let expected = [
        "sucesso",
        "cancelamento",
        "perda-da-fila",
        "perda-da-testemunha",
        "perda-do-controlador",
        "sem-confirmação",
        "perda-antes-da-publicação",
        "perda-da-testemunha-e-da-fila",
    ]
    .map(|case| format!("F02 integração {case} {evidence} reabertura=ok\n"))
    .concat();
    assert!(!output.stdout_over_limit);
    let actual = std::str::from_utf8(&output.stdout)
        .expect("relatório de integração em UTF-8")
        .replace("\r\n", "\n");
    let confirmed = actual
        .lines()
        .zip(expected.lines())
        .take_while(|(a, b)| a == b)
        .count();
    let diagnostic = actual
        .lines()
        .nth(confirmed)
        .filter(|line| {
            line.starts_with("F02-DIAG ")
                && line.len() <= 192
                && line
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b" _:-".contains(&b))
        })
        .unwrap_or("sem diagnóstico válido");
    assert!(
        output.status.success(),
        "integração da fila: {}, cenários confirmados={confirmed}, {diagnostic}",
        output.status
    );
    assert!(
        actual == expected,
        "relatório divergente após {confirmed} cenários"
    );
}

fn run_fixture(mode: &str, sent: &Request) -> (Result<Response, TransportError>, Invocation) {
    let descriptor = descriptor();
    let mut child = start_fixture(mode);
    let mut stdin = child
        .0
        .as_mut()
        .and_then(|process| process.stdin.take())
        .expect("fixture stdin is piped");
    write_request("1", &descriptor, sent, &mut stdin).expect("valid request is written");
    drop(stdin);

    let invocation = finish_fixture(child);
    assert!(!invocation.stdout_over_limit);
    let mut stdout = Cursor::new(invocation.stdout.as_slice());
    let response = read_response("1", &descriptor, sent, &mut stdout);
    (response, invocation)
}

struct CountingWriter<W> {
    inner: W,
    writes: usize,
    flushes: usize,
}

impl<W> CountingWriter<W> {
    fn new(inner: W) -> Self {
        Self {
            inner,
            writes: 0,
            flushes: 0,
        }
    }
}

impl<W: Write> Write for CountingWriter<W> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        self.writes += 1;
        self.inner.write(bytes)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.flushes += 1;
        self.inner.flush()
    }
}

fn assert_rejected_before_process_io(
    mode: &str,
    version: &str,
    sent: &Request,
    expected: TransportError,
) {
    let descriptor = descriptor();
    let mut child = start_fixture(mode);
    let stdin: ChildStdin = child
        .0
        .as_mut()
        .and_then(|process| process.stdin.take())
        .expect("fixture stdin is piped");
    let mut writer = CountingWriter::new(stdin);
    assert_eq!(
        write_request(version, &descriptor, sent, &mut writer),
        Err(expected)
    );
    assert_eq!((writer.writes, writer.flushes), (0, 0));
    drop(writer);

    let invocation = finish_fixture(child);
    assert!(!invocation.stdout_over_limit);
    assert_eq!(invocation.status.code(), Some(2));
    assert!(invocation.stdout.is_empty());
}

#[test]
fn external_fixture_round_trips_empty_and_binary_payloads() {
    for payload in [Vec::new(), b"\0\xff\n---\nfixture".to_vec()] {
        let sent = request(payload.clone());
        let (response, process) = run_fixture("echo", &sent);
        assert_eq!(
            response,
            Ok(Response {
                request_id: sent.request_id,
                status: Status::Ok,
                payload,
            })
        );
        assert!(process.status.success());
    }
}

#[test]
fn maximum_payload_round_trips_across_process_boundary() {
    let sent = request(vec![0xa5; MAX_PAYLOAD_BYTES]);
    let (response, process) = run_fixture("echo", &sent);
    assert_eq!(
        response,
        Ok(Response {
            request_id: sent.request_id,
            status: Status::Ok,
            payload: sent.payload,
        })
    );
    assert!(process.status.success());
}

#[test]
fn unsupported_version_and_oversized_payload_are_rejected_before_process_io() {
    let sent = request(b"fixture".to_vec());
    assert_rejected_before_process_io("echo", "2", &sent, ExchangeError::UnsupportedVersion.into());

    let oversized = request(vec![0; MAX_PAYLOAD_BYTES + 1]);
    assert_rejected_before_process_io(
        "echo",
        "1",
        &oversized,
        ExchangeError::PayloadTooLarge.into(),
    );
}

#[test]
fn truncated_and_wrong_version_responses_fail_after_child_eof() {
    let sent = request(b"synthetic".to_vec());
    let (truncated, truncated_process) = run_fixture("truncated", &sent);
    assert_eq!(truncated, Err(ExchangeError::TruncatedPayload.into()));
    assert!(truncated_process.status.success());

    let (wrong_version, wrong_version_process) = run_fixture("wrong-version", &sent);
    assert_eq!(wrong_version, Err(ExchangeError::UnsupportedVersion.into()));
    assert!(wrong_version_process.status.success());
}

#[test]
fn nonzero_exit_is_reported_with_a_valid_response() {
    let sent = request(b"failure-status".to_vec());
    let (response, process) = run_fixture("exit-nonzero", &sent);
    assert_eq!(
        response,
        Ok(Response {
            request_id: sent.request_id,
            status: Status::Ok,
            payload: sent.payload,
        })
    );
    assert_eq!(process.status.code(), Some(23));
}

#[test]
fn overflowing_fixture_stdout_is_capped_and_stopped() {
    let sent = request(b"overflow".to_vec());
    let descriptor = descriptor();
    let mut child = start_fixture("overflow");
    let mut stdin = child
        .0
        .as_mut()
        .and_then(|process| process.stdin.take())
        .expect("fixture stdin is piped");
    write_request("1", &descriptor, &sent, &mut stdin).expect("valid request is written");
    drop(stdin);

    let invocation = finish_fixture(child);
    assert!(invocation.stdout_over_limit);
    assert_eq!(invocation.stdout.len(), MAX_FRAME_BYTES + 1);
    assert!(!invocation.status.success());
}

fn observed_end(mode: &str) -> ProcessEnd {
    let (result, process) = run_fixture(mode, &request(b"queue".to_vec()));
    ProcessEnd::Exited {
        exit: process.status,
        response: result.ok().map(|response| response.status),
    }
}

// A fixture aguarda EOF em stdin. Manter o pipe aberto até o pai confirmar a paragem.
fn stop_waiting_fixture(deadline: Option<Instant>) -> ExitStatus {
    let mut guard = start_fixture("echo");
    let child = guard.0.as_mut().unwrap();
    if let Some(deadline) = deadline {
        while Instant::now() < deadline {
            assert!(child.try_wait().unwrap().is_none());
            thread::sleep(Duration::from_millis(2));
        }
    }
    assert!(child.try_wait().unwrap().is_none());
    child.kill().unwrap();
    let status = child.wait().unwrap();
    guard.0.take();
    assert!(!status.success());
    status
}

fn report(id: u64, attempt: u32, end: ProcessEnd) -> ProcessReport<'static> {
    ProcessReport {
        id,
        attempt,
        adapter_id: "fixture-adapter",
        end,
    }
}

#[test]
fn process_exits_require_success_and_a_valid_response_across_reopen() {
    let workspace = TaskWorkspace::create(&std::env::temp_dir(), "queue-exits").unwrap();
    let path = workspace.path().join("queue.tsv");
    let mut queue = Queue::open(&path).unwrap();
    for key in ["ok", "invalid", "nonzero", "missing", "rejected"] {
        queue.submit(key, "fixture-adapter").unwrap();
    }
    let attempts = queue.start_batch(5).unwrap();
    let success = observed_end("echo");
    let ProcessEnd::Exited { exit, .. } = success else {
        unreachable!()
    };
    let ends = [
        success,
        observed_end("truncated"),
        observed_end("exit-nonzero"),
        ProcessEnd::LaunchFailed,
        ProcessEnd::Exited {
            exit,
            response: Some(Status::Rejected),
        },
    ];
    let reports: Vec<_> = attempts
        .into_iter()
        .zip(ends)
        .map(|((id, attempt), end)| report(id, attempt, end))
        .collect();
    queue.record_process_reports(&reports).unwrap();
    drop(queue);
    let reopened = Queue::open(&path).unwrap();
    let states: Vec<_> = reopened.jobs().iter().map(|job| job.state).collect();
    assert_eq!(
        states,
        [
            State::Succeeded,
            State::Failed,
            State::Failed,
            State::Failed,
            State::Failed
        ]
    );
    drop(reopened);
    workspace.finish().unwrap();
}

#[test]
fn confirmed_stop_is_bound_to_attempt_and_does_not_cancel_a_retry() {
    let workspace = TaskWorkspace::create(&std::env::temp_dir(), "queue-stop").unwrap();
    let path = workspace.path().join("queue.tsv");
    let mut queue = Queue::open(&path).unwrap();
    queue
        .submit_batch(&[
            ("cancel", "fixture-adapter"),
            ("timeout", "fixture-adapter"),
            ("waiting", "fixture-adapter"),
        ])
        .unwrap();
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 1), (2, 1)]);
    queue
        .check_process_cancellation(1, 1, "fixture-adapter")
        .unwrap();
    let stopped = ProcessEnd::Cancelled(stop_waiting_fixture(None));
    let timeout = ProcessEnd::Interrupted(stop_waiting_fixture(Some(
        Instant::now() + Duration::from_millis(50),
    )));
    let before = std::fs::read(&path).unwrap();
    assert!(matches!(
        queue.record_process_reports(&[report(1, 1, stopped), report(3, 0, stopped)]),
        Err(QueueError::InvalidTransition { .. })
    ));
    assert_eq!(std::fs::read(&path).unwrap(), before);
    queue
        .record_process_reports(&[report(1, 1, stopped), report(2, 1, timeout)])
        .unwrap();
    drop(queue);
    let mut reopened = Queue::open(&path).unwrap();
    assert_eq!(reopened.get(1).unwrap().state, State::Cancelled);
    assert_eq!(reopened.get(2).unwrap().state, State::Interrupted);
    reopened.requeue(2).unwrap();
    assert_eq!(reopened.start_batch(1).unwrap(), [(2, 2)]);
    let before = std::fs::read(&path).unwrap();
    assert!(matches!(
        reopened.record_process_reports(&[report(2, 1, stopped)]),
        Err(QueueError::StaleAttempt { .. })
    ));
    assert_eq!(std::fs::read(&path).unwrap(), before);
    reopened
        .record_process_reports(&[report(2, 2, observed_end("echo"))])
        .unwrap();
    assert_eq!(reopened.start_next().unwrap(), Some(3));
    drop(reopened);
    workspace.finish().unwrap();
}

fn with_supervisor_loss<T>(
    mode: &str,
    root: &Path,
    on_live: impl FnOnce() -> T,
) -> (T, ProcessCleanup) {
    let mut guard = ChildGuard(Some(
        fixture_command("supervisor_loss.py", mode)
            .current_dir(root)
            .stdin(Stdio::null())
            .stderr(Stdio::inherit())
            .spawn()
            .unwrap(),
    ));
    let deadline = Instant::now() + FIXTURE_TIMEOUT;
    while !root.join("observed").exists() && Instant::now() < deadline {
        if !matches!(guard.0.as_mut().unwrap().try_wait(), Ok(None)) {
            break;
        }
        thread::sleep(Duration::from_millis(10));
    }
    // Adiar as asserções até libertar o observador. Não o terminar enquanto
    // recolhe um filho não cooperante, inclusive em limpeza de emergência.
    let ready = root.join("observed").exists();
    let state = std::panic::catch_unwind(std::panic::AssertUnwindSafe(on_live));
    let release = fs::File::create_new(root.join("release"));
    let observed = finish_before(guard, Duration::from_secs(35));
    drop(release.unwrap());
    assert!(ready);
    assert!(!observed.stdout_over_limit);
    // Este protocolo fechado pertence só à fixture, nunca ao executor.
    let cleanup = match (mode, observed.status.code(), observed.stdout.as_slice()) {
        ("observe", Some(0), b"empty-v1\n") => ProcessCleanup::ConfirmedEmpty,
        ("witness", Some(0), b"observed-pair-v1\n") => ProcessCleanup::ConfirmedEmpty,
        ("observation-failure" | "witness-failure", Some(3), b"") => ProcessCleanup::Unconfirmed,
        _ => panic!("unexpected supervision fixture result"),
    };
    let state = state.unwrap_or_else(|panic| std::panic::resume_unwind(panic));
    (state, cleanup)
}

#[test]
fn reopening_does_not_prove_cleanup_after_supervisor_loss() {
    for mode in ["observe", "observation-failure"] {
        let queue_dir = TaskWorkspace::create(&std::env::temp_dir(), "recovery").unwrap();
        let path = queue_dir.path().join("queue.tsv");
        let mut queue = Queue::open(&path).unwrap();
        queue.submit("first", "fixture-adapter").unwrap();
        assert_eq!(queue.start_batch(1).unwrap(), [(1, 1)]);
        let tree = TaskWorkspace::create(&std::env::temp_dir(), "tree").unwrap();
        let root = tree.path().to_path_buf();
        let (pending, cleanup) = with_supervisor_loss(mode, &root, || {
            drop(queue);
            let mut queue = Queue::open(&path)?;
            let attempt = queue.interrupted_attempt(1, 1, "fixture-adapter")?;
            let before = fs::read(&path)?;
            let active = queue.requeue_observed(&[(&attempt, ProcessCleanup::ProcessesRemaining)]);
            Ok::<_, QueueError>((queue, attempt, before, active))
        });
        let (mut queue, attempt, before, active) = pending.unwrap();
        assert!(matches!(active, Err(RecoveryError::ProcessesRemaining)));
        assert_eq!(fs::read(&path).unwrap(), before);
        let result = queue.requeue_observed(&[(&attempt, cleanup)]);
        if mode == "observe" {
            result.unwrap();
            assert_eq!(queue.start_batch(1).unwrap(), [(1, 2)]);
        } else {
            assert!(matches!(result, Err(RecoveryError::CleanupUnconfirmed)));
            assert_eq!(queue.start_next().unwrap(), None);
            assert_eq!(fs::read(&path).unwrap(), before);
        }
        drop(queue);
        let reopened = Queue::open(&path).unwrap();
        let job = reopened.get(1).unwrap();
        assert_eq!(job.state, State::Interrupted);
        assert_eq!(job.attempts, if mode == "observe" { 2 } else { 1 });
        drop(reopened);
        // Mesmo em falha de observação a fixture só devolve 3 após a limpeza
        // de emergência. A fila não interpreta essa limpeza como confirmação.
        tree.finish().unwrap();
        assert!(!root.try_exists().unwrap());
        queue_dir.finish().unwrap();
    }
}

fn supervisor_plan() -> OutputPlan {
    OutputPlan::new(
        &[
            "leader.pid",
            "worker.pid",
            "entered",
            "ready",
            "supervised",
            "observed",
            "release",
        ],
        Quota {
            max_files: 7,
            max_entries: 9,
            max_total_bytes: 20,
        },
    )
    .unwrap()
}

#[test]
fn failed_reopening_does_not_remove_a_live_tree_workspace() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "guard").unwrap();
    let path = owner.path().join("queue.tsv");
    let mut queue = Queue::open(&path).unwrap();
    queue.submit("first", "fixture-adapter").unwrap();
    let expected = queue.get(1).unwrap().clone();
    let area = queue
        .start_guarded(&expected, owner.path(), supervisor_plan())
        .unwrap();
    let before = fs::read(&path).unwrap();
    let root = area.path().to_owned();
    // O primeiro escritor conserva o lock. Simular o abandono da guarda ao
    // falhar uma reabertura enquanto o observador ainda espera autorização.
    let ((locked, preserved), stopped) = with_supervisor_loss("observe", &root, || {
        let locked = matches!(Queue::open(&path), Err(QueueError::Locked));
        drop(area);
        (
            locked,
            root.join("worker.pid").is_file() && root.join("observed").is_file(),
        )
    });
    assert!(locked && preserved);
    assert_eq!(stopped, ProcessCleanup::ConfirmedEmpty);
    assert_eq!(fs::read(&path).unwrap(), before);
    drop(queue);
    let mut queue = Queue::open(&path).unwrap();
    let job = queue.get(1).unwrap();
    assert_eq!((job.state, job.attempts), (State::Interrupted, 1));
    assert_eq!(queue.start_next().unwrap(), None);
    drop(queue);
    assert!(root.join("worker.pid").is_file());
    owner.finish().unwrap();
    assert!(!root.try_exists().unwrap());
}

#[test]
fn retry_waits_for_both_real_process_exit_and_declared_workspace_removal() {
    for (mode, extra) in [
        ("observe", false),
        ("observation-failure", false),
        ("observe", true),
    ] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "guard").unwrap();
        let path = owner.path().join("queue.tsv");
        let mut queue = Queue::open(&path).unwrap();
        queue.submit("first", "fixture-adapter").unwrap();
        let expected = queue.get(1).unwrap().clone();
        let mut area = queue
            .start_guarded(&expected, owner.path(), supervisor_plan())
            .unwrap();
        let root = area.path().to_owned();
        if extra {
            fs::write(root.join("unknown"), b"x").unwrap();
        }
        let (pending, stopped) = with_supervisor_loss(mode, &root, || {
            drop(queue);
            let queue = Queue::open(&path)?;
            let before = fs::read(&path).map_err(QueueError::from)?;
            let mut pending = area.recovery(&queue)?;
            let active = pending.release(ProcessCleanup::ProcessesRemaining);
            Ok::<_, ReleaseError>((queue, pending, before, active))
        });
        let (mut queue, mut recovery, before, active) = pending.unwrap();
        assert!(matches!(
            active,
            Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
        ));
        assert_eq!(fs::read(&path).unwrap(), before);
        let result = recovery.release(stopped);
        let retry = mode == "observe" && !extra;
        if retry {
            let receipt = result.unwrap();
            assert!(!root.try_exists().unwrap());
            assert_eq!(fs::read(&path).unwrap(), before);
            queue.requeue_released(&[&receipt]).unwrap();
            assert_eq!(queue.start_batch(1).unwrap(), [(1, 2)]);
        } else {
            if extra {
                assert!(matches!(
                    result,
                    Err(ReleaseError::Workspace(WorkspaceError::ForbiddenEntry))
                ));
                assert_eq!(fs::read(root.join("unknown")).unwrap(), b"x");
            } else {
                assert!(matches!(
                    result,
                    Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
                ));
            }
            assert!(root.join("worker.pid").is_file());
            assert_eq!(queue.start_next().unwrap(), None);
            assert_eq!(fs::read(&path).unwrap(), before);
        }
        drop(area);
        drop(queue);
        let reopened = Queue::open(&path).unwrap();
        let job = reopened.get(1).unwrap();
        assert_eq!(job.state, State::Interrupted);
        assert_eq!(job.attempts, if retry { 2 } else { 1 });
        drop(reopened);
        // A fixture só devolve 3 após a recolha de emergência. O dono exterior
        // dos descartáveis de teste não emite confirmação para a fila.
        owner.finish().unwrap();
        assert!(!root.try_exists().unwrap());
    }
}

#[test]
fn external_custody_survives_supervisor_death_without_exposing_the_output_directory() {
    for mode in ["observe", "observation-failure"] {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "custody").unwrap();
        let tree = TaskWorkspace::create(&std::env::temp_dir(), "tree").unwrap();
        let areas = root.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let path = root.path().join("queue.tsv");
        let mut queue = Queue::open(&path).unwrap();
        queue.submit("first", "fixture-adapter").unwrap();
        let job = queue.get(1).unwrap().clone();
        let plan = OutputPlan::new(
            &["out/item"],
            Quota {
                max_files: 1,
                max_total_bytes: 3,
                max_entries: 3,
            },
        )
        .unwrap();
        let mut owner = queue.start_custodied(&job, &areas, plan).unwrap();
        owner.write_output(&queue, "out/item", b"abc").unwrap();
        let output = fs::read_dir(&areas)
            .unwrap()
            .next()
            .unwrap()
            .unwrap()
            .path()
            .join("out/item");
        // O observador de teste conserva a guarda. O processo recebe apenas
        // a sua própria pasta de controlo, sem o caminho das saídas.
        let (state, cleanup) = with_supervisor_loss(mode, tree.path(), || {
            drop(queue);
            let queue = Queue::open(&path)?;
            let before = fs::read(&path).map_err(QueueError::from)?;
            let held = owner
                .recovery(&queue)?
                .release(ProcessCleanup::ProcessesRemaining);
            let intact = fs::read(&output).map_err(QueueError::from)?;
            let pending = owner.recovery(&queue)?;
            Ok::<_, ReleaseError>((queue, before, held, intact, pending))
        });
        let (mut queue, before, held, intact, pending) = state.unwrap();
        assert!(matches!(
            held,
            Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
        ));
        assert_eq!(intact, b"abc");
        assert_eq!(fs::read(&path).unwrap(), before);
        let receipt = pending.release(cleanup);
        if mode == "observe" {
            let proof = receipt.unwrap();
            assert!(fs::read_dir(&areas).unwrap().next().is_none());
            queue.requeue_released(&[&proof]).unwrap();
            assert_eq!(queue.start_batch(1).unwrap(), [(1, 2)]);
        } else {
            assert!(matches!(
                receipt,
                Err(ReleaseError::Observation(RecoveryError::CleanupUnconfirmed))
            ));
            assert_eq!(fs::read(&output).unwrap(), b"abc");
            assert_eq!(queue.start_next().unwrap(), None);
            assert_eq!(fs::read(&path).unwrap(), before);
        }
        drop(owner);
        drop(queue);
        let reopened = Queue::open(&path).unwrap();
        let job = reopened.get(1).unwrap();
        assert_eq!(job.state, State::Interrupted);
        assert_eq!(job.attempts, if mode == "observe" { 2 } else { 1 });
        drop(reopened);
        tree.finish().unwrap();
        root.finish().unwrap();
    }
}

// A fixture de eco não cria descendentes. Conservar o handle original
// para cada nova observação, inclusive depois de uma reabertura.
fn observe_echo(child: &mut Child) -> ProcessCleanup {
    match child.try_wait() {
        Ok(Some(_)) => ProcessCleanup::ConfirmedEmpty,
        Ok(None) => ProcessCleanup::ProcessesRemaining,
        Err(_) => ProcessCleanup::Unconfirmed,
    }
}

#[test]
fn live_second_child_blocks_disposal_of_both_custodied_areas() {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "batch-tree").unwrap();
    let path = root.path().join("queue.tsv");
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::open(&path).unwrap();
    queue
        .submit_batch(&[("a", "fixture-adapter"), ("b", "fixture-adapter")])
        .unwrap();
    let mut launch = |id| {
        let job = queue.get(id).unwrap().clone();
        let quota = Quota {
            max_files: 1,
            max_total_bytes: 8,
            max_entries: 2,
        };
        let plan = OutputPlan::new(&["output"], quota).unwrap();
        let mut owner = queue.start_custodied(&job, &areas, plan).unwrap();
        owner
            .write_output(&queue, "output", &job.id.to_le_bytes())
            .unwrap();
        (owner, start_fixture("echo"))
    };
    let (mut first, mut a) = launch(1);
    let (mut second, mut b) = launch(2);
    drop(queue);
    let mut queue = Queue::open(&path).unwrap();
    let before = fs::read(&path).unwrap();
    let left = a.0.as_mut().unwrap();
    let right = b.0.as_mut().unwrap();
    let pending = [
        first.recovery(&queue).unwrap(),
        second.recovery(&queue).unwrap(),
    ];
    assert_eq!(observe_echo(left), ProcessCleanup::ProcessesRemaining);
    left.kill().unwrap();
    assert!(!left.wait().unwrap().success());
    let [one, two] = pending;
    let batch = vec![(one, observe_echo(left)), (two, observe_echo(right))];
    assert!(matches!(
        queue.recover_custodied(batch),
        Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
    ));
    assert_eq!(fs::read(&path).unwrap(), before);
    let mut outputs: Vec<_> = fs::read_dir(&areas)
        .unwrap()
        .map(|e| fs::read(e.unwrap().path().join("output")).unwrap())
        .collect();
    outputs.sort();
    assert_eq!(outputs, [1u64.to_le_bytes(), 2u64.to_le_bytes()]);
    let one = first.recovery(&queue).unwrap();
    let two = second.recovery(&queue).unwrap();
    assert_eq!(observe_echo(right), ProcessCleanup::ProcessesRemaining);
    right.kill().unwrap();
    assert!(!right.wait().unwrap().success());
    queue
        .recover_custodied(vec![(two, observe_echo(right)), (one, observe_echo(left))])
        .unwrap();
    assert!(fs::read_dir(areas).unwrap().next().is_none());
    assert_eq!(queue.start_batch(2).unwrap(), [(1, 2), (2, 2)]);
}

#[test]
fn interrupted_publication_requires_a_new_observation_of_the_retained_child() {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "renew").unwrap();
    let path = root.path().join("queue.tsv");
    let mut queue = Queue::open(&path).unwrap();
    queue.submit("first", "fixture-adapter").unwrap();
    let job = queue.get(1).unwrap().clone();
    let plan = OutputPlan::new(
        &["partial"],
        Quota {
            max_files: 1,
            max_total_bytes: 1,
            max_entries: 2,
        },
    )
    .unwrap();
    let mut owner = queue.start_custodied(&job, root.path(), plan).unwrap();
    let mut guard = start_fixture("echo");
    let child = guard.0.as_mut().unwrap();
    owner.write_output(&queue, "partial", b"x").unwrap();
    drop(queue);
    let queue = Queue::open(&path).unwrap();
    let pending = owner.recovery(&queue).unwrap();
    assert!(child.try_wait().unwrap().is_none());
    child.kill().unwrap();
    let status = child.wait().unwrap();
    assert!(!status.success());
    // Esta fixture fixa não cria filhos. O handle continua sob custódia.
    let receipt = pending.release(ProcessCleanup::ConfirmedEmpty).unwrap();
    drop(queue);

    let mut reopened = Queue::open(&path).unwrap();
    assert!(matches!(
        reopened.requeue_released(&[&receipt]),
        Err(RecoveryError::DifferentOpening)
    ));
    let pending = owner.recovery(&reopened).unwrap();
    let observed = match child.try_wait() {
        Ok(Some(again)) if again == status => ProcessCleanup::ConfirmedEmpty,
        Ok(None) => ProcessCleanup::ProcessesRemaining,
        _ => ProcessCleanup::Unconfirmed,
    };
    let renewed = pending.release(observed).unwrap();
    reopened.requeue_released(&[&renewed]).unwrap();
    assert_eq!(reopened.start_batch(1).unwrap(), [(1, 2)]);
    drop(reopened);
    guard.0.take();
    root.finish().unwrap();
}

#[test]
fn partial_output_survives_while_the_process_tree_is_alive_and_never_grants_a_retry() {
    let root = TaskWorkspace::create(&std::env::temp_dir(), "partial").unwrap();
    let tree = TaskWorkspace::create(&std::env::temp_dir(), "observer").unwrap();
    let path = root.path().join("queue.tsv");
    let areas = root.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let mut queue = Queue::open(&path).unwrap();
    queue.submit("first", "fixture-adapter").unwrap();
    let job = queue.get(1).unwrap().clone();
    let plan = OutputPlan::new(
        &["partial"],
        Quota {
            max_files: 1,
            max_total_bytes: 2,
            max_entries: 2,
        },
    )
    .unwrap();
    let mut owner = queue.start_custodied(&job, &areas, plan).unwrap();
    let area = fs::read_dir(&areas)
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .path();
    let (observations, cleanup) = with_supervisor_loss("observe", tree.path(), || {
        let mut writer = owner.begin_output(&queue, "partial", 2)?;
        writer.append(&queue, b"a")?;
        drop(queue);
        let queue = Queue::open(&path)?;
        let interrupted = writer.append(&queue, b"b");
        drop(writer);
        let blocked = owner.finish(ProcessCleanup::ProcessesRemaining);
        let preserved = fs::read(area.join("partial")).map_err(QueueError::from)?;
        Ok::<_, ReleaseError>((queue, interrupted, blocked, preserved))
    });
    let (mut queue, interrupted, blocked, preserved) = observations.unwrap();
    assert!(matches!(
        interrupted,
        Err(ReleaseError::Observation(RecoveryError::DifferentOpening))
    ));
    assert!(matches!(
        blocked,
        Err(ReleaseError::Observation(RecoveryError::ProcessesRemaining))
    ));
    assert_eq!(preserved, b"a");
    let before = fs::read(&path).unwrap();
    assert!(matches!(
        owner.recovery(&queue),
        Err(ReleaseError::Workspace(WorkspaceError::WriteUnconfirmed))
    ));
    owner.finish(cleanup).unwrap();
    assert!(!area.try_exists().unwrap());
    assert_eq!(queue.start_next().unwrap(), None);
    assert_eq!(fs::read(&path).unwrap(), before);
    let job = queue.get(1).unwrap();
    assert_eq!((job.state, job.attempts), (State::Interrupted, 1));
    drop(queue);
    tree.finish().unwrap();
    root.finish().unwrap();
}
