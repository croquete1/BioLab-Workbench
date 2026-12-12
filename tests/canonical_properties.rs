//! Propriedades de forma canónica com mutações determinísticas (sem dependências).
//!
//! Para cada parser, qualquer entrada aceite tem de ser exatamente a forma canónica do
//! resultado (depois de normalizar apenas o que o contrato admite: CRLF e LF final
//! opcional). Uma entrada recusada nunca pode provocar pânico. As mutações são geradas
//! por um xorshift com semente fixa, para o CI ser reprodutível.

use biolab_core::adapter::{parse_descriptor, AdapterDescriptor};
use biolab_core::comparison::{compare_document, describe_document, describe_pair};
use biolab_core::exchange::{
    encode_request, encode_response, parse_request, parse_response, Response, Status,
};
use biolab_core::manifest::{count_manifest, parse_manifest};
use biolab_core::queue::{self, Queue, State, HEADER};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

const ITERATIONS: usize = 20_000;
const ALPHABET: &[u8] = b"\t\n\r-.0123456789abcdefxyz\xff ";

const DESCRIPTOR: &str = "adapter_id\tfixture-adapter\nadapter_version\t1.2.3\nbackend\tcpu\ncpu_threads\t1\nmemory_mib\t64\nvram_mib\t0\ndisk_mib\t0\ntimeout_s\t10\nnetwork\tnone\nartifact_sha256\tabcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789\n";
const DIGEST_A: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";
const DIGEST_B: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

struct Mutator(u64);

impl Mutator {
    fn next(&mut self) -> usize {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0 as usize
    }

    /// Uma a quatro operações: substituir, inserir, remover ou truncar um byte.
    fn mutate(&mut self, base: &[u8]) -> Vec<u8> {
        let mut bytes = base.to_vec();
        for _ in 0..self.next() % 4 + 1 {
            let byte = ALPHABET[self.next() % ALPHABET.len()];
            match self.next() % 4 {
                0 if !bytes.is_empty() => {
                    let at = self.next() % bytes.len();
                    bytes[at] = byte;
                }
                1 => {
                    let at = self.next() % (bytes.len() + 1);
                    bytes.insert(at, byte);
                }
                2 if !bytes.is_empty() => {
                    let at = self.next() % bytes.len();
                    bytes.remove(at);
                }
                _ => {
                    let at = self.next() % (bytes.len() + 1);
                    bytes.truncate(at);
                }
            }
        }
        bytes
    }
}

/// Converte CRLF em LF e garante um LF final, as únicas variações que os contratos de
/// descritor e de manifesto admitem.
fn normalize_lines(bytes: &[u8]) -> Vec<u8> {
    let text = std::str::from_utf8(bytes).expect("entrada aceite é UTF-8");
    let mut normalized: String = text.lines().map(|line| format!("{line}\n")).collect();
    if normalized.is_empty() {
        normalized.push('\n');
    }
    normalized.into_bytes()
}

fn render_descriptor(descriptor: &AdapterDescriptor) -> Vec<u8> {
    let requirements = descriptor.requirements;
    format!(
        "adapter_id\t{}\nadapter_version\t{}\nbackend\t{}\ncpu_threads\t{}\nmemory_mib\t{}\nvram_mib\t{}\ndisk_mib\t{}\ntimeout_s\t{}\nnetwork\tnone\nartifact_sha256\t{}\n",
        descriptor.adapter_id,
        descriptor.adapter_version,
        descriptor.backend.as_str(),
        requirements.cpu_threads,
        requirements.memory_mib,
        requirements.vram_mib,
        requirements.disk_mib,
        requirements.timeout_s,
        descriptor.artifact_sha256
    )
    .into_bytes()
}

#[test]
fn accepted_exchange_frames_are_exactly_canonical() {
    let descriptor = parse_descriptor("1", DESCRIPTOR.as_bytes()).unwrap();
    let request_frame = b"contract\t1\nrequest_id\t7\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\noperation\tfixture-echo\npayload_bytes\t3\n---\nabc".to_vec();
    let request = parse_request("1", &descriptor, &request_frame).unwrap();
    assert_eq!(encode_request(&request), request_frame);
    let response_frame = encode_response(
        &request,
        &Response {
            request_id: 7,
            status: Status::Ok,
            payload: b"abc".to_vec(),
        },
    );
    parse_response("1", &request, &response_frame).unwrap();

    let mut mutator = Mutator(0x9e37_79b9_7f4a_7c15);
    for _ in 0..ITERATIONS {
        let frame = mutator.mutate(&request_frame);
        if let Ok(parsed) = parse_request("1", &descriptor, &frame) {
            assert_eq!(encode_request(&parsed), frame);
        }
        let frame = mutator.mutate(&response_frame);
        if let Ok(parsed) = parse_response("1", &request, &frame) {
            assert_eq!(encode_response(&request, &parsed), frame);
        }
    }
}

#[test]
fn accepted_descriptors_are_canonical_up_to_line_endings() {
    let mut mutator = Mutator(0x2545_f491_4f6c_dd1d);
    let mut accepted = 0;
    for _ in 0..ITERATIONS {
        let input = mutator.mutate(DESCRIPTOR.as_bytes());
        if let Ok(descriptor) = parse_descriptor("1", &input) {
            accepted += 1;
            assert_eq!(render_descriptor(&descriptor), normalize_lines(&input));
        }
    }
    // As mutações também produzem variantes válidas, não só recusas.
    assert!(accepted > 0);
}

#[test]
fn accepted_manifests_are_canonical_up_to_line_endings() {
    let manifest = format!("fixture-a\t{DIGEST_A}\nfixture-b\t{DIGEST_B}\n");
    let mut mutator = Mutator(0xd1b5_4a32_d192_ed03);
    let mut accepted = 0;
    for _ in 0..ITERATIONS {
        let input = mutator.mutate(manifest.as_bytes());
        let parsed = parse_manifest("1", &input);
        // A contagem e a descrição aceitam e recusam exatamente as mesmas entradas.
        assert_eq!(
            count_manifest("1", &input).ok(),
            parsed.as_ref().ok().map(Vec::len)
        );
        if let Ok(references) = parsed {
            accepted += 1;
            let rendered: String = references
                .iter()
                .map(|reference| format!("{}\t{}\n", reference.identifier(), reference.sha256()))
                .collect();
            assert_eq!(rendered.into_bytes(), normalize_lines(&input));
        }
    }
    assert!(accepted > 0);
}

#[test]
fn comparison_commands_agree_on_every_input() {
    // Os três comandos de comparação partilham o transporte: aceitam e recusam as mesmas
    // entradas, com as mesmas contagens, e as contagens cobrem a união das identidades.
    let pair = format!(
        "same\t{DIGEST_A}\nchanged\t{DIGEST_A}\nremoved\t{DIGEST_B}\n---\nsame\t{DIGEST_A}\nchanged\t{DIGEST_B}\nadded\t{DIGEST_B}\n"
    );
    let mut mutator = Mutator(0x94d0_49bb_1331_11eb);
    let mut accepted = 0;
    for _ in 0..ITERATIONS {
        let input = mutator.mutate(pair.as_bytes());
        let counts = compare_document("1", &input).ok();
        let details = describe_document("1", &input).ok();
        let described = describe_pair("1", &input).ok();
        assert_eq!(counts, details.as_ref().map(|details| details.counts));
        assert_eq!(
            counts,
            described.as_ref().map(|pair| pair.comparison.counts)
        );
        if let (Some(counts), Some(details)) = (counts, details) {
            accepted += 1;
            assert_eq!(
                details.entries.len(),
                counts.added + counts.removed + counts.changed + counts.unchanged
            );
        }
    }
    assert!(accepted > 0);
}

fn render_queue(jobs: &[queue::Job]) -> Vec<u8> {
    let mut text = format!("{HEADER}\n");
    for job in jobs {
        text.push_str(&format!(
            "{}\t{}\t{}\t{}\t{}\n",
            job.id,
            job.key,
            job.adapter_id,
            job.state.as_str(),
            job.attempts
        ));
    }
    text.into_bytes()
}

// Apenas fixtures de teste, num diretório temporário de confiança. A aquisição
// nunca remove um caminho preexistente; não é uma defesa contra substituição concorrente.
struct TestDir(PathBuf);

impl TestDir {
    fn acquire(root: &Path, prefix: &str) -> io::Result<Self> {
        for attempt in 0..128 {
            let path = root.join(format!("{prefix}-{attempt}"));
            match fs::create_dir(&path) {
                Ok(()) => return Ok(Self(path)),
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(error) => return Err(error),
            }
        }
        Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            "sem diretório exclusivo para a fixture",
        ))
    }

    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let prefix = format!(
            "biolab-queue-properties-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        );
        Self::acquire(&std::env::temp_dir(), &prefix).unwrap()
    }
}

impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn fixture_directory_preserves_existing_candidate_and_cleans_up_on_unwind() {
    let root = TestDir::new();
    let occupied = root.0.join("candidate-0");
    fs::create_dir(&occupied).unwrap();
    let sentinel = occupied.join("sentinel");
    fs::write(&sentinel, b"preservar").unwrap();
    let acquired = root.0.join("candidate-1");
    let result = std::panic::catch_unwind(|| {
        let directory = TestDir::acquire(&root.0, "candidate").unwrap();
        assert_eq!(directory.0, acquired);
        fs::write(directory.0.join("fixture"), b"descartavel").unwrap();
        std::panic::panic_any("interrupcao sintetica");
    });
    assert_eq!(
        result.unwrap_err().downcast_ref::<&str>(),
        Some(&"interrupcao sintetica")
    );
    assert!(!acquired.exists());
    assert_eq!(fs::read(&sentinel).unwrap(), b"preservar");
}

fn assert_queue_reopens(file: &Path, input: &[u8], jobs: &[queue::Job]) -> bool {
    fs::write(file, input).unwrap();
    let mut expected = jobs.to_vec();
    let mut recovered = false;
    for job in &mut expected {
        if job.state == State::Running {
            recovered = true;
            job.state = State::Interrupted;
        }
    }
    let opened = Queue::open(file).unwrap();
    assert_eq!(opened.jobs(), expected.as_slice());
    drop(opened);
    let persisted = fs::read(file).unwrap();
    if recovered {
        assert_eq!(persisted, render_queue(&expected));
        let reopened = Queue::open(file).unwrap();
        assert_eq!(reopened.jobs(), expected.as_slice());
        drop(reopened);
        assert_eq!(fs::read(file).unwrap(), persisted);
    } else {
        assert_eq!(persisted, input);
    }
    recovered
}

#[test]
fn accepted_queue_documents_are_canonical_and_reopen_without_rewrite() {
    let documents = [
        format!("{HEADER}\n1\ta\tx\tqueued\t0\n2\tb\tx\tsucceeded\t1\n3\tc\tx\tinterrupted\t2\n"),
        format!("{HEADER}\n1\ta\tx\trunning\t1\n2\tb\tx\tsucceeded\t1\n3\tc\tx\tqueued\t0\n"),
    ];
    let directory = TestDir::new();
    let file = directory.0.join("queue.tsv");
    let mut mutator = Mutator(0xbf58_476d_1ce4_e5b9);
    // Controlos positivos explícitos: os dois caminhos são exercitados mesmo
    // que o gerador mude. A amostragem abaixo também exige ambos os resultados.
    for (index, document) in documents.iter().enumerate() {
        let input = document.as_bytes();
        let jobs = queue::parse_document(input).unwrap();
        assert_eq!(render_queue(&jobs), input);
        assert_eq!(assert_queue_reopens(&file, input, &jobs), index == 1);
    }
    let mut accepted = [0; 2];
    let mut reopened = [0; 2];
    for iteration in 0..ITERATIONS {
        let index = iteration % documents.len();
        let input = mutator.mutate(documents[index].as_bytes());
        let Ok(jobs) = queue::parse_document(&input) else {
            continue;
        };
        accepted[index] += 1;
        assert_eq!(render_queue(&jobs), input);
        if accepted[index] % 20 == 0 {
            let recovered = assert_queue_reopens(&file, &input, &jobs);
            reopened[usize::from(recovered)] += 1;
        }
    }
    assert!(accepted.into_iter().all(|count| count > 0));
    assert!(reopened.into_iter().all(|count| count > 0));
}
