//! Prova privada da testemunha do eco. Só entra pelos canais originais
//! do filho, depois de observado o fim da árvore e libertada a reserva.
use super::{delivery, DeliveryChoice};
use crate::queue::scratch::echo::{REQUIREMENTS, SLOT_BYTES};
use std::io::{self, Read};

#[derive(Debug, PartialEq, Eq)]
pub(super) enum NativeEnd {
    Delivered(DeliveryChoice),
    SupervisorLost,
}

fn incomplete() -> io::Error {
    io::Error::other("árvore ou quota do eco por confirmar")
}

fn read_u32(source: &mut impl Read) -> io::Result<u32> {
    let mut bytes = [0; 4];
    source.read_exact(&mut bytes)?;
    Ok(u32::from_be_bytes(bytes))
}

impl NativeEnd {
    pub(super) fn read(source: &mut impl Read, expected: &[u8]) -> io::Result<Self> {
        let mut magic = [0; 4];
        source.read_exact(&mut magic)?;
        let mut notice = [0; 21];
        let size = match expected {
            [b'R', ..] if expected.len() == 5 => 5,
            [b'S' | delivery::TAG, ..] if expected.len() == 21 => 21,
            _ => return Err(incomplete()),
        };
        source.read_exact(&mut notice[..size])?;
        if &magic != b"BLT1" || &notice[..size] != expected {
            return Err(incomplete());
        }
        let mut record = [0; 4];
        source.read_exact(&mut record)?;
        let [action, platform, observed, remaining] = record;
        let native = match (platform, observed) {
            (b'L', 2) => cfg!(target_os = "linux"),
            (b'W', 3) => cfg!(windows),
            _ => false,
        };
        let memory = u64::from(read_u32(source)?);
        let extent = read_u32(source)? as usize;
        let retained = read_u32(source)?;
        if !native
            || remaining != 0
            || memory != REQUIREMENTS.memory_mib * 1024 * 1024
            || extent != SLOT_BYTES
            || retained != 0
            || source.read(&mut [0])? != 0
        {
            return Err(incomplete());
        }
        match (notice[0], action) {
            (delivery::TAG, b'G') => Ok(Self::Delivered(DeliveryChoice::Continue)),
            (delivery::TAG, b'C') => Ok(Self::Delivered(DeliveryChoice::Cancel)),
            (b'S' | b'R', b'K') => Ok(Self::SupervisorLost),
            _ => Err(incomplete()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn report(tag: u8, action: u8) -> (Vec<u8>, Vec<u8>) {
        let mut notice = vec![tag, 0, 0, 3, 233];
        if tag != b'R' {
            notice.extend(1u128.to_be_bytes());
        }
        let mut proof = b"BLT1".to_vec();
        proof.extend_from_slice(&notice);
        proof.push(action);
        proof.extend_from_slice(if cfg!(windows) { b"W\x03" } else { b"L\x02" });
        proof.push(0);
        proof.extend((128u32 * 1024 * 1024).to_be_bytes());
        proof.extend(65_536u32.to_be_bytes());
        proof.extend(0u32.to_be_bytes());
        (notice, proof)
    }

    #[test]
    fn tree_receipts_require_the_exact_scope_platform_and_both_resource_readings() {
        for (tag, action, end) in [
            (b'D', b'G', NativeEnd::Delivered(DeliveryChoice::Continue)),
            (b'D', b'C', NativeEnd::Delivered(DeliveryChoice::Cancel)),
            (b'S', b'K', NativeEnd::SupervisorLost),
            (b'R', b'K', NativeEnd::SupervisorLost),
        ] {
            let (notice, proof) = report(tag, action);
            assert_eq!(
                NativeEnd::read(&mut proof.as_slice(), &notice).unwrap(),
                end
            );
            for offset in 0..proof.len() {
                let mut changed = proof.clone();
                changed[offset] ^= 1;
                assert!(NativeEnd::read(&mut changed.as_slice(), &notice).is_err());
                assert!(NativeEnd::read(&mut &proof[..offset], &notice).is_err());
            }
            let mut doubled = proof.clone();
            doubled.extend(proof);
            assert!(NativeEnd::read(&mut doubled.as_slice(), &notice).is_err());
        }
    }

    #[test]
    fn a_valid_receipt_for_another_end_or_another_delivery_never_confirms_the_tree() {
        for (tag, action) in [(b'D', b'K'), (b'S', b'C'), (b'R', b'G')] {
            let (notice, proof) = report(tag, action);
            assert!(NativeEnd::read(&mut proof.as_slice(), &notice).is_err());
        }
        let (mut notice, proof) = report(b'D', b'G');
        notice[20] = 2;
        assert!(NativeEnd::read(&mut proof.as_slice(), &notice).is_err());
        let (notice, mut proof) = report(b'S', b'K');
        proof[26..28].copy_from_slice(if cfg!(windows) { b"L\x02" } else { b"W\x03" });
        assert!(NativeEnd::read(&mut proof.as_slice(), &notice).is_err());
    }
}
