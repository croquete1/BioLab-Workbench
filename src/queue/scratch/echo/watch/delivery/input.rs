//! Conservar os três canais da mesma tentativa até à primeira escrita.
use super::{
    unconfirmed, DeliveryChoice, EchoAttempt, EchoDelivery, EchoQueue, Phase, ScratchError,
    WatchChannel,
};
use crate::exchange::{encode_request, MAX_FRAME_BYTES};
use crate::queue::scratch::echo::watch::{ChannelPhase, Phase as WatchPhase};
use crate::queue::scratch::RecoveryPlan;
use crate::queue::storage::RunningPublication;
use std::process::ChildStdin;
use std::sync::Arc;
use std::time::Instant;

pub(super) enum Input {
    Pending(ChildStdin, Option<Box<RunningPublication>>),
    Checked(Box<RunningPublication>),
    Refused,
}

impl Input {
    pub(super) fn checked(&self) -> Result<&RunningPublication, ScratchError> {
        match self {
            Self::Checked(original) => Ok(original),
            _ => Err(unconfirmed()),
        }
    }
}

impl EchoDelivery<'_> {
    /// Consumir a entrada mesmo que a primeira validação falhe. Uma nova
    /// mensagem nunca pode recuperar uma emissão incerta.
    pub(super) fn checked_input(
        &mut self,
        channel: &WatchChannel,
        message: &[u8],
        check_owner: impl FnOnce(&Self) -> Result<(), ScratchError>,
    ) -> Result<ChildStdin, ScratchError> {
        let (input, issued) = match std::mem::replace(&mut self.input, Input::Refused) {
            Input::Pending(input, issued) => (input, issued),
            other => {
                self.input = other;
                return Err(ScratchError::Selection);
            }
        };
        if self.watch.phase != WatchPhase::Waiting
            || channel.phase != ChannelPhase::Pending
            || !Arc::ptr_eq(&self.watch.binding, &channel.binding)
        {
            return Err(unconfirmed());
        }
        let (size, frame) = message.split_first_chunk::<4>().ok_or_else(unconfirmed)?;
        if frame.len() > MAX_FRAME_BYTES
            || u32::from_be_bytes(*size) as usize != frame.len()
            || frame != encode_request(&self.expected_request()?)
        {
            return Err(unconfirmed());
        }
        check_owner(self)?;
        let publication = self.watch.running_publication()?;
        self.watch.progress.check_bound(&publication)?;
        if issued.is_some_and(|original| !publication.same_as(&original)) {
            return Err(unconfirmed());
        }
        self.watch.require_live()?;
        self.input = Input::Checked(Box::new(publication));
        Ok(input)
    }

    pub(super) fn check_input(&self, plan: &RecoveryPlan) -> Result<(), ScratchError> {
        let original = self.input.checked()?;
        let review = plan.check_delivery(self.target(), DeliveryChoice::Cancel)?;
        original.check(&self.watch.path, review)?;
        if Instant::now() >= self.watch.deadline {
            return Err(unconfirmed());
        }
        Ok(())
    }
}

impl EchoQueue {
    /// Codificar o comprimento em ordem de rede e o pedido canónico para
    /// o supervisor. Produzir os bytes não autoriza transmiti-los.
    pub fn delivery_message(
        &self,
        request: &super::Request,
    ) -> Result<Vec<u8>, crate::exchange_io::TransportError> {
        let mut bytes = vec![0; 4];
        crate::exchange_io::write_request(
            crate::SCHEMA_VERSION,
            self.descriptor(),
            request,
            &mut bytes,
        )?;
        let count = u32::try_from(bytes.len() - 4)
            .map_err(|_| crate::exchange::ExchangeError::FrameTooLarge)?;
        bytes[..4].copy_from_slice(&count.to_be_bytes());
        Ok(bytes)
    }

    /// Retirar uma vez a entrada da entrega local, depois de conferir a
    /// tentativa, a publicação, a quota e a mensagem com o tamanho prefixado.
    /// O supervisor de confiança continua responsável pela escrita e pelo prazo.
    pub fn take_delivery_input(
        &mut self,
        attempt: &EchoAttempt,
        delivery: &mut EchoDelivery<'_>,
        channel: &WatchChannel,
        message: &[u8],
    ) -> Result<ChildStdin, ScratchError> {
        delivery.checked_input(channel, message, |current| {
            self.check_live(attempt, Phase::Delivering, &current.watch)?;
            let _idle = self.idle()?;
            self.store.check_capacity(&Default::default())
        })
    }
}
