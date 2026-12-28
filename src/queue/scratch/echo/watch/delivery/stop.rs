//! O observador pode sobreviver ao dono da fila. Só a decisão de parar é
//! admissível nesse caso. Não existe conversão para uma prova de retoma.
use super::{
    unconfirmed, Completion, DeliveryChoice, DeliveryResult, EchoDelivery, EchoQueue,
    FixtureReceipt, ProcessCleanup, ScratchError, WatchChannel, TAG,
};
use crate::queue::fixture::{echo_request, Reply};
use crate::queue::scratch::{
    echo::{EchoContract, EchoOutcome, EchoOutcomes},
    Kind, RecoveryFailure, RecoveryPlan, RecoveryReceipt, RecoveryStage,
};
use crate::queue::State;
use crate::recovery::AttemptId;
use std::process::{Child, ExitStatus};
use std::time::{Duration, Instant};

/// Conserva os canais do processo original durante a perda da abertura.
#[must_use]
pub struct DeliveryGuard<'child>(EchoDelivery<'child>);

/// A aplicação envia a decisão uma vez, fecha stdin e recolhe os dois
/// canais. A existência desta guarda ainda não prova a saída do processo.
#[must_use]
pub struct StoppingDelivery<'child> {
    delivery: EchoDelivery<'child>,
    id: AttemptId,
}

impl EchoQueue {
    /// Ligar o supervisor antes de transferir a fila para outro dono.
    /// A guarda só permite cancelar a próxima tentativa dessa tarefa.
    pub fn guard_next_delivery<'child>(
        &mut self,
        job_id: u64,
        supervisor: &'child mut Child,
    ) -> Result<(DeliveryGuard<'child>, WatchChannel), ScratchError> {
        if self.shared.is_none() {
            return Err(ScratchError::Selection);
        }
        let started = Instant::now();
        let deadline = started + Duration::from_secs(self.descriptor.requirements.timeout_s);
        let (watch, signal) = self.bind_next(job_id, supervisor, TAG, deadline)?;
        let delivery = EchoDelivery {
            watch,
            started,
            choice: None,
        };
        Ok((DeliveryGuard(delivery), signal))
    }
}

impl<'child> EchoDelivery<'child> {
    /// Se a abertura se perder antes da decisão, manter o mesmo prazo.
    /// Uma decisão anterior nunca pode ser desfeita ou reenviada por aqui.
    pub fn into_guard(self) -> Result<DeliveryGuard<'child>, ScratchError> {
        if self.choice.is_some() {
            return Err(ScratchError::Selection);
        }
        Ok(DeliveryGuard(self))
    }

    fn target(&self) -> AttemptId {
        let job = &self.watch.target;
        AttemptId {
            job_id: job.id,
            attempt: job.attempts,
        }
    }

    fn check_plan(&self, plan: &RecoveryPlan) -> Result<(), ScratchError> {
        let review = plan.check_stop(self.target())?;
        self.watch.check_site(review)?;
        if self.choice == Some(DeliveryChoice::Cancel) {
            self.watch
                .progress
                .publication()?
                .check(&self.watch.path, review)?;
        } else {
            self.watch
                .progress
                .check_review(&self.watch.path, review, &review.original_jobs()?)?;
        }
        Ok(())
    }

    fn preview_stop(&self) -> Result<RecoveryPlan, ScratchError> {
        let root = self.watch.slots.parent().ok_or(ScratchError::Selection)?;
        let plan = RecoveryPlan::for_stop(&self.watch.path, root, self.target())?;
        self.check_plan(&plan)?;
        if Instant::now() >= self.watch.deadline {
            return Err(unconfirmed());
        }
        Ok(plan)
    }

    /// Rever a paragem já decidida sem depender de uma lista fornecida
    /// pelo processo perdido. A revisão não envia comandos.
    pub fn preview_cancellation(&self) -> Result<RecoveryPlan, ScratchError> {
        if self.choice != Some(DeliveryChoice::Cancel) {
            return Err(ScratchError::Selection);
        }
        self.preview_stop()
    }

    /// O dono perdeu-se depois de decidir Cancel. Conservar a decisão
    /// exata sem gerar um segundo comando ou aceitar uma continuação.
    pub fn recover_cancellation(
        self,
        plan: RecoveryPlan,
    ) -> Result<StoppingDelivery<'child>, ScratchError> {
        if self.choice != Some(DeliveryChoice::Cancel) {
            return Err(ScratchError::Selection);
        }
        self.check_plan(&plan)?;
        if Instant::now() >= self.watch.deadline {
            return Err(unconfirmed());
        }
        let id = self.target();
        Ok(StoppingDelivery { delivery: self, id })
    }
}

impl<'child> DeliveryGuard<'child> {
    pub fn id(&self) -> AttemptId {
        self.0.target()
    }

    /// Mostrar todas as interrupções antes da decisão. Entregar o plano
    /// a stop. A decisão administrativa isolada não confirma a saída.
    pub fn preview(&self) -> Result<RecoveryPlan, ScratchError> {
        self.0.preview_stop()
    }

    /// O plano tem de desistir desta tentativa e conservar as restantes
    /// interrupções. A fila não fica bloqueada enquanto o processo termina.
    pub fn stop(
        self,
        plan: RecoveryPlan,
        signal: &mut WatchChannel,
    ) -> Result<([u8; 5], StoppingDelivery<'child>), ScratchError> {
        let mut delivery = self.0;
        delivery.check_plan(&plan)?;
        let command = delivery.decide(signal, DeliveryChoice::Cancel)?;
        Ok((command, delivery.recover_cancellation(plan)?))
    }
}

/// A saída foi observada nos canais originais. A árvore ainda tem de
/// estar vazia. Descartar a observação não escreve na fila.
#[must_use]
pub struct StoppedDelivery<'child> {
    pending: Option<StoppingDelivery<'child>>,
    exit: ExitStatus,
    elapsed: Duration,
}

impl<'child> StoppingDelivery<'child> {
    pub fn exit_status(&mut self) -> Result<Option<ExitStatus>, ScratchError> {
        self.delivery.exit_status()
    }

    /// Consumir os canais antes de observar o resto da árvore. Esta
    /// operação não prolonga o prazo nem liberta uma autorização de retoma.
    pub fn observe_exit(
        mut self,
        result: DeliveryResult,
    ) -> Result<StoppedDelivery<'child>, ScratchError> {
        let (completion, exit, elapsed) = self.delivery.observe(&result)?;
        if !matches!(completion, Completion::Cancelled(_)) {
            return Err(unconfirmed());
        }
        Ok(StoppedDelivery {
            pending: Some(self),
            exit,
            elapsed,
        })
    }

    /// Caminho curto se já existe uma observação atual da árvore.
    pub fn record(
        self,
        result: DeliveryResult,
        tree: ProcessCleanup,
    ) -> Result<(RecoveryReceipt, EchoOutcomes), RecoveryFailure> {
        self.observe_exit(result)
            .map_err(RecoveryFailure::rejected)?
            .record(tree)
    }

    fn publish(
        self,
        exit: ExitStatus,
        elapsed: Duration,
    ) -> Result<(RecoveryReceipt, EchoOutcomes), RecoveryFailure> {
        let failed = RecoveryFailure::rejected;
        let watch = &self.delivery.watch;
        let Kind::SharedEcho(_, directories) = &watch.kind else {
            return Err(failed(ScratchError::Selection));
        };
        // A exclusão começa antes da primeira escrita e inclui a releitura.
        // Um supervisor alheio ou um ficheiro residual impedem a abertura.
        let _idle = directories.idle(|_| {}).map_err(failed)?;
        // A reserva viva em Windows foi substituída pela nossa guarda.
        // A ocupação pode mudar, mas têm de coincidir ambos os ficheiros,
        // os diretórios, a decisão e todas as tarefas do sinal original.
        let plan = self.delivery.preview_cancellation().map_err(failed)?;
        let contract = EchoContract::pinned().map_err(|error| failed(error.into()))?;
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
        let request = echo_request(
            self.id.job_id,
            self.id.attempt,
            &contract.descriptor,
            Vec::new(),
        );
        let stopped = FixtureReceipt {
            id: self.id,
            request_id: request.request_id,
            reply: Reply::NotExpected,
            state: State::Cancelled,
            captured_bytes: None,
        };
        let row = EchoOutcome::observed(stopped, exit, elapsed);
        Ok((
            receipt,
            EchoOutcomes::observed(contract.descriptor, vec![row]),
        ))
    }
}

impl StoppedDelivery<'_> {
    /// Só uma confirmação de árvore ainda em falta permite nova observação.
    /// Depois de tentar a publicação, usar a conferência das duas imagens.
    pub fn record(
        &mut self,
        tree: ProcessCleanup,
    ) -> Result<(RecoveryReceipt, EchoOutcomes), RecoveryFailure> {
        let failed = RecoveryFailure::rejected;
        let pending = self
            .pending
            .as_mut()
            .ok_or_else(|| failed(ScratchError::Selection))?;
        if Instant::now() >= pending.delivery.watch.deadline {
            self.pending = None;
            return Err(failed(unconfirmed()));
        }
        tree.require_empty().map_err(|error| failed(error.into()))?;
        let mut pending = self
            .pending
            .take()
            .ok_or_else(|| failed(ScratchError::Selection))?;
        if pending.exit_status().map_err(failed)? != Some(self.exit) {
            return Err(failed(unconfirmed()));
        }
        pending.publish(self.exit, self.elapsed)
    }
}
