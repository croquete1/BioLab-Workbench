//! Comparação de referências declaradas, sem verificar os conteúdos associados.

use crate::manifest::{parse_borrowed, BorrowedReference, ManifestError, MAX_MANIFEST_BYTES};
use crate::{EvidenceReference, SCHEMA_VERSION};
use std::{cmp::Ordering, fmt};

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

/// Estado de uma identidade declarada na união dos dois manifestos.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ChangeState {
    Added,
    Removed,
    Changed,
    Unchanged,
}

impl ChangeState {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Added => "added",
            Self::Removed => "removed",
            Self::Changed => "changed",
            Self::Unchanged => "unchanged",
        }
    }
}

/// Digests declarados, não hashes calculados nem conteúdo verificado.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ComparisonEntry {
    pub identifier: String,
    pub state: ChangeState,
    pub previous_sha256: Option<String>,
    pub current_sha256: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ComparisonDetails {
    pub counts: Comparison,
    pub entries: Vec<ComparisonEntry>,
}

type BorrowedPair<'a, 'b> = (Vec<BorrowedReference<'a>>, Vec<BorrowedReference<'b>>);

fn parse_pair<'a, 'b>(
    version: &str,
    previous: &'a [u8],
    current: &'b [u8],
) -> Result<BorrowedPair<'a, 'b>, ComparisonError> {
    if version != SCHEMA_VERSION {
        return Err(ComparisonError::UnsupportedVersion);
    }
    let previous = parse_borrowed(version, previous).map_err(ComparisonError::Previous)?;
    let current = parse_borrowed(version, current).map_err(ComparisonError::Current)?;

    Ok((previous, current))
}

/// Uma classificação comum evita que os detalhes e as contagens divirjam.
fn compare_validated(
    previous: &mut [BorrowedReference<'_>],
    current: &mut [BorrowedReference<'_>],
    mut visit: impl FnMut(&str, ChangeState, Option<&str>, Option<&str>),
) -> Comparison {
    // Ambos os lados foram validados integralmente. Ordenar apenas referências
    // emprestadas, sem criar uma árvore temporária nem copiar identificadores.
    previous.sort_unstable_by(|left, right| left.identifier.cmp(right.identifier));
    current.sort_unstable_by(|left, right| left.identifier.cmp(right.identifier));
    let (mut i, mut j) = (0, 0);
    let mut result = Comparison::default();
    // Comparar uma vez por par; a cauda restante já está ordenada.
    while let (Some(old), Some(new)) = (previous.get(i), current.get(j)) {
        match old.identifier.cmp(new.identifier) {
            Ordering::Equal => {
                let state = if old.sha256 == new.sha256 {
                    result.unchanged += 1;
                    ChangeState::Unchanged
                } else {
                    result.changed += 1;
                    ChangeState::Changed
                };
                visit(new.identifier, state, Some(old.sha256), Some(new.sha256));
                i += 1;
                j += 1;
            }
            Ordering::Less => {
                result.removed += 1;
                visit(old.identifier, ChangeState::Removed, Some(old.sha256), None);
                i += 1;
            }
            Ordering::Greater => {
                result.added += 1;
                visit(new.identifier, ChangeState::Added, None, Some(new.sha256));
                j += 1;
            }
        }
    }
    result.removed += previous.len() - i;
    for old in &previous[i..] {
        visit(old.identifier, ChangeState::Removed, Some(old.sha256), None);
    }
    result.added += current.len() - j;
    for new in &current[j..] {
        visit(new.identifier, ChangeState::Added, None, Some(new.sha256));
    }
    result
}

/// Compara dois manifestos integralmente validados, sem depender da ordem das linhas.
pub fn compare_manifests(
    version: &str,
    previous: &[u8],
    current: &[u8],
) -> Result<Comparison, ComparisonError> {
    let (mut previous, mut current) = parse_pair(version, previous, current)?;
    Ok(compare_validated(
        &mut previous,
        &mut current,
        |_, _, _, _| {},
    ))
}

/// Devolve uma entrada por identidade, em ordem canónica, com ambos os digests.
pub fn describe_comparison(
    version: &str,
    previous: &[u8],
    current: &[u8],
) -> Result<ComparisonDetails, ComparisonError> {
    let (mut previous, mut current) = parse_pair(version, previous, current)?;
    Ok(describe_validated(&mut previous, &mut current))
}

fn describe_validated(
    previous: &mut [BorrowedReference<'_>],
    current: &mut [BorrowedReference<'_>],
) -> ComparisonDetails {
    // A união tem pelo menos tantas entradas como o maior manifesto.
    let mut entries = Vec::with_capacity(previous.len().max(current.len()));
    let counts = compare_validated(previous, current, |identifier, state, old, new| {
        entries.push(ComparisonEntry {
            identifier: identifier.to_owned(),
            state,
            previous_sha256: old.map(str::to_owned),
            current_sha256: new.map(str::to_owned),
        });
    });
    ComparisonDetails { counts, entries }
}

fn split_document<'a>(
    version: &str,
    input: &'a [u8],
) -> Result<(&'a [u8], &'a [u8]), ComparisonError> {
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
    Ok((&input[..start], &input[end..]))
}

/// Formato de transporte: dois manifestos TSV separados por uma linha composta por "---".
pub fn compare_document(version: &str, input: &[u8]) -> Result<Comparison, ComparisonError> {
    let (previous, current) = split_document(version, input)?;
    compare_manifests(version, previous, current)
}

/// Usa exatamente o mesmo formato e limites de transporte da comparação por contagens.
pub fn describe_document(
    version: &str,
    input: &[u8],
) -> Result<ComparisonDetails, ComparisonError> {
    let (previous, current) = split_document(version, input)?;
    describe_comparison(version, previous, current)
}

/// Duas descrições da mesma leitura validada, mantendo a ordem do lado atual.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ManifestPairDetails {
    pub current: Vec<EvidenceReference>,
    pub comparison: ComparisonDetails,
}

pub fn describe_pair(version: &str, input: &[u8]) -> Result<ManifestPairDetails, ComparisonError> {
    let (previous, current) = split_document(version, input)?;
    let (mut previous, mut current) = parse_pair(version, previous, current)?;
    // A descrição do lado atual conserva a ordem de entrada antes da fusão.
    let original = current
        .iter()
        .copied()
        .map(EvidenceReference::from)
        .collect();
    let comparison = describe_validated(&mut previous, &mut current);
    Ok(ManifestPairDetails {
        current: original,
        comparison,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    #[test]
    fn merge_matches_all_subsets_and_tail_boundaries() {
        let identifiers = ["a", "a-long", "a-long-2", "b", "b-2", "z"];
        let limit = 1_usize << identifiers.len();
        for old_mask in 0..limit {
            for new_mask in 0..limit {
                let mut previous = Vec::new();
                let mut current = Vec::new();
                let mut counts = Comparison::default();
                let mut entries = Vec::new();
                for (i, &identifier) in identifiers.iter().enumerate() {
                    let old = (old_mask & (1 << i) != 0).then_some(A);
                    let new = (new_mask & (1 << i) != 0)
                        .then_some(if i % 2 == 0 { A } else { B });
                    if let Some(sha256) = old {
                        previous.push(BorrowedReference { identifier, sha256 });
                    }
                    if let Some(sha256) = new {
                        current.push(BorrowedReference { identifier, sha256 });
                    }
                    let state = match (old, new) {
                        (None, None) => continue,
                        (None, Some(_)) => {
                            counts.added += 1;
                            ChangeState::Added
                        }
                        (Some(_), None) => {
                            counts.removed += 1;
                            ChangeState::Removed
                        }
                        (Some(a), Some(b)) if a == b => {
                            counts.unchanged += 1;
                            ChangeState::Unchanged
                        }
                        (Some(_), Some(_)) => {
                            counts.changed += 1;
                            ChangeState::Changed
                        }
                    };
                    entries.push(ComparisonEntry {
                        identifier: identifier.to_owned(),
                        state,
                        previous_sha256: old.map(str::to_owned),
                        current_sha256: new.map(str::to_owned),
                    });
                }
                // O oráculo percorre a união canónica; os dados chegam em ordem inversa.
                previous.reverse();
                current.reverse();
                let report = describe_validated(&mut previous, &mut current);
                assert_eq!(report.counts, counts);
                assert_eq!(report.entries, entries);
                assert_eq!(
                    compare_validated(&mut previous, &mut current, |_, _, _, _| {}),
                    counts
                );
            }
        }
    }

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
    fn details_match_counts_and_preserve_both_digests() {
        let previous = format!("removed\t{A}\nchanged\t{A}\nunchanged\t{B}");
        let current = format!("unchanged\t{B}\nadded\t{A}\nchanged\t{B}");
        let report = describe_comparison("1", previous.as_bytes(), current.as_bytes()).unwrap();
        assert_eq!(
            report.counts,
            compare_manifests("1", previous.as_bytes(), current.as_bytes()).unwrap()
        );
        let entries: Vec<_> = report
            .entries
            .iter()
            .map(|entry| {
                (
                    entry.identifier.as_str(),
                    entry.state,
                    entry.previous_sha256.as_deref(),
                    entry.current_sha256.as_deref(),
                )
            })
            .collect();
        assert_eq!(
            entries,
            [
                ("added", ChangeState::Added, None, Some(A)),
                ("changed", ChangeState::Changed, Some(A), Some(B)),
                ("removed", ChangeState::Removed, Some(A), None),
                ("unchanged", ChangeState::Unchanged, Some(B), Some(B)),
            ]
        );
        let reordered = format!("changed\t{A}\nunchanged\t{B}\nremoved\t{A}");
        assert_eq!(
            describe_comparison("1", reordered.as_bytes(), current.as_bytes()),
            Ok(report)
        );
    }

    #[test]
    fn merge_preserves_canonical_details_and_original_current_order() {
        let previous = [format!("b\t{A}"), format!("d\t{A}"), format!("f\t{B}")];
        let current = [format!("a\t{A}"), format!("d\t{B}"), format!("f\t{B}")];
        let expected = describe_comparison(
            "1",
            previous.join("\n").as_bytes(),
            current.join("\n").as_bytes(),
        )
        .unwrap();
        assert_eq!(
            expected.counts,
            Comparison {
                added: 1,
                removed: 1,
                changed: 1,
                unchanged: 1,
            }
        );
        let permutations = [
            [0, 1, 2],
            [0, 2, 1],
            [1, 0, 2],
            [1, 2, 0],
            [2, 0, 1],
            [2, 1, 0],
        ];
        for left in permutations {
            for right in permutations {
                let old = left.map(|i| previous[i].as_str()).join("\n");
                let new = right.map(|i| current[i].as_str()).join("\n");
                let input = format!("{old}\n---\n{new}");
                let pair = describe_pair("1", input.as_bytes()).unwrap();
                assert_eq!(pair.comparison, expected);
                assert_eq!(
                    pair.current,
                    crate::manifest::parse_manifest("1", new.as_bytes()).unwrap()
                );
                assert_eq!(
                    compare_document("1", input.as_bytes()).unwrap(),
                    expected.counts
                );
            }
        }
    }

    #[test]
    fn description_and_counts_reject_the_same_invalid_inputs() {
        let valid = format!("a\t{A}\n");
        let duplicate = format!("{valid}a\t{B}\n");
        for input in [
            b"---\n---".to_vec(),
            b"no separator".to_vec(),
            format!("---\n{valid}").into_bytes(),
            format!("{valid}---\n{duplicate}").into_bytes(),
            format!("{duplicate}---\n{valid}").into_bytes(),
            vec![b'x'; MAX_COMPARISON_BYTES + 1],
        ] {
            assert_eq!(
                describe_document("1", &input).unwrap_err(),
                compare_document("1", &input).unwrap_err()
            );
        }
    }

    #[test]
    fn description_contains_at_most_the_union_of_two_full_manifests() {
        let previous: String = (0..256).map(|i| format!("old-{i}\t{A}\n")).collect();
        let current: String = (0..256).map(|i| format!("new-{i}\t{B}\n")).collect();
        let report = describe_comparison("1", previous.as_bytes(), current.as_bytes()).unwrap();
        assert_eq!(report.entries.len(), 512);
        assert_eq!(report.counts.added, 256);
        assert_eq!(report.counts.removed, 256);
        assert_eq!(report.counts.changed + report.counts.unchanged, 0);
        assert!(report
            .entries
            .windows(2)
            .all(|pair| pair[0].identifier < pair[1].identifier));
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
