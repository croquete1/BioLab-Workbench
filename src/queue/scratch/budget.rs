//! Cada extensão conserva uma reserva nativa até ao fecho do ficheiro.
use super::{WorkspaceError, MAX_SLOTS};
use biolab_native_quota::{reserve, Lease, Pool};

pub(super) struct Charge(Vec<Lease>);

impl Charge {
    pub(super) fn acquire(count: usize) -> Result<Self, WorkspaceError> {
        if count == 0 || count > MAX_SLOTS || !crate::queue::publication_budget::ledger::available()
        {
            return Err(WorkspaceError::QuotaExceeded);
        }
        reserve(Pool::Scratch, count)
            .map(Self)
            .map_err(|_| WorkspaceError::QuotaExceeded)
    }

    pub(super) fn take_one(&mut self) -> Result<Self, WorkspaceError> {
        self.0
            .pop()
            .map(|lease| Self(vec![lease]))
            .ok_or(WorkspaceError::QuotaExceeded)
    }
}
