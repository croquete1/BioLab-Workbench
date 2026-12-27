//! Uma única publicação para retomas e limpezas terminais. Só as guardas
//! originais permitem chegar aqui. A fila não guarda recibos de processos.

use super::{CustodyRecovery, PendingFinish, ReconcileAction, ReleaseError, ReleasedAttempt};
use crate::queue::{
    InterruptedAttempt, ProcessCleanup, Queue, QueueError, RecoveryError, MAX_JOBS,
};
use crate::workspace::{RemovalProgress, WorkspaceError};
use std::collections::HashSet;
use std::sync::Arc;

impl super::GuardedAttempt {
    fn check_selection(
        &self,
        action: ReconcileAction,
        continuation: Option<RemovalProgress>,
    ) -> Result<(), WorkspaceError> {
        if let Some(expected) = continuation {
            let actual = self
                .custody
                .remaining(&self.workspace, &self.plan, action)?;
            if actual != expected {
                return Err(WorkspaceError::IdentityChanged);
            }
            return Ok(());
        }
        self.check_inventory(action)
    }
}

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
            guard.check_selection(ReconcileAction::Retry, pending.continuation)?;
        }
        for (pending, _) in &finishes {
            let guard = &pending.owner.guard;
            guard.check_selection(ReconcileAction::Finish, pending.continuation)?;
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
            let site = if pending.continuation.is_some() {
                guard.custody.continue_removal(
                    &mut guard.workspace,
                    &guard.plan,
                    ReconcileAction::Finish,
                )?
            } else {
                guard.custody.discard(&mut guard.workspace, &guard.plan)?
            };
            sites.push((site, pending.owner));
        }

        if !sites.iter().all(|(site, _)| site.still_absent()) {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        let retries = self
            .validate_requeue(receipts.iter().map(ReleasedAttempt::observation))
            .map_err(ReleaseError::Observation)?;
        let result = self.commit_reconciliation(&retries, &terminal);
        if matches!(result, Ok(()) | Err(QueueError::DurabilityUncertain(_))) {
            for receipt in receipts {
                receipt.note_retry();
            }
            for (site, owner) in sites {
                let id = owner.attempt_id().job_id;
                owner.note_finish(
                    self.get(id).expect("tentativa terminal conferida").state,
                    site,
                );
            }
        }
        result.map_err(|error| {
            if terminal.is_empty() {
                ReleaseError::Observation(error.into())
            } else {
                ReleaseError::Queue(error)
            }
        })
    }
}
