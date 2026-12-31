//! Uma parcela por extensão física, partilhada por todas as filas deste processo.
use super::{WorkspaceError, MAX_SLOTS};
use std::sync::atomic::{AtomicUsize, Ordering};

static USED: AtomicUsize = AtomicUsize::new(0);

pub(super) struct Charge(usize);

impl Charge {
    pub(super) fn acquire(count: usize) -> Result<Self, WorkspaceError> {
        if count == 0 {
            return Err(WorkspaceError::QuotaExceeded);
        }
        // A única invariante partilhada é o contador. O lote entra por inteiro
        // antes do primeiro ficheiro, mesmo com filas em volumes diferentes.
        let mut used = USED.load(Ordering::Relaxed);
        loop {
            let next = used
                .checked_add(count)
                .filter(|&n| n <= MAX_SLOTS)
                .ok_or(WorkspaceError::QuotaExceeded)?;
            match USED.compare_exchange_weak(used, next, Ordering::Relaxed, Ordering::Relaxed) {
                Ok(_) => return Ok(Self(count)),
                Err(observed) => used = observed,
            }
        }
    }

    pub(super) fn take_one(&mut self) -> Result<Self, WorkspaceError> {
        self.0 = self.0.checked_sub(1).ok_or(WorkspaceError::QuotaExceeded)?;
        Ok(Self(1))
    }
}

impl Drop for Charge {
    fn drop(&mut self) {
        if self.0 != 0 {
            USED.fetch_sub(self.0, Ordering::Relaxed);
        }
    }
}
