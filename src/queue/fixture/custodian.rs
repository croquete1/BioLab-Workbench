//! O dono do contrato conserva os originais antes de entregar qualquer pedido.
//! A perda do observador não transfere o direito de voltar a entregar, escrever
//! ou remover. Se também se perder o dono, as áreas continuam sem guarda.
use super::observation::VerifiedCompletion;
use super::{
    check_recorded_log, record_fixture_batch, Completion, FixtureAttempt, FixtureContracts,
    FixtureError, FixtureReceipt, FixtureSpec, LogReviewError,
};
use crate::adapter::AdapterDescriptor;
use crate::exchange::Request;
use crate::exchange_log::{LogDescription, MAX_PAIRS};
use crate::queue::{ProcessCleanup, Queue, QueueError};
use crate::recovery::{
    AttemptId, BatchError, CustodiedAttempt, CustodyReport, ReconcileRequest, Reconciliation,
    ReleaseError,
};
use crate::workspace::ObjectReference;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt;
use std::fs::File;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::Arc;

#[cfg(test)]
mod tests;

enum Held {
    Started {
        attempt: Box<FixtureAttempt>,
        issued: Option<Arc<()>>,
    },
    Uncertain(Box<CustodiedAttempt>),
}

impl Held {
    fn original(&self) -> &CustodiedAttempt {
        match self {
            Self::Started { attempt, .. } => attempt.custody(),
            Self::Uncertain(owner) => owner,
        }
    }

    fn original_mut(&mut self) -> &mut CustodiedAttempt {
        match self {
            Self::Started { attempt, .. } => attempt.custody_mut(),
            Self::Uncertain(owner) => owner,
        }
    }
}

/// Conservar no processo de confiança, fora do observador descartável.
/// Não mantém o bloqueio da fila entre aberturas nem cria um executor.
#[must_use = "conservar o dono até reconciliar as tentativas"]
pub struct FixtureCustodian {
    contracts: FixtureContracts,
    root: PathBuf,
    _directory: ObjectReference,
    _parent: ObjectReference,
    _marker: Arc<File>,
    held: BTreeMap<AttemptId, Held>,
}

/// A referência de correlação é local e de utilização única. Apenas o pedido
/// segue para a fixture. Não serializar a correlação, que fica no supervisor.
#[must_use = "concluir a entrega ou interromper a tentativa sem voltar a enviar"]
pub struct FixtureDispatch {
    id: AttemptId,
    issued: Arc<()>,
    request: Request,
    descriptor: AdapterDescriptor,
}

impl FixtureDispatch {
    pub fn id(&self) -> AttemptId {
        self.id
    }

    pub fn request(&self) -> &Request {
        &self.request
    }

    pub fn descriptor(&self) -> &AdapterDescriptor {
        &self.descriptor
    }

    /// O supervisor de confiança continua responsável pela observação nativa.
    /// Validar enquanto o leitor ainda tem o frame. O resultado a entregar
    /// não retém bytes do leitor e inclui recusas de observação para o lote.
    pub fn complete(self, tree: ProcessCleanup, result: Completion<'_>) -> FixtureReturn {
        FixtureReturn {
            id: self.id,
            issued: self.issued,
            result: result.verify(tree, &self.request),
        }
    }
}

#[must_use = "apresentar ao dono original ou reconciliar sem repetir a entrega"]
pub struct FixtureReturn {
    id: AttemptId,
    issued: Arc<()>,
    result: Result<VerifiedCompletion, ReleaseError>,
}

#[derive(Debug)]
pub enum CustodyPreparationError {
    Contract(FixtureError),
    Selection(BatchError),
}

impl fmt::Display for CustodyPreparationError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Contract(error) => error.fmt(out),
            Self::Selection(error) => error.fmt(out),
        }
    }
}

impl std::error::Error for CustodyPreparationError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Contract(error) => Some(error),
            Self::Selection(error) => Some(error),
        }
    }
}

impl FixtureCustodian {
    pub fn new(
        queue: &Queue,
        root: &Path,
        version: &str,
        catalog: &[u8],
    ) -> Result<Self, FixtureError> {
        let root = std::path::absolute(root).map_err(QueueError::Io)?;
        let contracts = FixtureContracts::new(queue, version, catalog)?;
        let tracking = queue.tracking().ok_or(QueueError::CustodyRequired)?;
        queue.check_root(&root)?;
        let directory =
            ObjectReference::directory(&root, tracking.root).map_err(ReleaseError::Workspace)?;
        let owner = Self {
            contracts,
            root,
            _directory: directory,
            _parent: queue.retain_storage_parent()?,
            _marker: queue.retain_marker(),
            held: BTreeMap::new(),
        };
        owner.check(queue)?;
        Ok(owner)
    }

    fn check(&self, queue: &Queue) -> Result<(), FixtureError> {
        queue.check_root(&self.root)?;
        self.contracts.check_origin(queue)
    }

    /// Só retirar uma guarda após confirmação pelo plano original. Para cada
    /// tentativa iniciada, check_origin exige a publicação em memória e que o
    /// local continue ausente antes de aceitar uma fila sem a associação.
    pub fn refresh(&mut self, queue: &Queue) -> Result<usize, FixtureError> {
        self.check(queue)?;
        let tracking = queue.tracking().ok_or(QueueError::BindingMismatch)?;
        self.held
            .retain(|id, _| tracking.areas.contains_key(&id.job_id));
        Ok(self.held.len())
    }

    pub fn submit(
        &mut self,
        queue: &mut Queue,
        specs: &[FixtureSpec<'_>],
    ) -> Result<Vec<u64>, FixtureError> {
        queue.check_root(&self.root)?;
        self.contracts.submit(queue, specs)
    }

    /// Mesmo um início visível sem durabilidade confirmada deixa os originais
    /// aqui. Nessa situação não há pedido disponível para entrega.
    pub fn start(
        &mut self,
        queue: &mut Queue,
        ids: &[u64],
    ) -> Result<Vec<AttemptId>, FixtureError> {
        let remaining = MAX_PAIRS - self.refresh(queue)?;
        if ids.is_empty() || ids.len() > remaining {
            return Err(FixtureError::BatchSize);
        }
        let attempts = match self.contracts.start(queue, &self.root, ids) {
            Ok(attempts) => attempts,
            Err(FixtureError::Start(error)) => {
                let (cause, retained) = error.into_parts();
                for owner in retained {
                    self.held
                        .insert(owner.attempt_id(), Held::Uncertain(Box::new(owner)));
                }
                return Err(cause.into());
            }
            Err(error) => return Err(error),
        };
        let mut started = Vec::with_capacity(attempts.len());
        for attempt in attempts {
            let id = attempt.id();
            self.held.insert(
                id,
                Held::Started {
                    attempt: Box::new(attempt),
                    issued: None,
                },
            );
            started.push(id);
        }
        Ok(started)
    }

    /// A perda do recibo ou do observador não reabre esta entrega.
    pub fn dispatch(
        &mut self,
        queue: &Queue,
        id: AttemptId,
    ) -> Result<FixtureDispatch, FixtureError> {
        self.check(queue)?;
        let held = self
            .held
            .get_mut(&id)
            .ok_or(FixtureError::MissingContract)?;
        let Held::Started {
            attempt,
            issued: slot @ None,
        } = held
        else {
            return Err(FixtureError::Sealed);
        };
        let request = attempt.request(queue)?.clone();
        let issued = Arc::new(());
        *slot = Some(Arc::clone(&issued));
        Ok(FixtureDispatch {
            id,
            issued,
            request,
            descriptor: attempt.descriptor().clone(),
        })
    }

    /// Uma publicação por lote, com recibos por ID. Uma recusa consome as
    /// entregas apresentadas. Resolver a incerteza sem repetir os pedidos.
    pub fn record(
        &mut self,
        queue: &mut Queue,
        returns: Vec<FixtureReturn>,
    ) -> Result<Vec<FixtureReceipt>, FixtureError> {
        if !(1..=MAX_PAIRS).contains(&returns.len()) {
            return Err(FixtureError::BatchSize);
        }
        self.check(queue)?;
        let mut selected = BTreeMap::new();
        for returned in returns {
            let Some(Held::Started {
                issued: Some(issued),
                ..
            }) = self.held.get(&returned.id)
            else {
                return Err(FixtureError::MissingContract);
            };
            if !Arc::ptr_eq(issued, &returned.issued)
                || selected.insert(returned.id, returned).is_some()
            {
                return Err(FixtureError::ContractConflict);
            }
        }
        let mut batch = Vec::with_capacity(selected.len());
        for (id, held) in &mut self.held {
            if let Some(returned) = selected.remove(id) {
                let Held::Started { attempt, .. } = held else {
                    return Err(FixtureError::Sealed);
                };
                batch.push(attempt.observe(queue)?.bind(returned.result?));
            }
        }
        record_fixture_batch(queue, batch)
    }

    /// Assinalar só a perda destas tentativas. Não prova saída nem limpeza.
    pub fn interrupt(&self, queue: &mut Queue, ids: &[AttemptId]) -> Result<(), FixtureError> {
        if !(1..=MAX_PAIRS).contains(&ids.len()) {
            return Err(FixtureError::BatchSize);
        }
        self.check(queue)?;
        let mut jobs = BTreeSet::new();
        for id in ids {
            let held = self.held.get(id).ok_or(FixtureError::MissingContract)?;
            held.original().check_active(queue)?;
            if !jobs.insert(id.job_id) {
                return Err(QueueError::DuplicateOutcome.into());
            }
        }
        Ok(queue.interrupt_batch(&jobs.into_iter().collect::<Vec<_>>())?)
    }

    pub fn inspect(&self, queue: &Queue) -> Result<CustodyReport, FixtureError> {
        self.check(queue)?;
        Ok(queue.inspect_originals(&self.root, self.held.values().map(Held::original))?)
    }

    /// Conferir os pares com os originais antes da limpeza, sem expor guardas.
    pub fn check_log(
        &self,
        queue: &Queue,
        ids: &[AttemptId],
        version: &str,
        reader: &mut impl Read,
    ) -> Result<LogDescription, LogReviewError> {
        if !(1..=MAX_PAIRS).contains(&ids.len()) {
            return Err(LogReviewError::Selection);
        }
        self.check(queue).map_err(|error| match error {
            FixtureError::Custody(cause) => LogReviewError::Custody(cause),
            _ => LogReviewError::Selection,
        })?;
        let originals = ids
            .iter()
            .map(|id| match self.held.get(id) {
                Some(Held::Started { attempt, .. }) => Ok(attempt.as_ref()),
                _ => Err(LogReviewError::Selection),
            })
            .collect::<Result<Vec<_>, _>>()?;
        check_recorded_log(queue, &originals, version, reader)
    }

    pub fn prepare(
        &mut self,
        queue: &Queue,
        requests: &[ReconcileRequest],
    ) -> Result<Reconciliation<'_>, CustodyPreparationError> {
        self.select(queue, requests, false)
    }

    pub fn prepare_after_refusal(
        &mut self,
        queue: &Queue,
        requests: &[ReconcileRequest],
    ) -> Result<Reconciliation<'_>, CustodyPreparationError> {
        self.select(queue, requests, true)
    }

    fn select(
        &mut self,
        queue: &Queue,
        requests: &[ReconcileRequest],
        after_refusal: bool,
    ) -> Result<Reconciliation<'_>, CustodyPreparationError> {
        self.refresh(queue)
            .map_err(CustodyPreparationError::Contract)?;
        if requests.len() > MAX_PAIRS {
            return Err(CustodyPreparationError::Contract(FixtureError::BatchSize));
        }
        queue
            .prepare_custody_batch(
                &self.root,
                self.held.values_mut().map(Held::original_mut),
                requests,
                after_refusal,
            )
            .map_err(CustodyPreparationError::Selection)
    }
}
