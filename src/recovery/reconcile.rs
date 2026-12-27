//! Uma única publicação para retomas e limpezas terminais. Só as guardas
//! originais permitem chegar aqui. A fila não guarda recibos de processos.

use super::{CustodyRecovery, PendingFinish, ReleaseError, ReleasedAttempt};
use crate::queue::{
    InterruptedAttempt, ProcessCleanup, Queue, QueueError, RecoveryError, MAX_JOBS,
};
use crate::workspace::WorkspaceError;
use std::collections::HashSet;
use std::sync::Arc;

impl ReleasedAttempt {
    pub(super) fn observation(&self) -> (&InterruptedAttempt, ProcessCleanup) {
        let cleanup = if self.site.still_absent() {
            ProcessCleanup::ConfirmedEmpty
        } else {
            ProcessCleanup::Unconfirmed
        };
        (&self.attempt, cleanup)
    }
}

impl Queue {
    /// Reconcilia uma seleção explícita na fila com áreas. A ordem de remoção
    /// é a das retomas e depois a das limpezas terminais. Uma falha física
    /// pode deixar áreas já removidas. Conservar todas as guardas, voltar a
    /// inspecionar e obter novas observações antes de outro pedido.
    pub fn reconcile_custodied(
        &mut self,
        retries: Vec<(CustodyRecovery<'_>, ProcessCleanup)>,
        finishes: Vec<(PendingFinish<'_>, ProcessCleanup)>,
    ) -> Result<(), ReleaseError> {
        if !self.is_tracked() {
            return Err(QueueError::BindingMismatch.into());
        }
        self.apply_custody_batch(retries, finishes)
    }

    fn validate_finishes(
        &self,
        finishes: &[(PendingFinish<'_>, ProcessCleanup)],
    ) -> Result<HashSet<u64>, ReleaseError> {
        let mut ids = HashSet::with_capacity(finishes.len());
        for (pending, tree) in finishes {
            if !Arc::ptr_eq(self.opening(), &pending.opening) {
                return Err(ReleaseError::Observation(RecoveryError::DifferentOpening));
            }
            tree.require_empty().map_err(ReleaseError::Observation)?;
            let guard = &pending.owner.guard;
            guard.check_terminal(self)?;
            if !ids.insert(guard.running.id) {
                return Err(QueueError::DuplicateOutcome.into());
            }
        }
        Ok(ids)
    }

    pub(super) fn apply_custody_batch(
        &mut self,
        retries: Vec<(CustodyRecovery<'_>, ProcessCleanup)>,
        finishes: Vec<(PendingFinish<'_>, ProcessCleanup)>,
    ) -> Result<(), ReleaseError> {
        if retries.len().saturating_add(finishes.len()) > MAX_JOBS {
            return Err(QueueError::Full.into());
        }
        let selected = self
            .validate_requeue(
                retries
                    .iter()
                    .map(|(pending, tree)| (&pending.attempt, *tree)),
            )
            .map_err(ReleaseError::Observation)?;
        let terminal = self.validate_finishes(&finishes)?;
        if !selected.is_disjoint(&terminal) {
            return Err(QueueError::DuplicateOutcome.into());
        }
        for (pending, _) in &retries {
            let guard = &pending.owner.guard;
            guard.check_binding(self)?;
            guard.custody.check_release(&guard.workspace, &guard.plan)?;
        }
        for (pending, _) in &finishes {
            let guard = &pending.owner.guard;
            guard.custody.check_discard(&guard.workspace, &guard.plan)?;
        }
        self.check_document()?;

        // Cada remoção volta a conferir a identidade e o inventário original.
        // Uma saída parcial só é descartável no percurso terminal.
        let mut receipts = Vec::with_capacity(retries.len());
        let mut sites = Vec::with_capacity(finishes.len());
        for (pending, tree) in retries {
            receipts.push(pending.release_checked(tree)?);
        }
        for (pending, _) in finishes {
            let guard = &mut pending.owner.guard;
            sites.push(guard.custody.discard(&mut guard.workspace, &guard.plan)?);
        }

        if !sites.iter().all(|site| site.still_absent()) {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        let retries = self
            .validate_requeue(receipts.iter().map(ReleasedAttempt::observation))
            .map_err(ReleaseError::Observation)?;
        self.commit_reconciliation(&retries, &terminal)
            .map_err(|error| {
                if terminal.is_empty() {
                    ReleaseError::Observation(error.into())
                } else {
                    ReleaseError::Queue(error)
                }
            })
    }
}
