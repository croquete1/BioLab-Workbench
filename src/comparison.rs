//! Comparação de referências declaradas, sem verificar os conteúdos associados.

use crate::manifest::{parse_manifest, ManifestError, MAX_MANIFEST_BYTES};
use crate::SCHEMA_VERSION;
use std::collections::BTreeMap;
use std::fmt;

pub const MAX_COMPARISON_BYTES: usize = 2 * MAX_MANIFEST_BYTES + 5;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ComparisonError {
    UnsupportedVersion,
    InputTooLarge,
    MissingSeparator,
    MultipleSeparators,
    Previous(ManifestError),
    Current(ManifestError),
}

impl fmt::Display for ComparisonError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedVersion => f.write_str("versão não suportada"),
            Self::InputTooLarge => f.write_str("comparação excede o limite de bytes"),
            Self::MissingSeparator => f.write_str("separador de manifestos em falta"),
            Self::MultipleSeparators => f.write_str("separador de manifestos repetido"),
            Self::Previous(error) => write!(f, "manifesto anterior: {error}"),
            Self::Current(error) => write!(f, "manifesto atual: {error}"),
        }
    }
}

impl std::error::Error for ComparisonError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        // A variante identifica o lado afetado; a cadeia preserva a causa original.
        match self {
            Self::Previous(error) | Self::Current(error) => Some(error),
            _ => None,
        }
    }
}

/// Contagens de referências declaradas; não constituem prova de integridade.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Comparison {
    pub added: usize,
    pub removed: usize,
    pub changed: usize,
    pub unchanged: usize,
}

/// Compara dois manifestos integralmente validados, sem depender da ordem das linhas.
pub fn compare_manifests(
    version: &str,
    previous: &[u8],
    current: &[u8],
) -> Result<Comparison, ComparisonError> {
    if version != SCHEMA_VERSION {
        return Err(ComparisonError::UnsupportedVersion);
    }
    let previous = parse_manifest(version, previous).map_err(ComparisonError::Previous)?;
    let current = parse_manifest(version, current).map_err(ComparisonError::Current)?;

    // A unicidade já foi verificada pelo parser; a comparação usa apenas identidades canónicas.
    let previous: BTreeMap<_, _> = previous
        .iter()
        .map(|reference| (reference.identifier(), reference.sha256()))
        .collect();
    let mut result = Comparison::default();
    for reference in &current {
        match previous.get(reference.identifier()) {
            None => result.added += 1,
            Some(digest) if *digest == reference.sha256() => result.unchanged += 1,
            Some(_) => result.changed += 1,
        }
    }
    result.removed = previous.len() - result.changed - result.unchanged;
    Ok(result)
}

/// Formato de transporte: dois manifestos TSV separados por uma linha composta por "---".
pub fn compare_document(version: &str, input: &[u8]) -> Result<Comparison, ComparisonError> {
    if version != SCHEMA_VERSION {
        return Err(ComparisonError::UnsupportedVersion);
    }
    if input.len() > MAX_COMPARISON_BYTES {
        return Err(ComparisonError::InputTooLarge);
    }

    // Conservar os bytes originais de cada manifesto para aplicar os seus limites e regras.
    let mut offset = 0;
    let mut separator = None;
    for line in input.split_inclusive(|byte| *byte == b'\n') {
        if line == b"---\n" || line == b"---\r\n" || line == b"---" {
            if separator.is_some() {
                return Err(ComparisonError::MultipleSeparators);
            }
            separator = Some((offset, offset + line.len()));
        }
        offset += line.len();
    }
    let (start, end) = separator.ok_or(ComparisonError::MissingSeparator)?;
    compare_manifests(version, &input[..start], &input[end..])
}

#[cfg(test)]
mod tests {
    use super::*;

    const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    #[test]
    fn distinguishes_all_four_states() {
        let previous = format!("removed\t{A}\nchanged\t{A}\nunchanged\t{B}");
        let current = format!("unchanged\t{B}\nadded\t{A}\nchanged\t{B}");
        assert_eq!(
            compare_manifests("1", previous.as_bytes(), current.as_bytes()),
            Ok(Comparison {
                added: 1,
                removed: 1,
                changed: 1,
                unchanged: 1,
            })
        );
    }

    #[test]
    fn ignores_line_order_not_identity() {
        let previous = format!("a\t{A}\nb\t{A}");
        let current = format!("b\t{A}\na\t{A}");
        let result = compare_manifests("1", previous.as_bytes(), current.as_bytes()).unwrap();
        assert_eq!(result.unchanged, 2);
        assert_eq!(result.added + result.removed + result.changed, 0);
    }

    #[test]
    fn distinct_identifier_with_same_digest_is_not_unchanged() {
        let previous = format!("a\t{A}");
        let current = format!("b\t{A}");
        let result = compare_manifests("1", previous.as_bytes(), current.as_bytes()).unwrap();
        assert_eq!(result.added, 1);
        assert_eq!(result.removed, 1);
        assert_eq!(result.unchanged, 0);
    }

    #[test]
    fn validates_both_sides() {
        let valid = format!("a\t{A}");
        assert_eq!(
            compare_manifests("1", b"", valid.as_bytes()),
            Err(ComparisonError::Previous(ManifestError::Empty))
        );
        let duplicate = format!("a\t{A}\na\t{B}");
        assert_eq!(
            compare_manifests("1", valid.as_bytes(), duplicate.as_bytes()),
            Err(ComparisonError::Current(
                ManifestError::DuplicateIdentifier { line: 2 }
            ))
        );
    }

    #[test]
    fn preserves_error_chain_for_both_manifests() {
        use crate::ReferenceError;

        let valid = format!("fixture\t{A}");
        let invalid = format!("fixture\t{A}\nbad/id\t{B}");
        for (previous, current) in [(&invalid, &valid), (&valid, &invalid)] {
            let error =
                compare_manifests("1", previous.as_bytes(), current.as_bytes()).unwrap_err();
            if previous == &invalid {
                assert!(matches!(&error, ComparisonError::Previous(_)));
            } else {
                assert!(matches!(&error, ComparisonError::Current(_)));
            }
            let cause = std::error::Error::source(&error).unwrap();
            assert_eq!(
                cause.downcast_ref::<ManifestError>(),
                Some(&ManifestError::InvalidReference {
                    line: 2,
                    source: ReferenceError::InvalidIdentifier,
                })
            );
            assert_eq!(
                cause.source().unwrap().downcast_ref::<ReferenceError>(),
                Some(&ReferenceError::InvalidIdentifier)
            );
        }
        assert!(std::error::Error::source(&ComparisonError::MissingSeparator).is_none());
    }

    #[test]
    fn accepts_lf_and_crlf_transport() {
        for newline in ["\n", "\r\n"] {
            let input = format!("a\t{A}{newline}---{newline}a\t{B}");
            assert_eq!(compare_document("1", input.as_bytes()).unwrap().changed, 1);
        }
    }

    #[test]
    fn rejects_missing_or_repeated_separator() {
        assert_eq!(
            compare_document("1", b"no separator"),
            Err(ComparisonError::MissingSeparator)
        );
        assert_eq!(
            compare_document("1", b"---\n---\n"),
            Err(ComparisonError::MultipleSeparators)
        );
    }

    #[test]
    fn rejects_empty_sections() {
        let input = format!("---\na\t{A}");
        assert_eq!(
            compare_document("1", input.as_bytes()),
            Err(ComparisonError::Previous(ManifestError::Empty))
        );
        let input = format!("a\t{A}\n---");
        assert_eq!(
            compare_document("1", input.as_bytes()),
            Err(ComparisonError::Current(ManifestError::Empty))
        );
    }

    #[test]
    fn applies_total_and_per_manifest_limits() {
        let input = vec![b'x'; MAX_COMPARISON_BYTES + 1];
        assert_eq!(
            compare_document("1", &input),
            Err(ComparisonError::InputTooLarge)
        );
        let input = format!("{}\n---\na\t{A}", "x".repeat(MAX_MANIFEST_BYTES));
        assert_eq!(
            compare_document("1", input.as_bytes()),
            Err(ComparisonError::Previous(ManifestError::InputTooLarge))
        );
    }

    #[test]
    fn rejects_unknown_version() {
        assert_eq!(
            compare_document("2", b""),
            Err(ComparisonError::UnsupportedVersion)
        );
    }
}
