//! Validação em lote de metadados; não comprova existência ou integridade do conteúdo.

use crate::{EvidenceReference, ReferenceError, SCHEMA_VERSION};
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

/// Valida o manifesto integralmente, sem devolver resultados parciais em caso de erro.
pub fn parse_manifest(
    version: &str,
    input: &[u8],
) -> Result<Vec<EvidenceReference>, ManifestError> {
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

    let mut identifiers = BTreeSet::new();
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

        let reference = EvidenceReference::parse(version, identifier, digest)
            .map_err(|source| ManifestError::InvalidReference { line, source })?;

        // Uma identidade só pode ocorrer uma vez, mesmo quando o digest é igual.
        if !identifiers.insert(identifier) {
            return Err(ManifestError::DuplicateIdentifier { line });
        }
        references.push(reference);
    }

    Ok(references)
}

#[cfg(test)]
mod tests {
    use super::*;

    const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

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
