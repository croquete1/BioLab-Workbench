//! A medição do supervisor conserva a identidade de cada ficheiro.
//! O total correto não compensa uma extensão maior e outra menor.
use super::{ScratchError, MAX_SLOTS, SLOT_BYTES};
use std::collections::BTreeSet;

/// Valor observado no sistema de ficheiros, sem nomes ou conteúdo.
/// Identidade na representação de GetFileInformationByHandle.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Allocation {
    pub volume: u64,
    pub index: u64,
    pub bytes: u64,
}

/// Implementação local do supervisor de confiança, fora do adaptador.
/// Consultar apenas atributos, de forma síncrona, sob o bloqueio da raiz.
/// Não ler amostras da fila, do trabalhador ou de um relatório anterior.
#[cfg(windows)]
pub type WindowsMeter = fn(&std::path::Path) -> std::io::Result<Vec<Allocation>>;

pub(super) fn compare(
    actual: &[Allocation],
    expected: impl Iterator<Item = (u64, u64)>,
) -> Result<(), ScratchError> {
    if actual.is_empty() || actual.len() > MAX_SLOTS {
        return Err(ScratchError::AllocationUnconfirmed);
    }
    let mut ids = BTreeSet::new();
    for id in expected {
        if !ids.insert(id) || ids.len() > MAX_SLOTS {
            return Err(ScratchError::AllocationUnconfirmed);
        }
    }
    if ids.len() != actual.len()
        || actual.iter().any(|entry| {
            entry.bytes != SLOT_BYTES as u64 || !ids.remove(&(entry.volume, entry.index))
        })
    {
        return Err(ScratchError::AllocationUnconfirmed);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn allocation_coverage_is_exact_per_object_even_when_totals_agree() {
        let first = Allocation {
            volume: 7,
            index: 1,
            bytes: SLOT_BYTES as u64,
        };
        let second = Allocation { index: 2, ..first };
        let ids = [(7, 1), (7, 2)];
        compare(&[second, first], ids.into_iter()).unwrap();
        for wrong in [
            vec![],
            vec![first],
            vec![first, first],
            vec![first, second, first],
            vec![first, Allocation { index: 3, ..second }],
            vec![
                first,
                Allocation {
                    volume: 6,
                    ..second
                },
            ],
            vec![
                first,
                Allocation {
                    bytes: u64::MAX,
                    ..second
                },
            ],
            vec![
                Allocation {
                    bytes: first.bytes - 1,
                    ..first
                },
                Allocation {
                    bytes: second.bytes + 1,
                    ..second
                },
            ],
        ] {
            assert!(compare(&wrong, ids.into_iter()).is_err());
        }
        assert!(compare(&[first], [(7, 1), (7, 1)].into_iter()).is_err());
        let oversized: Vec<_> = (0..=MAX_SLOTS as u64)
            .map(|index| Allocation { index, ..first })
            .collect();
        assert!(compare(&oversized, oversized.iter().map(|a| (a.volume, a.index))).is_err());
    }
}
