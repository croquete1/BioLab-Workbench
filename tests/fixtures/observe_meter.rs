// Só sondas locais de atributos e pertença. Nunca aceitar um programa do trabalhador.
use std::io::{self, Read};
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const HEADER: &[u8] = b"BLQ1";
const ROW: usize = 4 + 8 + 8;
const LIMIT: usize = HEADER.len() + 1 + MAX_SLOTS * ROW;

fn invalid() -> io::Error {
    io::Error::other("medição das reservas indisponível")
}

pub(super) fn decode(data: &[u8]) -> io::Result<Vec<Allocation>> {
    let (&count, entries) = data
        .strip_prefix(HEADER)
        .and_then(|b| b.split_first())
        .ok_or_else(invalid)?;
    let count = usize::from(count);
    if !(1..=MAX_SLOTS).contains(&count) || entries.len() != count * ROW {
        return Err(invalid());
    }
    entries
        .as_chunks::<ROW>()
        .0
        .iter()
        .map(|row| {
            let volume = u32::from_be_bytes(row[..4].try_into().map_err(|_| invalid())?);
            Ok(Allocation {
                volume: u64::from(volume),
                index: u64::from_be_bytes(row[4..12].try_into().map_err(|_| invalid())?),
                bytes: u64::from_be_bytes(row[12..].try_into().map_err(|_| invalid())?),
            })
        })
        .collect()
}

fn observe(root: &Path, python: &Path, mode: &'static str) -> io::Result<Vec<u8>> {
    if !matches!(mode, "measure" | "volume-measure" | "volume-member") {
        return Err(invalid());
    }
    let fixture = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/observe_slots.py");
    let mut command = Command::new(python);
    command
        .args(["-I", "-S", "-B"])
        .arg(fixture)
        .arg(mode)
        .current_dir(root)
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    for name in ["SystemRoot", "WINDIR", "PATH"] {
        command.env(name, std::env::var_os(name).ok_or_else(invalid)?);
    }
    let deadline = Instant::now() + Duration::from_secs(5);
    let mut child = command.spawn()?;
    // A resposta inteira cabe num único pipe. Só a ler depois de confirmar
    // a saída. Um emissor bloqueado por excesso é terminado pelo prazo.
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success() && Instant::now() < deadline => break,
            Ok(Some(_)) => return Err(invalid()),
            Ok(None) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(5)),
            _ => {
                let _ = child.kill();
                child.wait()?;
                return Err(invalid());
            }
        }
    }
    let mut data = Vec::new();
    child
        .stdout
        .take()
        .ok_or_else(invalid)?
        .take((LIMIT + 1) as u64)
        .read_to_end(&mut data)?;
    Ok(data)
}
