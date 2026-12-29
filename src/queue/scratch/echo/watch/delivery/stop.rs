//! Se a abertura se perder sem decisão, a única decisão nova admissível é parar.
//! Uma decisão já enviada nunca pode ser repetida ou trocada.

use super::input::Input;
use super::{
    unconfirmed, Completion, DeliveryChoice, DeliveryResult, EchoDelivery, EchoQueue,
    ProcessCleanup, ScratchError, StoppedDelivery, WatchChannel, TAG,
};
use crate::queue::scratch::{
    echo::EchoOutcomes, RecoveryAction, RecoveryFailure, RecoveryPlan, RecoveryReceipt,
};
use crate::recovery::AttemptId;
use std::process::{Child, ChildStdin, ExitStatus};
use std::time::{Duration, Instant};

/// Conserva os canais do processo original durante a perda da abertura.
#[must_use]
pub struct DeliveryGuard<'child> {
    delivery: EchoDelivery<'child>,
}

/// A aplicação envia a decisão uma vez, fecha stdin e recolhe os dois
/// canais. A existência desta guarda ainda não prova a saída do processo.
#[must_use]
pub struct StoppingDelivery<'child> {
    delivery: EchoDelivery<'child>,
}

impl EchoQueue {
    /// Ligar o supervisor antes de transferir a fila para outro dono.
    /// Manter stdin, stdout e stderr no filho. Só take_input entrega a
    /// entrada original e a única decisão nova continua a ser cancelar.
    pub fn guard_next_delivery<'child>(
        &mut self,
        job_id: u64,
        supervisor: &'child mut Child,
    ) -> Result<(DeliveryGuard<'child>, WatchChannel), ScratchError> {
        if self.shared.is_none() || supervisor.stdin.is_none() {
            return Err(ScratchError::Selection);
        }
        let started = Instant::now();
        let deadline = started + Duration::from_secs(self.descriptor.requirements.timeout_s);
        let (watch, signal) = self.bind_next(job_id, supervisor, TAG, deadline)?;
        let input = Input::Pending(watch.witness.stdin.take().ok_or_else(unconfirmed)?, None);
        let delivery = EchoDelivery {
            watch,
            input,
            started,
            choice: None,
        };
        Ok((DeliveryGuard { delivery }, signal))
    }
}

impl<'child> EchoDelivery<'child> {
    /// Se a abertura se perder antes da decisão, manter o mesmo prazo.
    /// Uma decisão anterior nunca pode ser desfeita ou reenviada por aqui.
    pub fn into_guard(self) -> Result<DeliveryGuard<'child>, ScratchError> {
        if self.choice.is_some() {
            return Err(ScratchError::Selection);
        }
        self.input.checked()?;
        Ok(DeliveryGuard { delivery: self })
    }

    pub(super) fn target(&self) -> AttemptId {
        let job = &self.watch.target;
        AttemptId {
            job_id: job.id,
            attempt: job.attempts,
        }
    }

    fn check_plan(&self, plan: &RecoveryPlan) -> Result<(), ScratchError> {
        let choice = self.choice.unwrap_or(DeliveryChoice::Cancel);
        let review = plan.check_delivery(self.target(), choice)?;
        self.watch.check_site(review)?;
        if self.choice.is_some() {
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

    pub(super) fn preview_end(&self) -> Result<RecoveryPlan, ScratchError> {
        let root = self.watch.slots.parent().ok_or(ScratchError::Selection)?;
        let plan = match self.choice {
            Some(DeliveryChoice::Continue) => {
                RecoveryPlan::prepare(&self.watch.path, root, RecoveryAction::Interrupt)?
            }
            _ => RecoveryPlan::for_stop(&self.watch.path, root, self.target())?,
        };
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
        self.preview_end()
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
        Ok(StoppingDelivery { delivery: self })
    }
}

impl<'child> DeliveryGuard<'child> {
    /// A abertura que irá reservar a tarefa pode estar noutro processo.
    /// Só a primeira apresentação dos canais e da mensagem é considerada.
    pub fn take_input(
        &mut self,
        channel: &WatchChannel,
        message: &[u8],
    ) -> Result<ChildStdin, ScratchError> {
        self.delivery.checked_input(channel, message, |_| Ok(()))
    }

    pub fn id(&self) -> AttemptId {
        self.delivery.target()
    }

    /// Mostrar todas as interrupções antes da decisão. Entregar o plano
    /// a stop. A decisão administrativa isolada não confirma a saída.
    pub fn preview(&self) -> Result<RecoveryPlan, ScratchError> {
        let plan = self.delivery.preview_end()?;
        self.delivery.check_input(&plan)?;
        Ok(plan)
    }

    /// O plano tem de desistir desta tentativa e conservar as restantes
    /// interrupções. A fila não fica bloqueada enquanto o processo termina.
    pub fn stop(
        self,
        plan: RecoveryPlan,
        signal: &mut WatchChannel,
    ) -> Result<([u8; 5], StoppingDelivery<'child>), ScratchError> {
        self.delivery.check_input(&plan)?;
        let mut delivery = self.delivery;
        delivery.check_plan(&plan)?;
        let command = delivery.decide(signal, DeliveryChoice::Cancel)?;
        Ok((command, delivery.recover_cancellation(plan)?))
    }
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
        Ok(StoppedDelivery::new(self.delivery, exit, elapsed))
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
}
