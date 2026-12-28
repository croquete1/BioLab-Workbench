//! Uma decisão já enviada e a saída do supervisor permanecem ligadas aos
//! canais originais. A perda da fila nunca permite aproveitar a resposta.
use super::{
    unconfirmed, DeliveryChoice, DeliveryResult, EchoDelivery, FixtureReceipt, ProcessCleanup,
    ScratchError, State,
};
use crate::exchange::Status;
use crate::queue::fixture::{echo_request, Reply};
use crate::queue::scratch::{
    echo::{fixed_payload, EchoContract, EchoOutcome, EchoOutcomes},
    Kind, RecoveryChange, RecoveryFailure, RecoveryReceipt, RecoveryStage,
};
use crate::recovery::AttemptId;
use std::process::ExitStatus;
use std::time::{Duration, Instant};

/// Cancelamento observado no processo original. Falta confirmar a árvore.
#[must_use]
pub struct StoppedDelivery<'child>(Observation<'child>);

/// Abertura perdida depois de continuar. A resposta é descartada, mesmo
/// quando coincide com o pedido. A decisão inclui todas as interrupções.
#[must_use]
pub struct InterruptedDelivery<'child> {
    observation: Observation<'child>,
    changes: Box<[RecoveryChange]>,
}

struct Observation<'child> {
    id: AttemptId,
    delivery: Option<EchoDelivery<'child>>,
    exit: ExitStatus,
    elapsed: Duration,
    waiting: bool,
}

impl<'child> EchoDelivery<'child> {
    /// Só depois de drenar ambos os canais e recolher o filho. Conferir a
    /// publicação observada antes da decisão, sem construir outra mensagem.
    pub fn observe_after_loss(
        mut self,
        result: DeliveryResult,
    ) -> Result<InterruptedDelivery<'child>, ScratchError> {
        if self.choice != Some(DeliveryChoice::Continue) {
            return Err(ScratchError::Selection);
        }
        let (completion, exit, elapsed) = self.observe(&result)?;
        let id = self.target();
        let contract = EchoContract::pinned()?;
        let request = echo_request(id.job_id, id.attempt, &contract.descriptor, fixed_payload());
        let (_, reply) = completion.classify(&request);
        if reply != Reply::Valid(Status::Ok) {
            return Err(unconfirmed());
        }
        let changes = self.preview_end()?.changes().into();
        Ok(InterruptedDelivery {
            observation: Observation::new(self, exit, elapsed),
            changes,
        })
    }
}

impl<'child> StoppedDelivery<'child> {
    pub(super) fn new(delivery: EchoDelivery<'child>, exit: ExitStatus, elapsed: Duration) -> Self {
        Self(Observation::new(delivery, exit, elapsed))
    }

    /// Depois de tentar a publicação, usar a conferência das duas imagens.
    pub fn record(
        &mut self,
        tree: ProcessCleanup,
    ) -> Result<(RecoveryReceipt, EchoOutcomes), RecoveryFailure> {
        self.0.record(tree)
    }
}

impl InterruptedDelivery<'_> {
    /// A tentativa observada é a única que pode figurar no relatório nativo.
    pub fn id(&self) -> AttemptId {
        self.observation.id
    }

    pub fn changes(&self) -> &[RecoveryChange] {
        &self.changes
    }

    /// Sem alteração de outras decisões, confirmação de sucesso ou retoma.
    pub fn record(
        &mut self,
        tree: ProcessCleanup,
    ) -> Result<(RecoveryReceipt, EchoOutcomes), RecoveryFailure> {
        self.observation.record(tree)
    }
}

impl<'child> Observation<'child> {
    fn new(delivery: EchoDelivery<'child>, exit: ExitStatus, elapsed: Duration) -> Self {
        Self {
            id: delivery.target(),
            delivery: Some(delivery),
            exit,
            elapsed,
            waiting: false,
        }
    }

    fn claim(&mut self, tree: ProcessCleanup) -> Result<EchoDelivery<'child>, ScratchError> {
        let delivery = self.delivery.as_ref().ok_or(ScratchError::Selection)?;
        if Instant::now() >= delivery.watch.deadline {
            self.delivery = None;
            return Err(unconfirmed());
        }
        // Só a incerteza sobre a árvore permite voltar à mesma observação.
        tree.require_empty().inspect_err(|_| self.waiting = true)?;
        self.delivery.take().ok_or(ScratchError::Selection)
    }

    fn record(
        &mut self,
        tree: ProcessCleanup,
    ) -> Result<(RecoveryReceipt, EchoOutcomes), RecoveryFailure> {
        let failed = RecoveryFailure::rejected;
        let mut delivery = self.claim(tree).map_err(failed)?;
        let Kind::SharedEcho(_, directories) = &delivery.watch.kind else {
            return Err(failed(ScratchError::Selection));
        };
        // A reserva viva em Windows foi substituída pela guarda. A ocupação
        // pode mudar, mas têm de coincidir os dois originais e todas as tarefas.
        let directories = std::sync::Arc::clone(directories);
        let _idle = directories.idle(|_| {}).map_err(failed)?;
        if delivery.exit_status().map_err(failed)? != Some(self.exit) {
            return Err(failed(unconfirmed()));
        }
        let confirmed = Instant::now();
        let contract = EchoContract::pinned().map_err(|error| failed(error.into()))?;
        let plan = delivery.preview_end().map_err(failed)?;
        let (state, reply) = match delivery.choice {
            Some(DeliveryChoice::Cancel) => (State::Cancelled, Reply::NotExpected),
            Some(DeliveryChoice::Continue) => (State::Interrupted, Reply::Valid(Status::Ok)),
            None => return Err(failed(ScratchError::Selection)),
        };
        directories.check_locked_delivery().map_err(failed)?;
        if Instant::now() >= delivery.watch.deadline {
            return Err(failed(unconfirmed()));
        }
        let receipt = plan.record()?;
        directories
            .check_locked_delivery()
            .map_err(|cause| RecoveryFailure {
                stage: RecoveryStage::Verification,
                newly_interrupted: receipt.newly_interrupted,
                confirmed: receipt.confirmed,
                writing: None,
                cause,
            })?;
        let id = self.id;
        let request = echo_request(id.job_id, id.attempt, &contract.descriptor, Vec::new());
        let outcome = FixtureReceipt {
            id,
            request_id: request.request_id,
            reply,
            state,
            captured_bytes: None,
        };
        let mut row = EchoOutcome::observed(outcome, self.exit, self.elapsed);
        if self.waiting {
            row.tree_recheck = Some(confirmed.duration_since(delivery.started));
        }
        let report = if state == State::Interrupted {
            EchoOutcomes::after_loss(contract.descriptor, row)
        } else {
            EchoOutcomes::observed(contract.descriptor, vec![row])
        };
        Ok((receipt, report))
    }
}
