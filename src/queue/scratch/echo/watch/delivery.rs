//! Vincular a resposta, a decisão de cancelar e o estado de saída ao mesmo
//! filho de confiança. A fila não abre processos nem escreve nos seus pipes.
mod input;
mod observed;
mod stop;
pub use observed::{InterruptedDelivery, StoppedDelivery};
pub use stop::{DeliveryGuard, StoppingDelivery};

use super::super::{shared, Completion, EchoAttempt, FixtureReceipt, Phase, Request};
use super::{
    unconfirmed, ChannelPhase, EchoQueue, EchoWatch, NativeEnd, ProcessCleanup, ScratchError,
    State, WatchChannel,
};
use std::io;
use std::process::{Child, ExitStatus};
use std::sync::Arc;
use std::time::{Duration, Instant};

pub(super) const TAG: u8 = b'D';
const CANCELLED: i32 = 25;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DeliveryChoice {
    Continue,
    Cancel,
}

#[must_use]
pub struct EchoDelivery<'a> {
    watch: EchoWatch<'a>,
    input: input::Input,
    started: Instant,
    choice: Option<DeliveryChoice>,
}

impl EchoDelivery<'_> {
    fn expected_request(&self) -> Result<Request, ScratchError> {
        use super::super::{echo_request, fixed_payload, EchoContract};

        let id = self.target();
        let contract = EchoContract::pinned()?;
        Ok(echo_request(
            id.job_id,
            id.attempt,
            &contract.descriptor,
            fixed_payload(),
        ))
    }

    pub fn exit_status(&mut self) -> Result<Option<ExitStatus>, ScratchError> {
        self.watch.exit_status()
    }

    fn decide(
        &mut self,
        signal: &mut WatchChannel,
        choice: DeliveryChoice,
    ) -> Result<[u8; 5], ScratchError> {
        if self.choice.is_some() {
            return Err(ScratchError::Selection);
        }
        let original = self.input.checked()?;
        self.watch.ready(signal)?;
        if !self.watch.progress.publication()?.same_as(original) {
            self.watch.phase = super::Phase::Closed;
            signal.phase = ChannelPhase::Rejected;
            return Err(unconfirmed());
        }
        let mut command = [0; 5];
        command[0] = match choice {
            DeliveryChoice::Continue => b'G',
            DeliveryChoice::Cancel => b'C',
        };
        command[1..].copy_from_slice(&signal.expected[1..5]);
        self.choice = Some(choice);
        Ok(command)
    }

    fn observe<'r>(
        &mut self,
        result: &'r DeliveryResult,
    ) -> Result<(Completion<'r>, ExitStatus, Duration), ScratchError> {
        if !Arc::ptr_eq(&self.watch.binding, &result.binding)
            || self.choice != Some(result.observed)
        {
            return Err(unconfirmed());
        }
        let exit = self.exit_status()?.ok_or_else(unconfirmed)?;
        let observed = Instant::now();
        if observed >= self.watch.deadline {
            return Err(unconfirmed());
        }
        let elapsed = observed
            .checked_duration_since(self.started)
            .ok_or_else(unconfirmed)?;
        let completion = match self.choice {
            Some(DeliveryChoice::Continue) if exit.success() && !result.frame.is_empty() => {
                Completion::Exited {
                    exit,
                    frame: Some(&result.frame),
                }
            }
            Some(DeliveryChoice::Cancel)
                if exit.code() == Some(CANCELLED) && result.frame.is_empty() =>
            {
                Completion::Cancelled(exit)
            }
            _ => return Err(unconfirmed()),
        };
        Ok((completion, exit, elapsed))
    }
}

/// Apenas o leitor dos dois canais do supervisor pode produzir este valor.
#[must_use]
pub struct DeliveryResult {
    binding: Arc<()>,
    frame: Vec<u8>,
    observed: DeliveryChoice,
}

impl WatchChannel {
    /// Drenar stdout antes de esperar pelo fim do processo. O eco pode ser
    /// maior do que o buffer do pipe. O chamador impõe o prazo de leitura.
    pub fn read_delivery(mut self) -> io::Result<DeliveryResult> {
        if self.phase != ChannelPhase::Accepted || self.expected[0] != TAG {
            return Err(io::Error::other("entrega sem decisão"));
        }
        let frame = crate::exchange_io::read_frame(&mut self.output).map_err(io::Error::other)?;
        let NativeEnd::Delivered(observed) =
            NativeEnd::read(&mut self.notification, &self.expected)?
        else {
            return Err(io::Error::other("entrega por confirmar"));
        };
        Ok(DeliveryResult {
            binding: self.binding,
            observed,
            frame,
        })
    }
}

impl EchoQueue {
    /// O processo do supervisor já existe, mas ainda não recebeu o pedido.
    /// Manter os três canais no filho. Só take_delivery_input entrega
    /// o pipe de escrita após conferir o pedido canónico da tentativa.
    pub fn issue_delivery<'a>(
        &mut self,
        attempt: &mut EchoAttempt,
        child: &'a mut Child,
    ) -> Result<(Request, EchoDelivery<'a>, WatchChannel), ScratchError> {
        if self.shared.is_none() || attempt.phase != Phase::Reserved || child.stdin.is_none() {
            return Err(ScratchError::Selection);
        }
        let started = Instant::now();
        let deadline = started + Duration::from_secs(self.descriptor.requirements.timeout_s);
        self.store.current(&attempt.owner)?;
        let id = attempt.id();
        let target = self
            .store
            .queue
            .current_attempt(id.job_id, id.attempt, Some(&self.descriptor.adapter_id))?
            .clone();
        let (mut watch, channel) = self.bind(target, child, TAG, deadline)?;
        let pipe = watch.witness.stdin.take().ok_or_else(unconfirmed)?;
        let request = self.issue(attempt)?;
        // Uma falha posterior não pode devolver esta emissão ao percurso
        // genérico de conclusão sem recibo.
        attempt.phase = Phase::Delivering;
        let publication = watch.running_publication()?;
        watch.progress.check_bound(&publication)?;
        if Instant::now() >= deadline {
            return Err(unconfirmed());
        }
        Ok((
            request,
            EchoDelivery {
                watch,
                input: input::Input::Pending(pipe, Some(Box::new(publication))),
                started,
                choice: None,
            },
            channel,
        ))
    }

    fn check_live(
        &mut self,
        attempt: &EchoAttempt,
        phase: Phase,
        watch: &EchoWatch<'_>,
    ) -> Result<(), ScratchError> {
        if !self.has_delivery(attempt)
            || attempt.phase != phase
            || self.scope()? != (watch.site, watch.root)
            || shared::kind(&self.descriptor.artifact_sha256, self.shared.as_ref()) != watch.kind
        {
            return Err(ScratchError::Selection);
        }
        self.store.current(&attempt.owner)?;
        let id = attempt.id();
        let job = self.store.queue.current_attempt(
            id.job_id,
            id.attempt,
            Some(&self.descriptor.adapter_id),
        )?;
        let mut active = watch.target.clone();
        active.state = State::Running;
        if *job != active {
            return Err(ScratchError::Selection);
        }
        Ok(())
    }

    /// O supervisor envia os cinco bytes devolvidos e fecha a entrada.
    /// Registamos qual das duas decisões pode ser confirmada na saída.
    pub fn decide_delivery(
        &mut self,
        attempt: &EchoAttempt,
        delivery: &mut EchoDelivery<'_>,
        signal: &mut WatchChannel,
        choice: DeliveryChoice,
    ) -> Result<[u8; 5], ScratchError> {
        self.check_live(attempt, Phase::Delivering, &delivery.watch)?;
        if choice == DeliveryChoice::Continue {
            if signal.phase != ChannelPhase::Received
                || !Arc::ptr_eq(&signal.binding, &delivery.watch.binding)
            {
                return Err(unconfirmed());
            }
            let extent = super::native::live_extent(&signal.expected).map_err(|_| unconfirmed())?;
            self.check_shared_capacity(extent)?;
        }
        delivery.decide(signal, choice)
    }

    /// A tentativa não volta a aceitar outra resposta se a prova se perder.
    /// Depois de uma saída válida, se só faltar a árvore, conferir
    /// awaiting_tree() e usar reconcile_delivery na mesma abertura.
    pub fn complete_delivery(
        &mut self,
        attempt: &mut EchoAttempt,
        tree: ProcessCleanup,
        mut delivery: EchoDelivery<'_>,
        result: DeliveryResult,
    ) -> Result<FixtureReceipt, ScratchError> {
        self.check_live(attempt, Phase::Delivering, &delivery.watch)?;
        let (completion, exit, elapsed) = delivery.observe(&result)?;
        if let Err(error) = tree.require_empty() {
            self.await_delivery_tree(
                attempt,
                delivery.started,
                delivery.watch.deadline,
                completion,
                elapsed,
            )?;
            return Err(error.into());
        }
        let receipt = self.complete_observed(attempt, tree, completion)?;
        attempt.phase =
            Phase::Reported(super::super::EchoOutcome::observed(receipt, exit, elapsed));
        Ok(receipt)
    }

    /// Percurso de perda forçada do supervisor, distinto da entrega normal.
    /// A testemunha tem de confirmar a interrupção e o fim dos dois canais.
    pub fn interrupt_watched(
        &mut self,
        attempt: &mut EchoAttempt,
        tree: ProcessCleanup,
        watch: &mut EchoWatch<'_>,
    ) -> Result<FixtureReceipt, ScratchError> {
        self.check_live(attempt, Phase::Issued, watch)?;
        watch.require_success()?;
        let status = watch.exit_status()?.ok_or_else(unconfirmed)?;
        watch.phase = super::Phase::Closed;
        if let Err(error) = tree.require_empty() {
            self.await_interruption_tree(attempt, watch.deadline, status)?;
            return Err(error.into());
        }
        self.complete_observed(attempt, tree, Completion::Interrupted(status))
    }
}
