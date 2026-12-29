//! A medição do supervisor conserva a identidade de cada ficheiro.
//! O total correto não compensa uma extensão maior e outra menor.
use super::{ScratchError, MAX_SLOTS, SLOT_BYTES};
use std::collections::BTreeSet;

/// Valor observado no sistema de ficheiros, sem nomes ou conteúdo.
/// Em Windows, identidade na representação de GetFileInformationByHandle.
/// Em Linux, dispositivo e inode da reserva anónima.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Allocation {
    pub volume: u64,
    pub index: u64,
    pub bytes: u64,
}

/// Implementação local do supervisor de confiança, fora do adaptador.
/// Consultar apenas atributos, de forma síncrona, em slots ou delivery,
/// enquanto o respetivo dono conserva o bloqueio.
/// Não ler amostras da fila, do trabalhador ou de um relatório anterior.
#[cfg(windows)]
pub type WindowsMeter = fn(&std::path::Path) -> std::io::Result<Vec<Allocation>>;

#[cfg(any(test, windows))]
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

/// Confrontar a extensão do supervisor com todas as reservas vivas da
/// abertura. Nenhum objeto ou diretório pode ocupar dois lugares na soma.
pub(super) fn joint(
    slots: &[(u64, u64)],
    delivery: Allocation,
    root: (u64, u64),
    directories: [(u64, u64); 2],
) -> Result<(), ScratchError> {
    let count = slots
        .len()
        .checked_add(1)
        .ok_or(ScratchError::AllocationUnconfirmed)?;
    if slots.is_empty() || count > MAX_SLOTS || delivery.bytes != SLOT_BYTES as u64 {
        return Err(ScratchError::AllocationUnconfirmed);
    }
    let mut ids = BTreeSet::new();
    for (volume, index) in slots
        .iter()
        .copied()
        .chain([(delivery.volume, delivery.index), root])
        .chain(directories)
    {
        if volume != root.0 || index == 0 || !ids.insert(index) {
            return Err(ScratchError::AllocationUnconfirmed);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_active_delivery_counts_once_and_cannot_reuse_an_identity_or_another_volume() {
        let slots = (1..MAX_SLOTS as u64).map(|id| (7, id)).collect::<Vec<_>>();
        let current = Allocation {
            volume: 7,
            index: 32,
            bytes: SLOT_BYTES as u64,
        };
        let check =
            |items: &[(u64, u64)], extent| joint(items, extent, (7, 40), [(7, 41), (7, 42)]);
        check(&slots, current).unwrap();
        for row in [
            Allocation {
                index: 0,
                ..current
            },
            Allocation {
                index: 31,
                ..current
            },
            Allocation {
                index: 41,
                ..current
            },
            Allocation {
                index: 42,
                ..current
            },
            Allocation {
                volume: 8,
                ..current
            },
            Allocation {
                bytes: 65_535,
                ..current
            },
            Allocation {
                bytes: 65_537,
                ..current
            },
        ] {
            assert!(check(&slots, row).is_err());
        }
        let mut more = slots.clone();
        more.push((7, 33));
        assert!(check(&more, current).is_err());
        assert!(check(&[(7, 1), (7, 1)], current).is_err());
        assert!(check(&[(8, 1)], current).is_err());
        assert!(check(&[], current).is_err());
    }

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
