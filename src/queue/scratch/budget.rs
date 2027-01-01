//! Cada extensão conserva uma reserva nativa até ao fecho do ficheiro.
use super::{WorkspaceError, MAX_SLOTS};
use crate::queue::publication_budget::ledger;
use biolab_native_quota::{reserve, Lease, Pool};

pub(super) struct Charge(Vec<Lease>);

impl Drop for Charge {
    fn drop(&mut self) {
        // take_one transfere também a dívida. Sem Drop, o saldo fica debitado.
        if !self.0.is_empty() {
            // Uma restituição incerta bloqueia o registo ou conserva a dívida.
            let _ = ledger::scratch(self.0.len(), false);
        }
    }
}

impl Charge {
    pub(super) fn acquire(count: usize) -> Result<Self, WorkspaceError> {
        if count == 0 || count > MAX_SLOTS {
            return Err(WorkspaceError::QuotaExceeded);
        }
        let leases = reserve(Pool::Scratch, count).map_err(|_| WorkspaceError::QuotaExceeded)?;
        // Uma única transação para todo o lote, antes do primeiro ficheiro.
        if !ledger::scratch(count, true) {
            return Err(WorkspaceError::QuotaExceeded);
        }
        Ok(Self(leases))
    }

    pub(super) fn take_one(&mut self) -> Result<Self, WorkspaceError> {
        self.0
            .pop()
            .map(|lease| Self(vec![lease]))
            .ok_or(WorkspaceError::QuotaExceeded)
    }
}
