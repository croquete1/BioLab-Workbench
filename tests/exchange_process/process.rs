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
