use biolab_core::adapter::{parse_descriptor, AdapterDescriptor, Version};
use biolab_core::exchange::{
    ExchangeError, Request, Response, Status, MAX_FRAME_BYTES, MAX_PAYLOAD_BYTES,
};
use biolab_core::exchange_io::{read_response, write_request, TransportError};
use std::io::{self, Cursor, Read, Write};
use std::process::{Child, ChildStdin, Command, ExitStatus, Stdio};
use std::thread;
use std::time::{Duration, Instant};

const FIXTURE_TIMEOUT: Duration = Duration::from_secs(10);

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

fn start_fixture(mode: &str) -> ChildGuard {
    let fixture = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join("adapter-process.py");
    let mut command = Command::new("python");
    command
        .env_clear()
        .env("PATH", std::env::var_os("PATH").unwrap_or_default())
        .arg("-I")
        .arg(fixture)
        .arg(mode)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    for name in ["SystemRoot", "WINDIR"] {
        if let Some(value) = std::env::var_os(name) {
            command.env(name, value);
        }
    }
    let child = command.spawn().expect("Python fixture process starts");
    ChildGuard(Some(child))
}

fn finish_fixture(mut guard: ChildGuard) -> Invocation {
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
    let deadline = Instant::now() + FIXTURE_TIMEOUT;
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
