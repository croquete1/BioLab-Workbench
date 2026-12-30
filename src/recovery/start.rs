//! Conservar no observador as guardas que podem já ter associações em disco.
use super::{CustodiedAttempt, ReleaseError};
use crate::queue::{Job, Queue, QueueError};
use crate::workspace::OutputPlan;
use std::fmt;
use std::path::Path;

/// Orçamento total de conteúdo por lote. Não se aplica aos planos de
/// inventário simples que não conservam bytes.
pub const MAX_RETAINED_OUTPUT_BYTES: u64 =
    (crate::exchange_log::MAX_PAIRS * crate::exchange::MAX_PAYLOAD_BYTES) as u64;

/// Uma falha posterior à substituição não implica que a fila anterior esteja
/// intacta. Só neste caso, numa fila com áreas, pode haver guardas a preservar.
#[must_use = "conservar as guardas até reabrir e reconciliar a fila"]
pub struct StartError {
    error: ReleaseError,
    retained: Vec<CustodiedAttempt>,
}

impl StartError {
    pub fn cause(&self) -> &ReleaseError {
        &self.error
    }

    pub(crate) fn retained_mut(&mut self) -> &mut [CustodiedAttempt] {
        &mut self.retained
    }

    pub fn retained_count(&self) -> usize {
        self.retained.len()
    }

    /// As guardas permitem reconciliar, nunca continuar a escrita na nova abertura.
    pub fn into_parts(self) -> (ReleaseError, Vec<CustodiedAttempt>) {
        (self.error, self.retained)
    }
}

impl fmt::Debug for StartError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.debug_struct("StartError")
            .field("error", &self.error)
            .field("retained_count", &self.retained.len())
            .finish()
    }
}

impl fmt::Display for StartError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.error.fmt(out)?;
        if !self.retained.is_empty() {
            write!(
                out,
                ". Conservar {} guardas e reabrir a fila sem repetir o início",
                self.retained.len()
            )?;
        }
        Ok(())
    }
}

impl std::error::Error for StartError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        Some(&self.error)
    }
}

impl Queue {
    /// Além das identidades e tamanhos, conservar os bytes escritos para
    /// conferência exata na conclusão e remoção. Recusar o lote inteiro antes
    /// de criar áreas se as quotas somadas excederem o orçamento.
    pub fn start_retaining_outputs(
        &mut self,
        root: &Path,
        mut requests: Vec<(Job, OutputPlan)>,
    ) -> Result<Vec<CustodiedAttempt>, StartError> {
        if requests.len() > crate::queue::MAX_JOBS {
            return Err(StartError {
                error: QueueError::Full.into(),
                retained: Vec::new(),
            });
        }
        let mut budget = MAX_RETAINED_OUTPUT_BYTES;
        for (_, plan) in &mut requests {
            plan.retain_bytes_within(&mut budget)
                .map_err(|error| StartError {
                    error: error.into(),
                    retained: Vec::new(),
                })?;
        }
        self.start_retaining_custody(root, requests)
    }

    /// Preferir esta variante para filas com áreas quando o observador pode
    /// sobreviver à abertura. Mesmo em caso de erro, examinar `into_parts`.
    pub fn start_retaining_custody(
        &mut self,
        root: &Path,
        requests: Vec<(Job, OutputPlan)>,
    ) -> Result<Vec<CustodiedAttempt>, StartError> {
        if !self.is_tracked() {
            return Err(StartError {
                error: QueueError::BindingMismatch.into(),
                retained: Vec::new(),
            });
        }
        self.publish_custodied_start(root, requests)
    }

    pub(super) fn publish_custodied_start(
        &mut self,
        root: &Path,
        requests: Vec<(Job, OutputPlan)>,
    ) -> Result<Vec<CustodiedAttempt>, StartError> {
        let mut owners = self
            .prepare_custodied_start(root, requests)
            .map_err(|error| StartError {
                error,
                retained: Vec::new(),
            })?;
        let result = self.start_bound(owners.iter().map(|owner| {
            let guard = &owner.guard;
            (
                guard.running.id,
                guard.custody.root_id(),
                guard.binding.as_ref(),
            )
        }));
        let uncertain =
            self.is_tracked() && matches!(result, Err(QueueError::DurabilityUncertain(_)));
        if result.is_ok() || uncertain {
            for owner in &mut owners {
                owner.guard.workspace.defer_cleanup();
                if self.is_tracked() {
                    owner.registration = Some(self.note_live_area(&owner.guard.running));
                }
            }
        }
        match result {
            Ok(()) => Ok(owners),
            Err(error) => Err(StartError {
                error: error.into(),
                retained: if uncertain { owners } else { Vec::new() },
            }),
        }
    }
}
