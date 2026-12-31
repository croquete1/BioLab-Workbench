//! Reserva conjunta dos documentos privados em vias de publicação.
use super::{history::MAX_HISTORY_BYTES, MAX_TRACKED_BYTES};
use std::sync::Mutex;

// Um histórico e dois documentos completos. Cada candidato, mesmo vazio,
// ocupa pelo menos uma unidade. A unidade não mede os blocos do volume.
const UNIT: usize = 64 * 1024;
const LIMIT: usize = MAX_HISTORY_BYTES + 2 * MAX_TRACKED_BYTES;
static ACTIVE: Mutex<usize> = Mutex::new(0);

pub(super) struct Reservation<'a> {
    pool: &'a Mutex<usize>,
    charge: usize,
    pub(super) bound: usize,
}

pub(super) fn reserve(bytes: usize) -> Option<Reservation<'static>> {
    acquire(&ACTIVE, bytes)
}

fn acquire(pool: &Mutex<usize>, bound: usize) -> Option<Reservation<'_>> {
    let charge = bound.max(1).checked_next_multiple_of(UNIT)?;
    let mut used = pool.lock().ok()?;
    *used = used.checked_add(charge).filter(|&n| n <= LIMIT)?;
    Some(Reservation {
        pool,
        charge,
        bound,
    })
}

impl Drop for Reservation<'_> {
    fn drop(&mut self) {
        if let Ok(mut used) = self.pool.lock() {
            *used -= self.charge;
        }
    }
}

#[cfg(test)]
pub(super) fn check_contention() {
    let pool = Mutex::new(0);
    assert!(acquire(&pool, usize::MAX).is_none());
    let history = acquire(&pool, MAX_HISTORY_BYTES).unwrap();
    let queue = acquire(&pool, MAX_TRACKED_BYTES).unwrap();
    let gate = std::sync::Barrier::new(2);
    let race = || {
        gate.wait();
        acquire(&pool, MAX_TRACKED_BYTES)
    };
    let (a, b) = std::thread::scope(|scope| {
        let other = scope.spawn(race);
        (race(), other.join().unwrap())
    });
    assert_ne!(a.is_some(), b.is_some());
    assert!(acquire(&pool, 0).is_none());
    drop((a, b, queue, history));
    let empty = acquire(&pool, 0).unwrap();
    assert!(acquire(&pool, LIMIT - UNIT + 1).is_none());
    drop(empty);
    assert!(acquire(&pool, LIMIT).is_some());
}
