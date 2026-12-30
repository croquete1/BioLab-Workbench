//! Um supervisor já recolhido não recebe uma segunda decisão. Só a abertura
//! que observou a saída pode esperar pela árvore sem perder as outras reservas.
use super::{
    Completion, EchoAttempt, EchoOutcome, EchoQueue, FixtureReceipt, Phase, ProcessCleanup, Reply,
    ScratchError, State,
};
use crate::queue::RecoveryError;
use std::process::ExitStatus;
use std::time::{Duration, Instant};

#[derive(Clone, Copy, PartialEq, Eq)]
enum End {
    Delivery {
        started: Instant,
        elapsed: Duration,
        reply: Reply,
    },
    Cancel {
        started: Instant,
        elapsed: Duration,
    },
    Interrupted,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) struct PendingExit {
    deadline: Instant,
    exit: ExitStatus,
    end: End,
}

impl PendingExit {
    fn verify(&self, now: Instant) -> Result<(), ScratchError> {
        if now >= self.deadline {
            return Err(RecoveryError::CleanupUnconfirmed.into());
        }
        Ok(())
    }

    fn result(self) -> (State, Reply) {
        match self.end {
            End::Delivery { reply, .. } => (State::Interrupted, reply),
            End::Cancel { .. } => (State::Cancelled, Reply::NotExpected),
            End::Interrupted => (State::Interrupted, Reply::NotExpected),
        }
    }

    fn report(self, receipt: FixtureReceipt, confirmed: Instant) -> Option<EchoOutcome> {
        let (started, elapsed) = match self.end {
            End::Cancel { started, elapsed }
            | End::Delivery {
                started, elapsed, ..
            } => (started, elapsed),
            End::Interrupted => return None,
        };
        let mut row = EchoOutcome::observed(receipt, self.exit, elapsed);
        row.tree_recheck = Some(confirmed.duration_since(started));
        Some(row)
    }
}

impl EchoAttempt {
    /// Só é verdadeiro depois de verificar os dois canais e a saída nativa.
    pub fn awaiting_tree(&self) -> bool {
        matches!(self.phase, Phase::AwaitingTree(_))
    }

    fn retain_exit(&mut self, pending: PendingExit) -> Result<(), ScratchError> {
        self.phase = Phase::Sealed;
        pending.verify(Instant::now())?;
        self.phase = Phase::AwaitingTree(pending);
        Ok(())
    }
}

impl EchoQueue {
    pub(super) fn has_delivery(&self, attempt: &EchoAttempt) -> bool {
        self.shared
            .as_ref()
            .is_some_and(|shared| shared.issued_to(attempt.id()))
    }

    pub(super) fn await_delivery_tree(
        &mut self,
        attempt: &mut EchoAttempt,
        started: Instant,
        deadline: Instant,
        completion: Completion<'_>,
        elapsed: Duration,
    ) -> Result<(), ScratchError> {
        let (exit, end) = match completion {
            Completion::Cancelled(exit) => (exit, End::Cancel { started, elapsed }),
            Completion::Exited { exit, .. } => {
                let (_, reply) = completion.classify(&self.original(attempt)?);
                (
                    exit,
                    End::Delivery {
                        started,
                        elapsed,
                        reply,
                    },
                )
            }
            _ => return Err(ScratchError::Selection),
        };
        attempt.retain_exit(PendingExit {
            deadline,
            exit,
            end,
        })
    }

    pub(super) fn await_interruption_tree(
        &self,
        attempt: &mut EchoAttempt,
        deadline: Instant,
        exit: ExitStatus,
    ) -> Result<(), ScratchError> {
        attempt.retain_exit(PendingExit {
            deadline,
            exit,
            end: End::Interrupted,
        })
    }

    /// Reobservar apenas a árvore, sem prolongar o prazo nem aceitar outra
    /// resposta. Uma decisão de continuar fica interrompida mesmo com eco válido.
    /// Nenhuma confirmação tardia dá direito a repetir a tentativa.
    pub fn reconcile_delivery(
        &mut self,
        attempt: &mut EchoAttempt,
        tree: ProcessCleanup,
    ) -> Result<FixtureReceipt, ScratchError> {
        let Phase::AwaitingTree(pending) = attempt.phase else {
            return Err(ScratchError::Selection);
        };
        if !self.has_delivery(attempt) {
            return Err(ScratchError::Selection);
        }
        let request = self.original(attempt)?;
        pending
            .verify(Instant::now())
            .inspect_err(|_| attempt.phase = Phase::Sealed)?;
        tree.require_empty()?;
        // A partir daqui, qualquer falha de exclusão ou publicação exige
        // reabertura. Não presumir que a gravação falhou sem efeitos.
        let _idle = self.idle().inspect_err(|_| attempt.phase = Phase::Sealed)?;
        let confirmed = Instant::now();
        pending
            .verify(confirmed)
            .inspect_err(|_| attempt.phase = Phase::Sealed)?;
        let (state, reply) = pending.result();
        let receipt = self.commit_observed(attempt, tree, &request, state, reply)?;
        if let Some(row) = pending.report(receipt, confirmed) {
            attempt.phase = Phase::Reported(row);
        }
        Ok(receipt)
    }
}
