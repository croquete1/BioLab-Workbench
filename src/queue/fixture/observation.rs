use super::{CaptureEcho, FixtureError, ECHO_FILE};
use crate::adapter::AdapterDescriptor;
use crate::exchange::{parse_response, ExchangeError, Request, Status};
use crate::exchange_log::MAX_PAIRS;
use crate::queue::{ProcessCleanup, ProcessEnd, ProcessReport, Queue, State};
use crate::recovery::{AttemptId, CustodiedAttempt, ReleaseError};
use crate::SCHEMA_VERSION;
use std::process::ExitStatus;

/// Só o observador de confiança pode fornecer estes factos. A resposta é o
/// frame integral já delimitado por EOF. Uma leitura falhada é sempre `None`.
pub enum Completion<'a> {
    LaunchFailed,
    Exited {
        exit: ExitStatus,
        frame: Option<&'a [u8]>,
    },
    Cancelled(ExitStatus),
    Interrupted(ExitStatus),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Reply {
    NotExpected,
    Missing,
    Malformed(ExchangeError),
    Valid(Status),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FixtureReceipt {
    pub id: AttemptId,
    pub request_id: u64,
    pub reply: Reply,
    pub state: State,
    pub captured_bytes: Option<u64>,
}

#[derive(Clone, Copy)]
enum Delivery {
    Ready,
    Sealed,
    Recorded(FixtureReceipt),
}

/// A guarda é privada até terminar o percurso do contrato, inclusive quando a
/// publicação falha. Não há segundo registo depois de iniciar uma escrita.
#[must_use = "conservar a tentativa e entregar a guarda original à reconciliação"]
pub struct FixtureAttempt {
    owner: CustodiedAttempt,
    request: Request,
    descriptor: AdapterDescriptor,
    capture: CaptureEcho,
    delivery: Delivery,
}

impl FixtureAttempt {
    pub(super) fn new(
        owner: CustodiedAttempt,
        request: Request,
        descriptor: AdapterDescriptor,
        capture: CaptureEcho,
    ) -> Self {
        Self {
            owner,
            request,
            descriptor,
            capture,
            delivery: Delivery::Ready,
        }
    }

    pub fn id(&self) -> AttemptId {
        self.owner.attempt_id()
    }

    pub(super) fn custody(&self) -> &CustodiedAttempt {
        &self.owner
    }

    pub(super) fn custody_mut(&mut self) -> &mut CustodiedAttempt {
        &mut self.owner
    }

    pub fn descriptor(&self) -> &AdapterDescriptor {
        &self.descriptor
    }

    fn check(&self, queue: &Queue) -> Result<(), FixtureError> {
        if !matches!(self.delivery, Delivery::Ready) {
            return Err(FixtureError::Sealed);
        }
        Ok(self.owner.check_active(queue)?)
    }

    pub(super) fn recorded(&self) -> Option<(FixtureReceipt, &[u8])> {
        match self.delivery {
            Delivery::Recorded(receipt) => Some((receipt, &self.request.payload)),
            _ => None,
        }
    }

    pub(super) fn check_recorded(&self, queue: &Queue) -> Result<(), ReleaseError> {
        self.owner.check_recorded(queue)
    }

    /// Não é autorização de execução. Os campos são fixados pelo contrato.
    pub fn request(&self, queue: &Queue) -> Result<&Request, FixtureError> {
        self.check(queue)?;
        Ok(&self.request)
    }

    /// Liga a observação a esta tentativa sem reter um empréstimo da fila.
    pub fn observe(&mut self, queue: &Queue) -> Result<PendingFixture<'_>, FixtureError> {
        self.check(queue)?;
        Ok(PendingFixture(self))
    }

    /// Para cancelamento, limpeza terminal e recuperação após erro ou reabertura.
    pub fn into_custody(self) -> CustodiedAttempt {
        self.owner
    }
}

#[must_use = "confirmar a saída antes de apresentar o resultado"]
pub struct PendingFixture<'a>(&'a mut FixtureAttempt);

#[must_use = "publicar o lote ou repetir a observação sem assumir efeitos"]
pub struct FixtureObservation<'a> {
    attempt: &'a mut FixtureAttempt,
    end: ProcessEnd,
    reply: Reply,
}

pub(super) struct VerifiedCompletion {
    end: ProcessEnd,
    reply: Reply,
}

impl Completion<'_> {
    pub(super) fn verify(
        self,
        tree: ProcessCleanup,
        request: &Request,
    ) -> Result<VerifiedCompletion, ReleaseError> {
        tree.require_empty().map_err(ReleaseError::Observation)?;
        let (end, reply) = self.classify(request);
        Ok(VerifiedCompletion { end, reply })
    }

    pub(in crate::queue) fn classify(self, request: &Request) -> (ProcessEnd, Reply) {
        match self {
            Completion::LaunchFailed => (ProcessEnd::LaunchFailed, Reply::NotExpected),
            Completion::Cancelled(exit) => (ProcessEnd::Cancelled(exit), Reply::NotExpected),
            Completion::Interrupted(exit) => (ProcessEnd::Interrupted(exit), Reply::NotExpected),
            Completion::Exited { exit, frame } => {
                let reply = match frame {
                    None => Reply::Missing,
                    Some(bytes) => match parse_response(SCHEMA_VERSION, request, bytes) {
                        Ok(response) => Reply::Valid(response.status),
                        Err(error) => Reply::Malformed(error),
                    },
                };
                let response = match reply {
                    Reply::Valid(status) => Some(status),
                    _ => None,
                };
                (ProcessEnd::Exited { exit, response }, reply)
            }
        }
    }
}

impl<'a> PendingFixture<'a> {
    /// A classificação deriva do estado nativo e da resposta validada contra
    /// o pedido original. Mesmo um eco correto com saída não-zero é falha.
    pub fn complete(
        self,
        tree: ProcessCleanup,
        completion: Completion<'_>,
    ) -> Result<FixtureObservation<'a>, FixtureError> {
        let verified = completion.verify(tree, &self.0.request)?;
        Ok(self.bind(verified))
    }

    pub(super) fn bind(self, verified: VerifiedCompletion) -> FixtureObservation<'a> {
        FixtureObservation {
            attempt: self.0,
            end: verified.end,
            reply: verified.reply,
        }
    }
}

impl FixtureObservation<'_> {
    fn capture(&mut self, queue: &Queue) -> Result<FixtureReceipt, FixtureError> {
        let attempt = &mut self.attempt;
        let state = self.end.state();
        // O parser confirmou igualdade integral. Gravar os bytes imutáveis
        // do pedido elimina a dependência do buffer transitório do leitor.
        let captured_bytes = match (state, attempt.capture) {
            (State::Succeeded, CaptureEcho::File { .. }) => Some(
                attempt
                    .owner
                    .write_output(queue, ECHO_FILE, &attempt.request.payload)?
                    .bytes,
            ),
            _ => None,
        };
        Ok(FixtureReceipt {
            id: attempt.id(),
            request_id: attempt.request.request_id,
            reply: self.reply,
            state,
            captured_bytes,
        })
    }

    fn report(&self) -> ProcessReport<'_> {
        let id = self.attempt.id();
        ProcessReport {
            id: id.job_id,
            attempt: id.attempt,
            adapter_id: &self.attempt.descriptor.adapter_id,
            end: self.end,
        }
    }
}

/// Confere o lote antes do primeiro efeito. Os estados são publicados em
/// conjunto. Os ficheiros não têm rollback. Se a entrega já começou e falhar,
/// reabrir e reconciliar com as guardas originais, sem repetir os ecos.
pub fn record_fixture_batch(
    queue: &mut Queue,
    mut observations: Vec<FixtureObservation<'_>>,
) -> Result<Vec<FixtureReceipt>, FixtureError> {
    if !(1..=MAX_PAIRS).contains(&observations.len()) {
        return Err(FixtureError::BatchSize);
    }
    for observation in &observations {
        observation.attempt.check(queue)?;
    }
    // A referência mutável exclusiva impede a repetição da mesma tentativa.
    for observation in &mut observations {
        observation.attempt.delivery = Delivery::Sealed;
    }
    let receipts = observations
        .iter_mut()
        .map(|observation| observation.capture(queue))
        .collect::<Result<Vec<_>, _>>()?;
    for observation in &observations {
        observation.attempt.owner.check_active(queue)?;
    }
    let reports = observations
        .iter()
        .map(FixtureObservation::report)
        .collect::<Vec<_>>();
    let result = queue.record_process_reports(&reports);
    if matches!(
        result,
        Ok(()) | Err(crate::queue::QueueError::DurabilityUncertain(_))
    ) {
        for (observation, receipt) in observations.iter().zip(&receipts) {
            observation.attempt.owner.note_terminal(receipt.state);
        }
    }
    result?;
    // Sem recibo numa falha após o rename, mesmo que a fila já seja visível.
    for (observation, receipt) in observations.into_iter().zip(&receipts) {
        observation.attempt.delivery = Delivery::Recorded(*receipt);
    }
    Ok(receipts)
}
