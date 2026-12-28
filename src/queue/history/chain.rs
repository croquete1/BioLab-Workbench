//! Conferir a referência conservada passo a passo, sem abrir a fila atual.
//! Uma fotografia final coincidente não implica que as decisões coincidiram.
use super::{
    files::Input, protocol::BOUNDARY, AttemptHistory, ComparisonKind, HistoryError, RecoveryHistory,
};
use std::path::Path;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ChainRelation {
    Identical,
    Extended,
    Shorter,
    DifferentInitial,
    DifferentDecision,
    DifferentSnapshot,
}

impl ChainRelation {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Identical => "identical",
            Self::Extended => "extended",
            Self::Shorter => "shorter",
            Self::DifferentInitial => "different_initial",
            Self::DifferentDecision => "different_decision",
            Self::DifferentSnapshot => "different_snapshot",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AttemptDifference {
    pub reference: AttemptHistory,
    pub evidence: AttemptHistory,
}

#[derive(Debug, PartialEq, Eq)]
pub struct ChainReview {
    pub relation: ChainRelation,
    pub reference_steps: usize,
    pub evidence_steps: usize,
    /// Sem fotografia inicial comum, as tentativas não são emparelhadas.
    pub common_steps: Option<usize>,
    pub changes: Option<Vec<AttemptDifference>>,
    pub last_snapshot: ComparisonKind,
}

// Usar só os corpos já validados por decode. O cabeçalho conta os passos,
// todos os outros bytes, incluindo a ordem dos pares e cada LF, contam.
pub(super) fn relation(reference: &str, evidence: &str) -> (ChainRelation, Option<usize>) {
    use ChainRelation::*;
    let mut left = reference.split(BOUNDARY);
    let mut right = evidence.split(BOUNDARY);
    if left.next() != right.next() {
        return (DifferentInitial, None);
    }
    let mut common = 0;
    let kind = loop {
        match (left.next(), right.next()) {
            (None, None) => break Identical,
            (None, Some(_)) => break Extended,
            (Some(_), None) => break Shorter,
            (Some(a), Some(b)) if a == b => common += 1,
            (Some(a), Some(b)) => {
                if a.lines().next() != b.lines().next() {
                    break DifferentDecision;
                }
                break DifferentSnapshot;
            }
        }
    };
    (kind, Some(common))
}

/// Comparar dois ficheiros privados, completos e do mesmo contexto declarado.
/// Não observa áreas, não autentica a referência nem determina a ordem real.
pub fn review_recovery_chain(
    reference: &Path,
    evidence: &Path,
) -> Result<ChainReview, HistoryError> {
    let before = Input::load(reference)?;
    let (first, prefix) = RecoveryHistory::decode(&before.bytes)?;
    let root = first.snapshot.tracking.root;
    before.verify(root)?;
    let after = Input::outside(evidence, root)?;
    let (last, body) = RecoveryHistory::decode(&after.bytes)?;
    let last_snapshot = first.compare_last(&last)?.kind;
    let (relation, common_steps) = relation(prefix, body);
    // A primeira fotografia determina todas as tentativas. Nenhuma decisão
    // do formato v1 pode acrescentar uma tentativa ou alterar a sua ordem.
    let changes = common_steps.map(|_| {
        first
            .attempts()
            .iter()
            .zip(last.attempts())
            .filter(|(a, b)| a != b)
            .map(|(&reference, &evidence)| AttemptDifference {
                reference,
                evidence,
            })
            .collect()
    });
    before.verify(root)?;
    after.verify(root)?;
    Ok(ChainReview {
        relation,
        reference_steps: first.steps().len(),
        evidence_steps: last.steps().len(),
        common_steps,
        changes,
        last_snapshot,
    })
}
