//! Validação em lote de metadados; não comprova existência ou integridade do conteúdo.

use crate::{validate_reference, EvidenceReference, ReferenceError, SCHEMA_VERSION};
use std::cmp::Ordering;
use std::collections::BTreeSet;
use std::fmt;

pub const MAX_MANIFEST_BYTES: usize = 65_536;
pub const MAX_REFERENCES: usize = 256;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ManifestError {
    UnsupportedVersion,
    InputTooLarge,
    InvalidEncoding,
    Empty,
    TooManyReferences,
    InvalidRow { line: usize },
    InvalidReference { line: usize, source: ReferenceError },
    DuplicateIdentifier { line: usize },
}

impl fmt::Display for ManifestError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedVersion => f.write_str("versão de contrato não suportada"),
            Self::InputTooLarge => f.write_str("manifesto excede o limite de bytes"),
            Self::InvalidEncoding => f.write_str("manifesto com codificação inválida"),
            Self::Empty => f.write_str("manifesto vazio"),
            Self::TooManyReferences => f.write_str("manifesto excede o limite de referências"),
            Self::InvalidRow { line } => write!(f, "linha {line}: formato inválido"),
            Self::InvalidReference { line, source } => write!(f, "linha {line}: {source}"),
            Self::DuplicateIdentifier { line } => {
                write!(f, "linha {line}: identificador duplicado")
            }
        }
    }
}

impl std::error::Error for ManifestError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        // Preservar a causa tipificada para consumidores da biblioteca, sem expor a entrada.
        match self {
            Self::InvalidReference { source, .. } => Some(source),
            _ => None,
        }
    }
}

/// Referência validada que aponta para os bytes da entrada, sem copiar strings.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct BorrowedReference<'a> {
    pub(crate) identifier: &'a str,
    pub(crate) sha256: &'a str,
}

impl From<BorrowedReference<'_>> for EvidenceReference {
    fn from(reference: BorrowedReference<'_>) -> Self {
        Self {
            identifier: reference.identifier.to_owned(),
            sha256: reference.sha256.to_owned(),
        }
    }
}

/// Valida o manifesto integralmente, sem devolver resultados parciais em caso de erro.
pub fn parse_manifest(
    version: &str,
    input: &[u8],
) -> Result<Vec<EvidenceReference>, ManifestError> {
    parse_manifest_with(version, input, EvidenceReference::from)
}

/// Valida e conta referências sem materializar identificadores ou digests próprios.
pub fn count_manifest(version: &str, input: &[u8]) -> Result<usize, ManifestError> {
    parse_manifest_with(version, input, |_| ()).map(|references| references.len())
}

pub(crate) fn parse_borrowed<'a>(
    version: &str,
    input: &'a [u8],
) -> Result<Vec<BorrowedReference<'a>>, ManifestError> {
    parse_manifest_with(version, input, |reference| reference)
}

fn parse_manifest_with<'a, T>(
    version: &str,
    input: &'a [u8],
    mut materialize: impl FnMut(BorrowedReference<'a>) -> T,
) -> Result<Vec<T>, ManifestError> {
    if version != SCHEMA_VERSION {
        return Err(ManifestError::UnsupportedVersion);
    }
    if input.len() > MAX_MANIFEST_BYTES {
        return Err(ManifestError::InputTooLarge);
    }

    let text = std::str::from_utf8(input).map_err(|_| ManifestError::InvalidEncoding)?;
    if text.is_empty() {
        return Err(ManifestError::Empty);
    }

    let mut previous: Option<&str> = None;
    let mut identifiers: Option<BTreeSet<&str>> = None;
    let mut references = Vec::new();
    for (index, row) in text.lines().enumerate() {
        let line = index + 1;
        if line > MAX_REFERENCES {
            return Err(ManifestError::TooManyReferences);
        }

        // Cada linha tem exatamente dois campos; não remover espaços nem normalizar entradas.
        let (identifier, digest) = row
            .split_once('\t')
            .ok_or(ManifestError::InvalidRow { line })?;
        if digest.contains('\t') {
            return Err(ManifestError::InvalidRow { line });
        }

        validate_reference(version, identifier, digest)
            .map_err(|source| ManifestError::InvalidReference { line, source })?;

        // Enquanto a ordem for estritamente crescente, basta a identidade
        // anterior. Na primeira inversão, indexar o prefixo já validado uma
        // única vez. Não reordenar a saída nem antecipar erros de duplicação.
        let duplicate = if let Some(seen) = identifiers.as_mut() {
            !seen.insert(identifier)
        } else {
            match previous.map(|prior| identifier.cmp(prior)) {
                Some(Ordering::Equal) => true,
                Some(Ordering::Less) => {
                    let mut seen: BTreeSet<_> = text
                        .lines()
                        .take(index)
                        .map(|row| row.split_once('\t').expect("linha anterior validada").0)
                        .collect();
                    let duplicate = !seen.insert(identifier);
                    identifiers = Some(seen);
                    duplicate
                }
                _ => false,
            }
        };
        if duplicate {
            return Err(ManifestError::DuplicateIdentifier { line });
        }
        previous = Some(identifier);
        references.push(materialize(BorrowedReference {
            identifier,
            sha256: digest,
        }));
    }

    Ok(references)
}

#[cfg(test)]
mod tests {
    use super::*;

    const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

    #[test]
    fn borrowed_rows_point_into_original_input() {
        let input = format!("fixture-b\t{DIGEST}\r\nfixture-a\t{DIGEST}");
        let borrowed = parse_borrowed("1", input.as_bytes()).unwrap();
        assert_eq!(borrowed[0].identifier.as_ptr(), input.as_ptr());
        assert_eq!(
            borrowed[0].sha256.as_ptr(),
            input["fixture-b\t".len()..].as_ptr()
        );
        assert_eq!(
            borrowed
                .into_iter()
                .map(EvidenceReference::from)
                .collect::<Vec<_>>(),
            parse_manifest("1", input.as_bytes()).unwrap()
        );
    }

    #[test]
    fn count_preserves_validation_and_error_precedence() {
        let valid = format!("fixture\t{DIGEST}\n");
        let duplicate = format!("{valid}fixture\t{DIGEST}\n");
        let invalid_duplicate = format!("{valid}fixture\tbad\n");
        let full: String = (0..MAX_REFERENCES)
            .map(|index| format!("fixture-{index}\t{DIGEST}\n"))
            .collect();
        let excess = format!("{full}extra\t{DIGEST}");
        let too_large = vec![b'x'; MAX_MANIFEST_BYTES + 1];
        for (version, input) in [
            ("1", valid.as_bytes()),
            ("1", duplicate.as_bytes()),
            ("1", invalid_duplicate.as_bytes()),
            ("1", full.as_bytes()),
            ("1", excess.as_bytes()),
            ("1", too_large.as_slice()),
            ("1", b"\xff".as_slice()),
            ("1", b"".as_slice()),
            ("2", too_large.as_slice()),
        ] {
            let owned = parse_manifest(version, input);
            assert_eq!(
                count_manifest(version, input),
                owned.as_ref().map(Vec::len).map_err(Clone::clone)
            );
            assert_eq!(
                parse_borrowed(version, input).map(|rows| {
                    rows.into_iter()
                        .map(EvidenceReference::from)
                        .collect::<Vec<_>>()
                }),
                owned
            );
        }
    }

    #[test]
    fn accepts_lf_and_crlf_and_preserves_order() {
        for separator in ["\n", "\r\n"] {
            let input = format!("fixture-b\t{DIGEST}{separator}fixture-a\t{DIGEST}{separator}");
            let references = parse_manifest("1", input.as_bytes()).unwrap();
            assert_eq!(references[0].identifier(), "fixture-b");
            assert_eq!(references[1].identifier(), "fixture-a");
        }
    }

    #[test]
    fn rejects_duplicates_even_with_different_digest() {
        for digest in [DIGEST.to_owned(), "a".repeat(64)] {
            let input = format!("fixture\t{DIGEST}\nfixture\t{digest}");
            assert_eq!(
                parse_manifest("1", input.as_bytes()),
                Err(ManifestError::DuplicateIdentifier { line: 2 })
            );
        }
    }

    #[test]
    fn accepts_every_order_and_detects_the_first_duplicate() {
        let orders = [
            ["a", "b", "c"],
            ["a", "c", "b"],
            ["b", "a", "c"],
            ["b", "c", "a"],
            ["c", "a", "b"],
            ["c", "b", "a"],
        ];
        for separator in ["\n", "\r\n"] {
            for order in orders {
                let input = order
                    .map(|id| format!("{id}\t{DIGEST}"))
                    .join(separator);
                let references = parse_manifest("1", input.as_bytes()).unwrap();
                assert_eq!(
                    references
                        .iter()
                        .map(EvidenceReference::identifier)
                        .collect::<Vec<_>>(),
                    order
                );
                assert_eq!(count_manifest("1", input.as_bytes()), Ok(3));
                for duplicate in order {
                    let input = format!("{input}{separator}{duplicate}\t{DIGEST}");
                    let error = ManifestError::DuplicateIdentifier { line: 4 };
                    assert_eq!(count_manifest("1", input.as_bytes()), Err(error.clone()));
                    assert_eq!(parse_manifest("1", input.as_bytes()), Err(error.clone()));
                    assert_eq!(parse_borrowed("1", input.as_bytes()), Err(error));
                }
            }
        }
    }

    #[test]
    fn late_inversion_retains_the_prefix_and_error_precedence() {
        let prefix: String = (0..MAX_REFERENCES - 2)
            .map(|index| format!("id-{index:03}\t{DIGEST}\n"))
            .collect();
        // O primeiro elemento fora de ordem é único, mas o seguinte repete
        // uma identidade do prefixo crescente, não a da inversão.
        let input = format!("{prefix}a\t{DIGEST}\nid-000\t{DIGEST}");
        let error = ManifestError::DuplicateIdentifier {
            line: MAX_REFERENCES,
        };
        assert_eq!(count_manifest("1", input.as_bytes()), Err(error.clone()));
        assert_eq!(parse_manifest("1", input.as_bytes()), Err(error));

        for input in [
            format!("a\t{DIGEST}\na\tbad"),
            format!("a\t{DIGEST}\nb\t{DIGEST}\na\tbad"),
            format!("b\t{DIGEST}\na\t{DIGEST}\nb\tbad"),
        ] {
            let error = ManifestError::InvalidReference {
                line: input.lines().count(),
                source: ReferenceError::InvalidDigest,
            };
            assert_eq!(count_manifest("1", input.as_bytes()), Err(error.clone()));
            assert_eq!(parse_manifest("1", input.as_bytes()), Err(error));
        }
    }

    #[test]
    fn rejects_malformed_rows_and_blank_lines() {
        for row in [
            "invalid".to_owned(),
            format!("id\t{DIGEST}\textra"),
            String::new(),
        ] {
            let input = format!("fixture\t{DIGEST}\n{row}\n");
            assert_eq!(
                parse_manifest("1", input.as_bytes()),
                Err(ManifestError::InvalidRow { line: 2 })
            );
        }
    }

    #[test]
    fn reports_line_of_invalid_reference() {
        let input = format!("fixture\t{DIGEST}\n../id\t{DIGEST}");
        assert_eq!(
            parse_manifest("1", input.as_bytes()),
            Err(ManifestError::InvalidReference {
                line: 2,
                source: ReferenceError::InvalidIdentifier
            })
        );
    }

    #[test]
    fn exposes_typed_reference_error_as_source() {
        let input = format!("fixture\t{DIGEST}\n../id\t{DIGEST}");
        let error = parse_manifest("1", input.as_bytes()).unwrap_err();
        let cause = std::error::Error::source(&error).unwrap();
        assert_eq!(
            cause.downcast_ref::<ReferenceError>(),
            Some(&ReferenceError::InvalidIdentifier)
        );
        assert!(cause.source().is_none());
        assert!(std::error::Error::source(&ManifestError::Empty).is_none());
    }

    #[test]
    fn rejects_version_encoding_and_empty_input() {
        assert_eq!(
            parse_manifest("2", b""),
            Err(ManifestError::UnsupportedVersion)
        );
        assert_eq!(
            parse_manifest("1", b"\xff"),
            Err(ManifestError::InvalidEncoding)
        );
        assert_eq!(parse_manifest("1", b""), Err(ManifestError::Empty));
    }

    #[test]
    fn rejects_oversized_manifest_before_parsing() {
        let input = vec![b'x'; MAX_MANIFEST_BYTES + 1];
        assert_eq!(
            parse_manifest("1", &input),
            Err(ManifestError::InputTooLarge)
        );
    }

    #[test]
    fn bounds_reference_count() {
        let mut input = String::new();
        for index in 0..MAX_REFERENCES {
            input.push_str(&format!("fixture-{index}\t{DIGEST}\n"));
        }
        assert_eq!(
            parse_manifest("1", input.as_bytes()).unwrap().len(),
            MAX_REFERENCES
        );
        input.push_str(&format!("extra\t{DIGEST}\n"));
        assert_eq!(
            parse_manifest("1", input.as_bytes()),
            Err(ManifestError::TooManyReferences)
        );
    }
}
