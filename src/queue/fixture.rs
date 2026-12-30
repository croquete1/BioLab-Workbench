//! Contrato sintético em memória sobre a fila com áreas. Este módulo não abre
//! processos, não seleciona um backend e não interpreta o conteúdo dos ecos.
//! A origem do estado de saída e a observação da árvore cabem ao supervisor.

mod contract;
mod custodian;
mod observation;
#[cfg(test)]
mod retirement;
mod review;

pub(super) use contract::{echo_request, match_descriptor, LAST_FIXTURE_JOB};
pub use contract::{CaptureEcho, FixtureContracts, FixtureSpec, ECHO_FILE};
pub use custodian::{CustodyPreparationError, FixtureCustodian, FixtureDispatch, FixtureReturn};
pub use observation::{
    record_fixture_batch, Completion, FixtureAttempt, FixtureObservation, FixtureReceipt,
    PendingFixture, Reply,
};

pub(super) use review::match_jobs;
pub use review::{check_recorded_log, AttemptMatch, FixtureLog, LogReviewError};

use super::QueueError;
use crate::adapter::{CatalogError, DescriptorError};
use crate::recovery::{ReleaseError, StartError};
use std::fmt;

#[derive(Debug)]
#[must_use = "examinar a falha de início e conservar quaisquer guardas retidas"]
pub enum FixtureError {
    Catalog(CatalogError),
    Descriptor(DescriptorError),
    NotInCatalog,
    BatchSize,
    PayloadLimit,
    OutputLimit,
    ContractConflict,
    MissingContract,
    RequestIdExhausted,
    Sealed,
    Custody(ReleaseError),
    /// Se a substituição da fila ficou visível, `into_parts` entrega as guardas.
    Start(StartError),
}

impl From<QueueError> for FixtureError {
    fn from(error: QueueError) -> Self {
        Self::Custody(error.into())
    }
}

impl From<ReleaseError> for FixtureError {
    fn from(error: ReleaseError) -> Self {
        Self::Custody(error)
    }
}

impl fmt::Display for FixtureError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Catalog(error) => error.fmt(out),
            Self::Descriptor(error) => error.fmt(out),
            Self::Custody(error) => error.fmt(out),
            Self::Start(error) => error.fmt(out),
            Self::NotInCatalog => out.write_str("o descritor não corresponde ao catálogo"),
            Self::BatchSize => out.write_str("número de contratos fora do limite"),
            Self::PayloadLimit => out.write_str("pedido sintético demasiado extenso"),
            Self::OutputLimit => out.write_str("saída fora dos limites declarados"),
            Self::ContractConflict => out.write_str("contrato diferente para a mesma chave"),
            Self::MissingContract => out.write_str("contrato original indisponível"),
            Self::RequestIdExhausted => out.write_str("sem identificadores de pedido disponíveis"),
            Self::Sealed => out.write_str("entrega já iniciada, conferir a fila e a área"),
        }
    }
}

impl std::error::Error for FixtureError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Catalog(error) => Some(error),
            Self::Descriptor(error) => Some(error),
            Self::Custody(error) => Some(error),
            Self::Start(error) => Some(error),
            _ => None,
        }
    }
}
