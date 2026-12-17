//! Descritor declarativo de adaptador (v1): valida e descreve requisitos de
//! recursos e backend. Não localiza, instala, verifica nem executa adaptadores,
//! não reserva recursos e não concede autorização de execução.

use crate::{validate_reference, SCHEMA_VERSION};
use std::fmt;

pub const MAX_DESCRIPTOR_BYTES: usize = 4_096;
pub const MAX_CATALOG_ENTRIES: usize = 32;
// O separador CRLF ocupa cinco bytes; cada bloco mantém o seu limite próprio.
pub const MAX_CATALOG_BYTES: usize =
    MAX_CATALOG_ENTRIES * MAX_DESCRIPTOR_BYTES + (MAX_CATALOG_ENTRIES - 1) * 5;

/// Limites de plausibilidade do formato; não são quotas nem capacidade observada.
pub const MAX_CPU_THREADS: u64 = 1_024;
pub const MAX_MEMORY_MIB: u64 = 1_048_576;
pub const MAX_VRAM_MIB: u64 = 1_048_576;
pub const MAX_DISK_MIB: u64 = 16_777_216;
pub const MAX_TIMEOUT_S: u64 = 604_800;
const MAX_VERSION_COMPONENT: u64 = 999_999;

/// Campos do contrato v1, na ordem canónica obrigatória.
pub const FIELDS: [&str; 10] = [
    "adapter_id",
    "adapter_version",
    "backend",
    "cpu_threads",
    "memory_mib",
    "vram_mib",
    "disk_mib",
    "timeout_s",
    "network",
    "artifact_sha256",
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Backend {
    Cpu,
    Cuda,
    Rocm,
    Sycl,
}

impl Backend {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Cpu => "cpu",
            Self::Cuda => "cuda",
            Self::Rocm => "rocm",
            Self::Sycl => "sycl",
        }
    }

    fn parse(value: &str) -> Option<Self> {
        // Valores desconhecidos são rejeitados; não há correspondência por prefixo ou caixa.
        match value {
            "cpu" => Some(Self::Cpu),
            "cuda" => Some(Self::Cuda),
            "rocm" => Some(Self::Rocm),
            "sycl" => Some(Self::Sycl),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Version {
    pub major: u64,
    pub minor: u64,
    pub patch: u64,
}

impl fmt::Display for Version {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}.{}.{}", self.major, self.minor, self.patch)
    }
}

/// Requisitos declarados pelo autor do descritor, em unidades explícitas.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Requirements {
    pub cpu_threads: u64,
    pub memory_mib: u64,
    pub vram_mib: u64,
    pub disk_mib: u64,
    pub timeout_s: u64,
}

/// Descritor de formato validado. A rede é sempre `none` em v1.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AdapterDescriptor {
    pub adapter_id: String,
    pub adapter_version: Version,
    pub backend: Backend,
    pub requirements: Requirements,
    pub artifact_sha256: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DescriptorError {
    UnsupportedVersion,
    InputTooLarge,
    InvalidEncoding,
    Empty,
    InvalidRow { line: usize },
    UnexpectedField { line: usize, expected: &'static str },
    InvalidValue { line: usize, field: &'static str },
    BackendMismatch { line: usize },
    MissingField { field: &'static str },
    TrailingContent { line: usize },
}

impl fmt::Display for DescriptorError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // Os diagnósticos citam apenas nomes do esquema, nunca valores fornecidos.
        match self {
            Self::UnsupportedVersion => f.write_str("versão de contrato não suportada"),
            Self::InputTooLarge => f.write_str("descritor excede o limite de bytes"),
            Self::InvalidEncoding => f.write_str("descritor com codificação inválida"),
            Self::Empty => f.write_str("descritor vazio"),
            Self::InvalidRow { line } => write!(f, "linha {line}: formato inválido"),
            Self::UnexpectedField { line, expected } => {
                write!(f, "linha {line}: campo inesperado, esperado {expected}")
            }
            Self::InvalidValue { line, field } => {
                write!(f, "linha {line}: valor inválido para {field}")
            }
            Self::BackendMismatch { line } => write!(
                f,
                "linha {line}: vram_mib incoerente com o backend (0 apenas para cpu)"
            ),
            Self::MissingField { field } => write!(f, "campo em falta: {field}"),
            Self::TrailingContent { line } => {
                write!(f, "linha {line}: conteúdo após o último campo")
            }
        }
    }
}

impl std::error::Error for DescriptorError {}

/// Inteiro decimal canónico: só dígitos ASCII, sem sinal, espaços ou zeros à esquerda.
pub(crate) fn parse_canonical_integer(value: &str, max: u64) -> Option<u64> {
    let bytes = value.as_bytes();
    if bytes.is_empty()
        || bytes.len() > 20
        || !bytes.iter().all(u8::is_ascii_digit)
        || (bytes.len() > 1 && bytes[0] == b'0')
    {
        return None;
    }
    value.parse::<u64>().ok().filter(|number| *number <= max)
}

fn parse_bounded(value: &str, min: u64, max: u64) -> Option<u64> {
    parse_canonical_integer(value, max).filter(|number| *number >= min)
}

pub(crate) fn parse_version(value: &str) -> Option<Version> {
    let mut parts = value.split('.');
    let mut next = || parse_canonical_integer(parts.next()?, MAX_VERSION_COMPONENT);
    let version = Version {
        major: next()?,
        minor: next()?,
        patch: next()?,
    };
    // Exatamente três componentes; sufixos de pré-lançamento não fazem parte de v1.
    if parts.next().is_some() {
        return None;
    }
    Some(version)
}

/// Campos já validados, emprestados da entrada quando não são valores escalares.
struct BorrowedDescriptor<'a> {
    adapter_id: &'a str,
    adapter_version: Version,
    backend: Backend,
    requirements: Requirements,
    artifact_sha256: &'a str,
}

/// Valida o descritor integralmente; nenhum resultado parcial é devolvido em erro.
pub fn parse_descriptor(version: &str, input: &[u8]) -> Result<AdapterDescriptor, DescriptorError> {
    let descriptor = parse_borrowed_descriptor(version, input)?;
    Ok(AdapterDescriptor {
        adapter_id: descriptor.adapter_id.to_owned(),
        adapter_version: descriptor.adapter_version,
        backend: descriptor.backend,
        requirements: descriptor.requirements,
        artifact_sha256: descriptor.artifact_sha256.to_owned(),
    })
}

/// Valida o mesmo formato sem materializar identificador ou digest próprios.
pub fn validate_descriptor(version: &str, input: &[u8]) -> Result<(), DescriptorError> {
    parse_borrowed_descriptor(version, input).map(|_| ())
}

fn parse_borrowed_descriptor<'a>(
    version: &str,
    input: &'a [u8],
) -> Result<BorrowedDescriptor<'a>, DescriptorError> {
    if version != SCHEMA_VERSION {
        return Err(DescriptorError::UnsupportedVersion);
    }
    if input.len() > MAX_DESCRIPTOR_BYTES {
        return Err(DescriptorError::InputTooLarge);
    }
    let text = std::str::from_utf8(input).map_err(|_| DescriptorError::InvalidEncoding)?;
    if text.is_empty() {
        return Err(DescriptorError::Empty);
    }

    let mut values: [&str; FIELDS.len()] = [""; FIELDS.len()];
    let mut seen = 0;
    for (index, row) in text.lines().enumerate() {
        let line = index + 1;
        if seen == FIELDS.len() {
            return Err(DescriptorError::TrailingContent { line });
        }
        // Exatamente dois campos; não remover espaços nem normalizar maiúsculas.
        let (key, value) = row
            .split_once('\t')
            .ok_or(DescriptorError::InvalidRow { line })?;
        if value.contains('\t') {
            return Err(DescriptorError::InvalidRow { line });
        }
        let expected = FIELDS[seen];
        if key != expected {
            return Err(DescriptorError::UnexpectedField { line, expected });
        }
        values[seen] = value;
        seen += 1;
    }
    if seen < FIELDS.len() {
        return Err(DescriptorError::MissingField {
            field: FIELDS[seen],
        });
    }

    let invalid = |index: usize| DescriptorError::InvalidValue {
        line: index + 1,
        field: FIELDS[index],
    };

    // O identificador e o digest partilham as regras canónicas das referências v1.
    let adapter_id = values[0];
    let artifact_sha256 = values[9];
    validate_reference(version, adapter_id, artifact_sha256).map_err(|error| match error {
        crate::ReferenceError::InvalidDigest => invalid(9),
        _ => invalid(0),
    })?;

    let adapter_version = parse_version(values[1]).ok_or_else(|| invalid(1))?;
    let backend = Backend::parse(values[2]).ok_or_else(|| invalid(2))?;
    let requirements = Requirements {
        cpu_threads: parse_bounded(values[3], 1, MAX_CPU_THREADS).ok_or_else(|| invalid(3))?,
        memory_mib: parse_bounded(values[4], 1, MAX_MEMORY_MIB).ok_or_else(|| invalid(4))?,
        vram_mib: parse_bounded(values[5], 0, MAX_VRAM_MIB).ok_or_else(|| invalid(5))?,
        disk_mib: parse_bounded(values[6], 0, MAX_DISK_MIB).ok_or_else(|| invalid(6))?,
        timeout_s: parse_bounded(values[7], 1, MAX_TIMEOUT_S).ok_or_else(|| invalid(7))?,
    };
    // Um backend de GPU sem VRAM declarada, ou CPU com VRAM, é ambíguo: rejeitar.
    if (backend == Backend::Cpu) != (requirements.vram_mib == 0) {
        return Err(DescriptorError::BackendMismatch { line: 6 });
    }
    // Fail-closed: v1 só admite a declaração sem rede. Não é uma garantia de isolamento.
    if values[8] != "none" {
        return Err(invalid(8));
    }

    Ok(BorrowedDescriptor {
        adapter_id,
        adapter_version,
        backend,
        requirements,
        artifact_sha256,
    })
}

/// Catálogo declarativo: identidade do descritor não é identidade de artefacto.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CatalogError {
    UnsupportedVersion,
    InputTooLarge,
    TooManyEntries,
    Descriptor {
        position: usize,
        error: DescriptorError,
    },
    DuplicateIdentity,
}

impl fmt::Display for CatalogError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedVersion => f.write_str("versão de contrato não suportada"),
            Self::InputTooLarge => f.write_str("catálogo excede o limite de bytes"),
            Self::TooManyEntries => f.write_str("catálogo excede o limite de descritores"),
            Self::Descriptor { position, error } => write!(f, "descritor {position}: {error}"),
            Self::DuplicateIdentity => f.write_str("identidade declarada repetida no catálogo"),
        }
    }
}

impl std::error::Error for CatalogError {}

fn catalog_key(descriptor: &AdapterDescriptor) -> (&str, u64, u64, u64) {
    let version = descriptor.adapter_version;
    (
        descriptor.adapter_id.as_str(),
        version.major,
        version.minor,
        version.patch,
    )
}

fn add_catalog_entry(
    version: &str,
    entries: &mut Vec<AdapterDescriptor>,
    block: &[u8],
) -> Result<(), CatalogError> {
    if entries.len() == MAX_CATALOG_ENTRIES {
        return Err(CatalogError::TooManyEntries);
    }
    let entry = parse_descriptor(version, block).map_err(|error| CatalogError::Descriptor {
        position: entries.len() + 1,
        error,
    })?;
    entries.push(entry);
    Ok(())
}

/// Validar 1–32 descritores completos, sem localizar ou executar adaptadores.
/// Uma linha "---" separa blocos; não há separador inicial, final ou repetido.
/// A saída canónica ordena ID e os três componentes numéricos da versão.
/// Dois descritores com o mesmo ID e versão são erro, mesmo se iguais.
pub fn parse_catalog(
    version: &str,
    input: &[u8],
) -> Result<Vec<AdapterDescriptor>, CatalogError> {
    if version != SCHEMA_VERSION {
        return Err(CatalogError::UnsupportedVersion);
    }
    if input.len() > MAX_CATALOG_BYTES {
        return Err(CatalogError::InputTooLarge);
    }

    let mut entries = Vec::new();
    let mut start = 0;
    let mut offset = 0;
    for line in input.split_inclusive(|&byte| byte == b'\n') {
        if line == b"---\n" || line == b"---\r\n" || line == b"---" {
            add_catalog_entry(version, &mut entries, &input[start..offset])?;
            start = offset + line.len();
        }
        offset += line.len();
    }
    add_catalog_entry(version, &mut entries, &input[start..])?;
    entries.sort_unstable_by(|a, b| catalog_key(a).cmp(&catalog_key(b)));
    if entries
        .windows(2)
        .any(|pair| catalog_key(&pair[0]) == catalog_key(&pair[1]))
    {
        return Err(CatalogError::DuplicateIdentity);
    }
    Ok(entries)
}

#[cfg(test)]
mod tests {
    use super::*;

    const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

    fn rows(overrides: &[(usize, &str)]) -> Vec<(String, String)> {
        let defaults = [
            "fixture-adapter",
            "1.2.3",
            "cuda",
            "4",
            "2048",
            "1024",
            "512",
            "600",
            "none",
            DIGEST,
        ];
        FIELDS
            .iter()
            .zip(defaults)
            .enumerate()
            .map(|(index, (key, value))| {
                let value = overrides
                    .iter()
                    .find(|(position, _)| *position == index)
                    .map_or(value, |(_, replacement)| replacement);
                ((*key).to_owned(), value.to_owned())
            })
            .collect()
    }

    fn document(rows: &[(String, String)], newline: &str) -> String {
        rows.iter()
            .map(|(key, value)| format!("{key}\t{value}{newline}"))
            .collect()
    }

    fn with(overrides: &[(usize, &str)]) -> Result<AdapterDescriptor, DescriptorError> {
        parse_descriptor("1", document(&rows(overrides), "\n").as_bytes())
    }

    #[test]
    fn catalog_canonical_order_and_numeric_versions() {
        let first = document(&rows(&[(1, "1.10.0")]), "\n");
        let second = document(&rows(&[(1, "1.2.3")]), "\n");
        let third = document(&rows(&[(0, "another-adapter")]), "\n");
        let input = format!("{first}---\n{second}---\n{third}");
        let expected = parse_catalog("1", input.as_bytes()).unwrap();
        assert_eq!(expected.len(), 3);
        assert_eq!(expected[0].adapter_id, "another-adapter");
        assert_eq!(expected[1].adapter_version.to_string(), "1.2.3");
        assert_eq!(expected[2].adapter_version.to_string(), "1.10.0");
        let reverse = format!("{third}---\n{second}---\n{first}");
        for newline in ["\n", "\r\n"] {
            let input = reverse.trim_end().replace('\n', newline);
            assert_eq!(parse_catalog("1", input.as_bytes()), Ok(expected.clone()));
        }
    }

    #[test]
    fn catalog_rejects_duplicate_and_invalid_late_entry() {
        let first = document(&rows(&[]), "\n");
        let changed = document(&rows(&[(3, "8")]), "\n");
        for duplicate in [&first, &changed] {
            let input = format!("{first}---\n{duplicate}");
            assert_eq!(
                parse_catalog("1", input.as_bytes()),
                Err(CatalogError::DuplicateIdentity)
            );
        }
        let invalid = document(&rows(&[(0, "../private")]), "\n");
        for input in [
            String::new(),
            format!("---\n{first}"),
            format!("{first}---\n"),
            format!("{first}---\n---\n{first}"),
            format!("{first}---\n{invalid}"),
            format!("{first}---\r{first}"),
        ] {
            let error = parse_catalog("1", input.as_bytes()).unwrap_err();
            assert!(!error.to_string().contains("../private"));
        }
    }

    #[test]
    fn catalog_enforces_block_count_and_total_limits() {
        let entries: Vec<String> = (0..=MAX_CATALOG_ENTRIES)
            .map(|index| {
                let id = format!("fixture-{index:02}");
                document(&rows(&[(0, &id)]), "\n")
            })
            .collect();
        let full = entries[..MAX_CATALOG_ENTRIES].join("---\n");
        assert_eq!(
            parse_catalog("1", full.as_bytes()).unwrap().len(),
            MAX_CATALOG_ENTRIES
        );
        assert_eq!(
            parse_catalog("1", entries.join("---\n").as_bytes()),
            Err(CatalogError::TooManyEntries)
        );
        assert_eq!(
            parse_catalog("1", &vec![b'x'; MAX_CATALOG_BYTES + 1]),
            Err(CatalogError::InputTooLarge)
        );
        assert_eq!(
            parse_catalog("1", &vec![b'x'; MAX_DESCRIPTOR_BYTES + 1]),
            Err(CatalogError::Descriptor {
                position: 1,
                error: DescriptorError::InputTooLarge,
            })
        );
        assert_eq!(
            parse_catalog("2", full.as_bytes()),
            Err(CatalogError::UnsupportedVersion)
        );
    }

    #[test]
    fn validation_only_matches_owned_descriptor() {
        for newline in ["\n", "\r\n"] {
            for overrides in [
                &[][..],
                &[(0, "A")][..],
                &[(1, "1.2")][..],
                &[(2, "cpu")][..],
                &[(3, "0")][..],
                &[(8, "host")][..],
                &[(9, "bad")][..],
                &[(0, "A"), (9, "bad")][..],
            ] {
                let input = document(&rows(overrides), newline);
                for version in ["1", "2"] {
                    assert_eq!(
                        validate_descriptor(version, input.as_bytes()),
                        parse_descriptor(version, input.as_bytes()).map(|_| ())
                    );
                }
            }
        }
        let oversized = vec![b'x'; MAX_DESCRIPTOR_BYTES + 1];
        for input in [b"".as_slice(), b"\xff", &oversized] {
            assert_eq!(
                validate_descriptor("1", input),
                parse_descriptor("1", input).map(|_| ())
            );
        }
    }

    #[test]
    fn accepts_canonical_descriptor_with_lf_and_crlf() {
        for newline in ["\n", "\r\n"] {
            let parsed = parse_descriptor("1", document(&rows(&[]), newline).as_bytes()).unwrap();
            assert_eq!(parsed.adapter_id, "fixture-adapter");
            assert_eq!(parsed.adapter_version.to_string(), "1.2.3");
            assert_eq!(parsed.backend, Backend::Cuda);
            assert_eq!(
                parsed.requirements,
                Requirements {
                    cpu_threads: 4,
                    memory_mib: 2048,
                    vram_mib: 1024,
                    disk_mib: 512,
                    timeout_s: 600,
                }
            );
        }
        // Sem terminador final também é aceite.
        let mut text = document(&rows(&[]), "\n");
        text.pop();
        assert!(parse_descriptor("1", text.as_bytes()).is_ok());
    }

    #[test]
    fn accepts_cpu_backend_only_without_vram() {
        assert_eq!(with(&[(2, "cpu"), (5, "0")]).unwrap().backend, Backend::Cpu);
        assert_eq!(
            with(&[(2, "cpu"), (5, "1")]),
            Err(DescriptorError::BackendMismatch { line: 6 })
        );
        for backend in ["cuda", "rocm", "sycl"] {
            assert_eq!(
                with(&[(2, backend), (5, "0")]),
                Err(DescriptorError::BackendMismatch { line: 6 })
            );
            assert!(with(&[(2, backend)]).is_ok());
        }
    }

    #[test]
    fn rejects_unknown_or_non_canonical_values() {
        let cases: &[(usize, &str)] = &[
            (0, "Fixture"),
            (0, "../escape"),
            (0, ""),
            (1, "1.2"),
            (1, "1.2.3.4"),
            (1, "01.2.3"),
            (1, "1.2.3-rc1"),
            (1, "1000000.0.0"),
            (2, "CUDA"),
            (2, "metal"),
            (2, " cpu"),
            (3, "0"),
            (3, "1025"),
            (3, "+4"),
            (3, "-1"),
            (3, "04"),
            (3, "4 "),
            (4, "0"),
            (4, "1048577"),
            (5, "1048577"),
            (6, "16777217"),
            (6, "1e3"),
            (7, "0"),
            (7, "604801"),
            (7, "99999999999999999999999"),
            (8, "host"),
            (8, "None"),
            (8, ""),
            (9, &"0".repeat(64)),
            (
                9,
                "ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
            ),
        ];
        for (index, value) in cases {
            assert_eq!(
                with(&[(*index, value)]),
                Err(DescriptorError::InvalidValue {
                    line: index + 1,
                    field: FIELDS[*index],
                }),
                "campo {} valor {value:?}",
                FIELDS[*index]
            );
        }
    }

    #[test]
    fn accepts_inclusive_limits() {
        assert!(with(&[
            (3, "1024"),
            (4, "1048576"),
            (5, "1048576"),
            (6, "16777216"),
            (7, "604800"),
            (1, "999999.0.0"),
        ])
        .is_ok());
        assert!(with(&[(3, "1"), (4, "1"), (6, "0"), (7, "1"), (1, "0.0.0")]).is_ok());
    }

    #[test]
    fn rejects_structure_errors_without_partial_result() {
        let base = rows(&[]);
        // Ordem trocada.
        let mut swapped = base.clone();
        swapped.swap(2, 3);
        assert_eq!(
            parse_descriptor("1", document(&swapped, "\n").as_bytes()),
            Err(DescriptorError::UnexpectedField {
                line: 3,
                expected: "backend"
            })
        );
        // Campo duplicado ocupa a posição seguinte.
        let mut duplicated = base.clone();
        duplicated.insert(1, duplicated[0].clone());
        assert_eq!(
            parse_descriptor("1", document(&duplicated, "\n").as_bytes()),
            Err(DescriptorError::UnexpectedField {
                line: 2,
                expected: "adapter_version"
            })
        );
        // Campo em falta no fim.
        let truncated = &base[..9];
        assert_eq!(
            parse_descriptor("1", document(truncated, "\n").as_bytes()),
            Err(DescriptorError::MissingField {
                field: "artifact_sha256"
            })
        );
        // Conteúdo adicional, incluindo linha vazia final dupla.
        let extra = format!("{}\n", document(&base, "\n"));
        assert_eq!(
            parse_descriptor("1", extra.as_bytes()),
            Err(DescriptorError::TrailingContent { line: 11 })
        );
        // Campos a mais na mesma linha, ausência de separador e linha vazia intermédia.
        let mut three = base.clone();
        three[0].1.push_str("\textra");
        assert_eq!(
            parse_descriptor("1", document(&three, "\n").as_bytes()),
            Err(DescriptorError::InvalidRow { line: 1 })
        );
        assert_eq!(
            parse_descriptor("1", b"adapter_id fixture\n"),
            Err(DescriptorError::InvalidRow { line: 1 })
        );
        assert_eq!(
            parse_descriptor("1", b"\nadapter_id\tfixture\n"),
            Err(DescriptorError::InvalidRow { line: 1 })
        );
        // CR isolado não é terminador de linha válido.
        let lone_cr = document(&base, "\r");
        assert!(parse_descriptor("1", lone_cr.as_bytes()).is_err());
    }

    #[test]
    fn rejects_version_size_encoding_and_empty_input() {
        let valid = document(&rows(&[]), "\n");
        assert_eq!(
            parse_descriptor("2", valid.as_bytes()),
            Err(DescriptorError::UnsupportedVersion)
        );
        assert_eq!(
            parse_descriptor("1", &vec![b'x'; MAX_DESCRIPTOR_BYTES + 1]),
            Err(DescriptorError::InputTooLarge)
        );
        assert_eq!(
            parse_descriptor("1", b"\xff"),
            Err(DescriptorError::InvalidEncoding)
        );
        assert_eq!(parse_descriptor("1", b""), Err(DescriptorError::Empty));
    }

    #[test]
    fn diagnostics_never_echo_input_values() {
        let secret = "segredo-nao-ecoado";
        let error = with(&[(2, secret)]).unwrap_err().to_string();
        assert!(!error.contains(secret));
        assert!(error.contains("backend"));
    }
}
