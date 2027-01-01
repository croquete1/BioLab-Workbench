//! Dono descartável do ensaio de integração. Apenas o controlador local abre
//! estes pipes, sem parâmetros de comando, dados ou nomes vindos do eco.
#![forbid(unsafe_code)]

use biolab_core::queue::scratch::{
    echo::{DeliveryChoice, EchoAttempt, EchoContract, EchoQueue, SHARED_QUEUE_SLOTS},
    review_reopening, Publication, ScratchError, MAX_PUBLICATION_BYTES, MAX_SLOTS, SLOT_BYTES,
};
use biolab_core::queue::{ProcessCleanup, RecoveryError, State};
use biolab_core::recovery::AttemptId;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitCode, Stdio};
use std::time::{Duration, Instant};

const DESCRIPTOR: &[u8] = include_bytes!("../tests/fixtures/adapter-bounded-v1.tsv");
const REFUSED: u8 = 24;
const UNCONFIRMED: u8 = 26;
const WITNESS_LOST: u8 = 28;
const CONTROLLER_LOST: u8 = 29;
#[cfg(any(windows, target_os = "linux"))]
const VOLUME_REFUSED: u8 = 30;
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn require(ok: bool) -> io::Result<()> {
    ok.then_some(())
        .ok_or_else(|| io::Error::other("observação incompleta"))
}

// O controlador resolve o CPython efetivo e transmite um PATH privado com
// uma única pasta. Não procurar programas na pasta descartável do ensaio.
fn python() -> io::Result<PathBuf> {
    let path = std::env::var_os("PATH").ok_or_else(|| io::Error::other("sem interpretador"))?;
    let mut dirs = std::env::split_paths(&path);
    let base = dirs.next().ok_or_else(|| io::Error::other("sem pasta"))?;
    require(base.is_absolute() && dirs.next().is_none())?;
    let binary = base.join(if cfg!(windows) {
        "python.exe"
    } else {
        "python3"
    });
    require(binary.is_file())?;
    Ok(binary)
}

#[cfg(windows)]
mod meter {
    use biolab_core::queue::scratch::{allocation::Allocation, MAX_SLOTS};
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/observe_meter.rs"
    ));

    pub(super) fn check(root: &Path) -> io::Result<()> {
        super::require(observe(root, &super::python()?, "volume-member")? == b"BLV1")
    }

    pub(super) fn sample(root: &Path) -> io::Result<Vec<Allocation>> {
        decode(&observe(root, &super::python()?, "volume-measure")?)
    }
}

fn bounded<T: Send + 'static>(
    deadline: Instant,
    read: impl FnOnce() -> io::Result<T> + Send + 'static,
) -> Result<T> {
    let (writer, reader) = std::sync::mpsc::sync_channel(1);
    let thread = std::thread::Builder::new().spawn(move || {
        let _ = writer.send(read());
    })?;
    let value = reader.recv_timeout(deadline.saturating_duration_since(Instant::now()))?;
    thread
        .join()
        .map_err(|_| io::Error::other("canal perdido"))?;
    require(Instant::now() < deadline)?;
    Ok(value?)
}

fn byte() -> io::Result<u8> {
    let mut raw = [0];
    io::stdin().read_exact(&mut raw)?;
    Ok(raw[0])
}

fn notify(raw: &[u8]) -> io::Result<()> {
    let mut out = io::stdout().lock();
    out.write_all(raw)?;
    out.flush()
}

struct Witness(Child);

impl Witness {
    fn launch(root: &Path) -> io::Result<Self> {
        let script = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/echo_probe.py");
        let mut command = Command::new(python()?);
        command.env_clear().args(["-I", "-S", "-B"]).arg(script);
        #[cfg(windows)]
        for key in ["WINDIR", "SystemRoot"] {
            command.env(
                key,
                std::env::var_os(key).ok_or_else(|| io::Error::other("sem sistema"))?,
            );
        }
        let child = command
            .arg("deliver-integrated")
            .current_dir(root.join("delivery"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()?;
        Ok(Self(child))
    }
}

impl Drop for Witness {
    fn drop(&mut self) {
        // Em erro dar primeiro à testemunha a oportunidade de tratar o EOF.
        drop(self.0.stdin.take());
        let end = Instant::now() + Duration::from_secs(4);
        while let Ok(None) = self.0.try_wait() {
            if Instant::now() >= end {
                let _ = self.0.kill();
                break;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        let _ = self.0.wait();
    }
}

fn deliver(
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
    root: &Path,
    refusal: &mut u8,
) -> Result<u8> {
    let deadline = Instant::now() + Duration::from_secs(queue.descriptor().requirements.timeout_s);
    *refusal = 44;
    let mut owner = Witness::launch(root)?;
    let id = owner.0.id();
    *refusal = 45;
    let (request, mut delivery, signal) = queue.issue_delivery(attempt, &mut owner.0)?;
    *refusal = 46;
    let message = queue.delivery_message(&request)?;
    let mut input = queue.take_delivery_input(attempt, &mut delivery, &signal, &message)?;
    *refusal = 47;
    let handshake = bounded(deadline, move || {
        input.write_all(&message)?;
        input.flush()?;
        Ok((signal.read_ready()?, input))
    });
    let (mut signal, mut input) = match handshake {
        Ok(pair) => pair,
        Err(error) => {
            drop(delivery);
            // A testemunha pode fechar o canal antes de o SO publicar a saída.
            // Só observar a saída original e nunca prolongar o prazo da entrega.
            if cfg!(windows) && std::env::var_os("BIOLAB_TEST_ECHO_NTFS").is_some() {
                let end = deadline.min(Instant::now() + Duration::from_millis(100));
                while Instant::now() < end {
                    match owner.0.try_wait() {
                        Ok(Some(status)) => {
                            if let Some(code @ 51..=63) = status.code() {
                                *refusal = code as u8;
                            }
                            break;
                        }
                        Ok(None) => std::thread::sleep(Duration::from_millis(1)),
                        Err(_) => break,
                    }
                }
            }
            return Err(error);
        }
    };
    *refusal = 48;
    notify(b"READY")?;
    notify(&id.to_be_bytes())?;
    *refusal = REFUSED;
    let decision = bounded(deadline, || io::stdin().lock().bytes().next().transpose())?;
    let choice = match decision {
        Some(b'G') => DeliveryChoice::Continue,
        Some(b'C') => DeliveryChoice::Cancel,
        None => {
            drop(input);
            drop(delivery);
            let status = loop {
                require(Instant::now() < deadline)?;
                if let Some(status) = owner.0.try_wait()? {
                    break status;
                }
                std::thread::sleep(Duration::from_millis(5));
            };
            // Só o EOF anterior à decisão e a recolha da testemunha
            // original permitem identificar esta perda. Nunca publicar.
            require(status.code() == Some(27) && queue.delivery_report(&[attempt]).is_err())?;
            return Ok(CONTROLLER_LOST);
        }
        Some(b'K') => {
            // O corte atinge o Child original, com a entrada ainda aberta.
            // Nenhum identificador fornecido pelo controlador seleciona um alvo.
            drop(delivery);
            owner.0.kill()?;
            let status = owner.0.wait()?;
            #[cfg(windows)]
            require(status.code() == Some(1))?;
            #[cfg(target_os = "linux")]
            require(std::os::unix::process::ExitStatusExt::signal(&status) == Some(9))?;
            drop(input);
            require(queue.delivery_report(&[attempt]).is_err())?;
            require(queue.reserved_bytes() == SHARED_QUEUE_SLOTS * SLOT_BYTES)?;
            notify(b"LOST")?;
            require(bounded(deadline, byte)? == b'X')?;
            return Ok(WITNESS_LOST);
        }
        _ => return Ok(REFUSED),
    };
    let control = queue.decide_delivery(attempt, &mut delivery, &mut signal, choice)?;
    input.write_all(&control)?;
    drop(input);
    let result = bounded(deadline, move || signal.read_delivery())?;
    while delivery.exit_status()?.is_none() {
        require(Instant::now() < deadline)?;
        std::thread::sleep(Duration::from_millis(5));
    }
    // A resposta e o recibo vieram pelos canais originais. A observação
    // exterior é obrigatória em separado, antes da publicação terminal.
    notify(b"EXIT")?;
    let proof = bounded(deadline, || {
        let mut data = Vec::new();
        io::stdin().take(2).read_to_end(&mut data)?;
        Ok(data)
    })?;
    if proof != b"E" {
        let refused =
            queue.complete_delivery(attempt, ProcessCleanup::Unconfirmed, delivery, result);
        require(matches!(
            refused,
            Err(ScratchError::Observation(RecoveryError::CleanupUnconfirmed))
        ))?;
        require(attempt.awaiting_tree() && queue.delivery_report(&[attempt]).is_err())?;
        return Ok(UNCONFIRMED);
    }
    let receipt =
        queue.complete_delivery(attempt, ProcessCleanup::ConfirmedEmpty, delivery, result)?;
    let expected = match choice {
        DeliveryChoice::Continue => State::Succeeded,
        DeliveryChoice::Cancel => State::Cancelled,
    };
    require(receipt.state == expected && receipt.request_id == 1)?;
    require(queue.reserved_bytes() == (SHARED_QUEUE_SLOTS - 1) * SLOT_BYTES)?;
    let report = queue.delivery_report(&[attempt])?.to_json();
    notify(report.as_bytes())?;
    Ok(0)
}

fn reopen(path: &Path, root: &Path, contract: &EchoContract, deadline: Instant) -> Result<u8> {
    let expected = bounded(deadline, || {
        let mut data = Vec::new();
        io::stdin()
            .take((MAX_PUBLICATION_BYTES + 1) as u64)
            .read_to_end(&mut data)?;
        Ok(data)
    })?;
    let review = review_reopening(path, root)?;
    review.require_publication(&expected)?;
    let publication = review.publication();
    let before = publication.summary;
    require(before.shared && before.echo && before.publication == Publication::Settled)?;
    require(before.job_count == MAX_SLOTS && before.total_attempts == SHARED_QUEUE_SLOTS as u64)?;
    require(before.queued == 1 && before.running >= SHARED_QUEUE_SLOTS - 1)?;
    require(publication.local.is_some_and(|site| {
        site.compiled_artifact_match == Some(true)
            && !site.slots_have_entries
            && site.delivery_has_entries == Some(false)
    }))?;
    let mut queue = EchoQueue::open_reviewed(review, contract)?;
    require(
        queue
            .jobs()
            .iter()
            .filter(|job| job.state == State::Interrupted)
            .count()
            == before.running,
    )?;
    require(
        queue.jobs()[SHARED_QUEUE_SLOTS].state == State::Queued && queue.reserved_bytes() == 0,
    )?;
    let pending = queue.review(AttemptId {
        job_id: 2,
        attempt: 1,
    })?;
    // Mesmo com árvore vazia, esta nova abertura não observou as tentativas.
    require(matches!(
        queue.retry(&[(&pending, ProcessCleanup::ConfirmedEmpty)]),
        Err(ScratchError::Observation(RecoveryError::CleanupUnconfirmed))
    ))?;
    notify(b"REVIEWED")?;
    Ok(0)
}

fn run(refusal: &mut u8) -> Result<u8> {
    require(std::env::args_os().len() == 1 && cfg!(any(windows, target_os = "linux")))?;
    let deadline = Instant::now() + Duration::from_secs(10);
    let role = bounded(deadline, byte)?;
    require(matches!(role, b'S' | b'R'))?;
    let state = Path::new("state");
    let root = std::env::current_dir()?.join("shared");
    #[cfg(target_os = "linux")]
    let root = if std::env::var_os("BIOLAB_TEST_ECHO_TMPFS").is_some() {
        require(std::env::var("BIOLAB_TEST_ECHO_TMPFS")? == "2097152")?;
        PathBuf::from("/scratch/shared")
    } else {
        root
    };
    #[cfg(windows)]
    let root = match std::env::var_os("BIOLAB_TEST_ECHO_NTFS") {
        None => root,
        Some(letter) => {
            let letter = letter
                .into_string()
                .map_err(|_| io::Error::other("volume inválido"))?;
            require(letter.len() == 1 && letter.as_bytes()[0].is_ascii_uppercase())?;
            PathBuf::from(format!(r"{letter}:\BioLab-F02\shared"))
        }
    };
    let contract = EchoContract::parse("1", DESCRIPTOR, DESCRIPTOR)?;
    #[cfg(windows)]
    let contract = {
        if meter::check(&root).is_err() {
            return Ok(VOLUME_REFUSED);
        }
        contract.with_windows_meter(meter::sample)
    };
    // Um nome abstrato local para todos os donos integrados no mesmo
    // namespace Linux, mesmo em volumes distintos. Sem envio nem leitura.
    // A reserva acompanha o dono, nunca o trabalhador.
    #[cfg(target_os = "linux")]
    let _admission = {
        use std::os::linux::net::SocketAddrExt;
        use std::os::unix::net::{SocketAddr, UnixDatagram};
        let address = SocketAddr::from_abstract_name(b"biolab.f02.guarded-echo.v1")?;
        match UnixDatagram::bind_addr(&address) {
            Ok(lease) => lease,
            Err(error) if error.kind() == io::ErrorKind::AddrInUse => return Ok(VOLUME_REFUSED),
            Err(error) => return Err(error.into()),
        }
    };
    if role == b'R' {
        return reopen(state, &root, &contract, deadline);
    }
    *refusal = 41;
    let mut queue = EchoQueue::create_shared(state, &root, &contract)?;
    let keys = (1..=MAX_SLOTS)
        .map(|id| format!("integrated-{id}"))
        .collect::<Vec<_>>();
    *refusal = 42;
    let ids = queue.submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())?;
    *refusal = 43;
    let mut attempts = queue
        .start(&ids[..SHARED_QUEUE_SLOTS])
        .inspect_err(|error| {
            use biolab_core::{queue::QueueError, workspace::WorkspaceError};
            // Só o dono classifica a reserva. Não ampliar os códigos aceites do filho.
            *refusal = match error {
                ScratchError::Storage(WorkspaceError::QuotaExceeded) => 71,
                ScratchError::Queue(QueueError::PublicationCapacity) => 72,
                ScratchError::Queue(_) => 73,
                ScratchError::Storage(WorkspaceError::Io(e))
                    if e.kind() == io::ErrorKind::StorageFull =>
                {
                    74
                }
                ScratchError::Storage(_) => 75,
                ScratchError::AllocationUnconfirmed => 76,
                _ => 43,
            };
        })?;
    require(queue.reserved_bytes() == SHARED_QUEUE_SLOTS * SLOT_BYTES)?;
    deliver(&mut queue, &mut attempts[0], &root, refusal)
}

fn main() -> ExitCode {
    // Só a prova NTFS distingue falhas anteriores a READY. A reabertura,
    // a recusa de volume e a entrega iniciada mantêm os códigos originais.
    let mut refusal = REFUSED;
    let result = run(&mut refusal);
    if !cfg!(windows) || std::env::var_os("BIOLAB_TEST_ECHO_NTFS").is_none() {
        refusal = REFUSED;
    }
    ExitCode::from(result.unwrap_or(refusal))
}
