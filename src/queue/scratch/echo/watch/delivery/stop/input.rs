//! O dono da fila pode demorar a materializar as reservas. Só se
//! entrega o pipe original enquanto a observação e o prazo forem válidos.
use super::{unconfirmed, DeliveryChoice, DeliveryGuard, RecoveryPlan, ScratchError, WatchChannel};
use crate::exchange::{encode_request, MAX_FRAME_BYTES};
use crate::queue::scratch::echo::watch::{ChannelPhase, Phase};
use crate::queue::storage::RunningPublication;
use std::process::ChildStdin;
use std::sync::Arc;
use std::time::Instant;

pub(super) enum Input {
    Local,
    Pending(ChildStdin),
    Checked(Box<RunningPublication>),
    Refused,
}

impl DeliveryGuard<'_> {
    /// Para guard_next_delivery. O supervisor de confiança conserva o
    /// prazo da escrita e só encaminha a mensagem conferida, uma vez.
    /// Um erro na primeira conferência fecha a entrada sem enviar bytes.
    pub fn take_input(
        &mut self,
        channel: &WatchChannel,
        message: &[u8],
    ) -> Result<ChildStdin, ScratchError> {
        let input = match std::mem::replace(&mut self.input, Input::Refused) {
            Input::Pending(input) => input,
            other => {
                self.input = other;
                return Err(ScratchError::Selection);
            }
        };
        let watch = &self.delivery.watch;
        if watch.phase != Phase::Waiting
            || channel.phase != ChannelPhase::Pending
            || !Arc::ptr_eq(&watch.binding, &channel.binding)
        {
            return Err(unconfirmed());
        }
        let (size, frame) = message.split_first_chunk::<4>().ok_or_else(unconfirmed)?;
        if frame.len() > MAX_FRAME_BYTES
            || u32::from_be_bytes(*size) as usize != frame.len()
            || frame != encode_request(&self.delivery.expected_request()?)
        {
            return Err(unconfirmed());
        }
        let watch = &mut self.delivery.watch;
        let publication = watch.running_publication()?;
        watch.progress.check_bound(&publication)?;
        watch.require_live()?;
        self.input = Input::Checked(Box::new(publication));
        Ok(input)
    }

    pub(super) fn check_input(&self, plan: &RecoveryPlan) -> Result<(), ScratchError> {
        match &self.input {
            Input::Local => Ok(()),
            Input::Checked(original) => {
                let review = plan.check_delivery(self.id(), DeliveryChoice::Cancel)?;
                original.check(&self.delivery.watch.path, review)?;
                if Instant::now() >= self.delivery.watch.deadline {
                    return Err(unconfirmed());
                }
                Ok(())
            }
            Input::Pending(_) | Input::Refused => Err(unconfirmed()),
        }
    }
}
