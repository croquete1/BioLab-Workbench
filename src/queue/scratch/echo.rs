//! Eco sintético fixo sobre uma única fila transitória. Não cria processos,
//! não concede acesso e nunca obtém um payload do documento de recuperação.
mod pending;
mod report;
mod shared;
mod watch;
pub use report::{EchoOutcome, EchoOutcomes, EchoReply, EchoReviewError};
pub(super) use shared::Shared;
pub use shared::SHARED_QUEUE_SLOTS;
pub(in crate::queue) use shared::{shared_directories, DeliveryLease, SharedDirectories};
pub use watch::{
    DeliveryChoice, DeliveryGuard, DeliveryResult, EchoDelivery, EchoWatch, InterruptedDelivery,
    StoppedDelivery, StoppingDelivery, WatchChannel,
};

use super::{
    AttemptId, Finish, Job, Kind, LossReview, Opening, ProcessCleanup, ScratchAttempt,
    ScratchError, ScratchQueue, ScratchReopeningReview, State, ECHO_ADAPTER, MAX_JOBS, MAX_SLOTS,
    SLOT_BYTES,
};
use crate::adapter::{parse_catalog, AdapterDescriptor, Backend, Requirements, Version};
use crate::exchange::Request;
use crate::queue::fixture::{
    echo_request, match_descriptor, Completion, FixtureError, FixtureReceipt, Reply,
    LAST_FIXTURE_JOB,
};
use std::collections::BTreeSet;
use std::path::Path;

const _: () = assert!(MAX_JOBS as u64 <= LAST_FIXTURE_JOB);
// A fila e a testemunha usam o mesmo descritor versionado. Alterar o
// catálogo por si só nunca muda o artefacto da prova que foi compilada.
const PINNED: &[u8] = include_bytes!("../../../tests/fixtures/adapter-bounded-v1.tsv");
const VERSION: Version = Version {
    major: 1,
    minor: 2,
    patch: 3,
};
const REQUIREMENTS: Requirements = Requirements {
    cpu_threads: 1,
    memory_mib: 128,
    vram_mib: 0,
    disk_mib: 1,
    timeout_s: 10,
};

/// Exige o descritor completo do catálogo e o perfil exato da sonda.
/// A integridade dos ficheiros continua a ser verificada pelo supervisor.
pub struct EchoContract {
    descriptor: AdapterDescriptor,
    #[cfg(windows)]
    meter: Option<super::allocation::WindowsMeter>,
}

impl EchoContract {
    pub(super) fn pinned() -> Result<Self, crate::queue::QueueError> {
        Self::parse(crate::SCHEMA_VERSION, PINNED, PINNED)
            .map_err(|_| crate::queue::QueueError::BindingMismatch)
    }

    pub(in crate::queue) fn compiled_pin_matches(
        pin: &str,
    ) -> Result<bool, crate::queue::QueueError> {
        let contract = Self::pinned()?;
        Ok(contract.descriptor.artifact_sha256 == pin)
    }

    pub fn parse(version: &str, catalog: &[u8], descriptor: &[u8]) -> Result<Self, FixtureError> {
        let entries = parse_catalog(version, catalog).map_err(FixtureError::Catalog)?;
        let item = match_descriptor(&entries, descriptor)?;
        let pinned =
            crate::adapter::parse_descriptor(version, PINNED).map_err(FixtureError::Descriptor)?;
        if *item != pinned
            || item.adapter_id != ECHO_ADAPTER
            || item.adapter_version != VERSION
            || item.backend != Backend::Cpu
            || item.requirements != REQUIREMENTS
        {
            return Err(FixtureError::ContractConflict);
        }
        Ok(Self {
            descriptor: item.clone(),
            #[cfg(windows)]
            meter: None,
        })
    }

    /// O supervisor de confiança instala o seu leitor local de atributos.
    /// Sem ele é possível inspecionar interrupções, mas não reservar nem emitir.
    #[cfg(windows)]
    pub fn with_windows_meter(mut self, meter: super::allocation::WindowsMeter) -> Self {
        self.meter = Some(meter);
        self
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Phase {
    Reserved,
    Issued,
    Delivering,
    Uncertain,
    AwaitingTree(pending::PendingExit),
    Sealed,
    Reported(EchoOutcome),
}

#[must_use = "a tentativa é necessária para conferir a saída e o resultado do processo"]
pub struct EchoAttempt {
    owner: ScratchAttempt,
    phase: Phase,
}

impl EchoAttempt {
    pub fn id(&self) -> AttemptId {
        self.owner.id()
    }
}

/// A API de escrita livre não é exposta. O sucesso exige o fim do processo,
/// a árvore vazia, uma resposta completa e a releitura da entrega original.
pub struct EchoQueue {
    pub(super) store: ScratchQueue,
    confirmed_here: BTreeSet<AttemptId>,
    shared: Option<shared::Shared>,
    descriptor: AdapterDescriptor,
}

fn fixed_payload() -> Vec<u8> {
    (0..=u8::MAX).cycle().take(SLOT_BYTES).collect()
}

impl EchoQueue {
    pub fn create(path: &Path, root: &Path, contract: &EchoContract) -> Result<Self, ScratchError> {
        Self::acquire(path, root, contract, Opening::Create, None)
    }

    pub fn open(path: &Path, root: &Path, contract: &EchoContract) -> Result<Self, ScratchError> {
        Self::acquire(path, root, contract, Opening::Existing, None)
    }

    /// Consome a revisão do perfil de eco observado e exige o contrato
    /// compilado. Uma revisão nunca contém o contrato nem a prova de saída.
    pub fn open_reviewed(
        review: ScratchReopeningReview,
        contract: &EchoContract,
    ) -> Result<Self, ScratchError> {
        Self::open_plan(&review, contract)
    }

    pub(super) fn open_plan(
        review: &ScratchReopeningReview,
        contract: &EchoContract,
    ) -> Result<Self, ScratchError> {
        let (path, root) = review.paths();
        let opening = Opening::Reviewed(review);
        if review.publication().summary.shared {
            Self::acquire_shared(path, root, contract, opening)
        } else {
            Self::acquire(path, root, contract, opening, None)
        }
    }

    fn acquire(
        path: &Path,
        root: &Path,
        contract: &EchoContract,
        opening: Opening<'_>,
        shared: Option<shared::Shared>,
    ) -> Result<Self, ScratchError> {
        let kind = shared::kind(&contract.descriptor.artifact_sha256, shared.as_ref());
        let store = ScratchQueue::acquire(path, root, opening, kind, shared.as_ref())?;
        #[cfg(windows)]
        let store = {
            let mut store = store;
            store.meter = contract.meter;
            store
        };
        Ok(Self {
            store,
            descriptor: contract.descriptor.clone(),
            confirmed_here: BTreeSet::new(),
            shared,
        })
    }

    pub fn descriptor(&self) -> &AdapterDescriptor {
        &self.descriptor
    }
    pub fn jobs(&self) -> &[Job] {
        self.store.jobs()
    }
    pub fn reserved_bytes(&self) -> usize {
        self.store.reserved_bytes()
    }

    pub fn submit(&mut self, keys: &[&str]) -> Result<Vec<u64>, ScratchError> {
        self.store.submit(keys)
    }

    /// O único conteúdo admitido é a sequência 0..255 repetida até 64 KiB.
    /// A chave é local e não participa no conteúdo nem no comando.
    pub fn start(&mut self, ids: &[u64]) -> Result<Vec<EchoAttempt>, ScratchError> {
        if ids.is_empty() || ids.len() > MAX_SLOTS {
            return Err(ScratchError::Selection);
        }
        if self.shared.is_some() && self.store.slots.len() + ids.len() > SHARED_QUEUE_SLOTS {
            return Err(crate::workspace::WorkspaceError::QuotaExceeded.into());
        }
        let _idle = self.idle()?;
        let data = fixed_payload();
        let batch = ids
            .iter()
            .map(|&id| (id, data.as_slice()))
            .collect::<Vec<_>>();
        let attempts = self.store.start(&batch)?;
        Ok(attempts
            .into_iter()
            .map(|owner| EchoAttempt {
                owner,
                phase: Phase::Reserved,
            })
            .collect())
    }

    fn original(&mut self, attempt: &EchoAttempt) -> Result<Request, ScratchError> {
        let reference = self.store.current(&attempt.owner)?.reference();
        let id = attempt.id();
        Ok(echo_request(
            id.job_id,
            id.attempt,
            &self.descriptor,
            reference.to_vec(),
        ))
    }

    /// Só uma emissão por reserva. A cópia entregue ao exterior não passa a
    /// ser a referência usada para validar uma eventual resposta.
    pub fn issue(&mut self, attempt: &mut EchoAttempt) -> Result<Request, ScratchError> {
        if attempt.phase != Phase::Reserved {
            return Err(ScratchError::Selection);
        }
        let request = self.original(attempt)?;
        let _idle = self.idle()?;
        self.store.check_capacity(&Default::default())?;
        if let Some(shared) = &mut self.shared {
            shared.issue(attempt.id())?;
        }
        attempt.phase = Phase::Issued;
        Ok(request)
    }

    /// Conferir a tentativa antes de pedir a paragem ao supervisor de confiança.
    /// Não sinaliza processos.
    pub fn check_cancellation(&mut self, attempt: &EchoAttempt) -> Result<(), ScratchError> {
        if !(attempt.phase == Phase::Issued
            || (self.shared.is_none() && attempt.phase == Phase::Uncertain))
        {
            return Err(ScratchError::Selection);
        }
        self.store.current(&attempt.owner)?;
        Ok(())
    }

    /// No perfil partilhado, após a emissão só se aceita a observação
    /// de complete_delivery ou interrupt_watched. Um ExitStatus e um eco
    /// avulsos não identificam o dono da pasta de entrega.
    /// A primeira falta de prova impede uma confirmação positiva posterior.
    /// O supervisor ainda pode registar a interrupção ou o cancelamento
    /// depois de confirmar a saída. Sem essa prova, reabrir para revisão.
    pub fn complete(
        &mut self,
        attempt: &mut EchoAttempt,
        tree: ProcessCleanup,
        completion: Completion<'_>,
    ) -> Result<FixtureReceipt, ScratchError> {
        if self.shared.is_some() && attempt.phase != Phase::Reserved {
            return Err(ScratchError::Selection);
        }
        self.complete_observed(attempt, tree, completion)
    }

    fn complete_observed(
        &mut self,
        attempt: &mut EchoAttempt,
        tree: ProcessCleanup,
        completion: Completion<'_>,
    ) -> Result<FixtureReceipt, ScratchError> {
        let allowed = match attempt.phase {
            Phase::Reserved => matches!(completion, Completion::LaunchFailed),
            Phase::Issued | Phase::Delivering => true,
            Phase::Uncertain => matches!(
                completion,
                Completion::Interrupted(_) | Completion::Cancelled(_)
            ),
            Phase::Sealed | Phase::Reported(_) | Phase::AwaitingTree(_) => false,
        };
        if !allowed {
            return Err(ScratchError::Selection);
        }
        let request = self.original(attempt)?;
        let _idle = tree
            .require_empty()
            .map_err(ScratchError::from)
            .and_then(|()| self.idle())
            .inspect_err(|_| {
                attempt.phase = if attempt.phase == Phase::Reserved {
                    Phase::Sealed
                } else {
                    Phase::Uncertain
                };
            })?;
        let (end, reply) = completion.classify(&request);
        self.commit_observed(attempt, tree, &request, end.state(), reply)
    }

    fn commit_observed(
        &mut self,
        attempt: &mut EchoAttempt,
        tree: ProcessCleanup,
        request: &Request,
        state: State,
        reply: Reply,
    ) -> Result<FixtureReceipt, ScratchError> {
        let deferred = attempt.awaiting_tree();
        attempt.phase = Phase::Sealed;
        let captured_bytes = self
            .publish(&attempt.owner, &request.payload, state, tree)
            .inspect_err(|_| {
                // Só se chega aqui depois de conferir a tentativa, selar a
                // entrega e confirmar a saída. Não reter um objeto irrecuperável.
                self.store.slots.remove(&attempt.id().job_id);
                self.store.queue.reopen_required = true;
            })?
            .map(|n| n as u64);
        if let Some(shared) = &mut self.shared {
            shared.retire(attempt.id());
        }
        if state == State::Interrupted && !deferred {
            self.confirmed_here.insert(attempt.id());
        }
        Ok(FixtureReceipt {
            id: attempt.id(),
            request_id: request.request_id,
            reply,
            state,
            captured_bytes,
        })
    }

    fn publish(
        &mut self,
        owner: &ScratchAttempt,
        payload: &[u8],
        state: State,
        tree: ProcessCleanup,
    ) -> Result<Option<usize>, ScratchError> {
        let finish = match state {
            State::Succeeded => {
                self.store.append(owner, payload)?;
                Finish::Verify
            }
            State::Failed => Finish::Failed,
            State::Cancelled => Finish::Cancelled,
            State::Interrupted => Finish::Interrupted,
            State::Queued | State::Running => return Err(ScratchError::Selection),
        };
        self.store.finish(owner, finish, tree)
    }

    pub fn review(&mut self, id: AttemptId) -> Result<LossReview, ScratchError> {
        self.store.review(id)
    }
    /// Só uma interrupção publicada por complete nesta mesma abertura
    /// conserva a confirmação original. Para outra abertura use retry_watched.
    pub fn retry(&mut self, items: &[(&LossReview, ProcessCleanup)]) -> Result<(), ScratchError> {
        self.store
            .check_reviews(items.iter().map(|(review, _)| *review))?;
        for (review, tree) in items {
            tree.require_empty()?;
            if !self.confirmed_here.contains(&review.id()) {
                return Err(crate::queue::RecoveryError::CleanupUnconfirmed.into());
            }
        }
        let _idle = self.idle()?;
        self.store.retry(items)?;
        for (review, _) in items {
            self.confirmed_here.remove(&review.id());
        }
        Ok(())
    }
    pub fn abandon(&mut self, items: &[&LossReview]) -> Result<(), ScratchError> {
        self.store.abandon(items)?;
        for review in items {
            self.confirmed_here.remove(&review.id());
        }
        Ok(())
    }
    pub fn cancel_waiting(&mut self, ids: &[AttemptId]) -> Result<(), ScratchError> {
        self.store.cancel_waiting(ids)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        exchange::{encode_response, Response, Status},
        workspace::TaskWorkspace,
    };
    use std::{fs, io, process::ExitStatus};

    #[cfg(windows)]
    mod measure {
        use crate::queue::scratch::{allocation::Allocation, MAX_SLOTS};
        include!(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/tests/fixtures/observe_slots.rs"
        ));
    }

    fn valid_frame(request: &Request) -> Vec<u8> {
        encode_response(
            request,
            &Response {
                request_id: request.request_id,
                status: Status::Ok,
                payload: request.payload.clone(),
            },
        )
    }

    fn missing_sync(_: &Path) -> io::Result<()> {
        Err(io::Error::other("sem confirmação"))
    }

    #[test]
    fn lost_publication_after_verified_echo_releases_the_reservation_and_never_issues_again() {
        let site = TaskWorkspace::create(&std::env::temp_dir(), "echo-write").unwrap();
        let path = site.path().join("queue");
        let root = site.path().join("slots");
        fs::create_dir(&root).unwrap();
        let contract = EchoContract::parse("1", PINNED, PINNED).unwrap();
        #[cfg(windows)]
        let contract = contract.with_windows_meter(measure::sample);
        let mut queue = EchoQueue::create(&path, &root, &contract).unwrap();
        queue.submit(&["started", "untouched"]).unwrap();
        let mut attempt = queue.start(&[1]).unwrap().pop().unwrap();
        let request = queue.issue(&mut attempt).unwrap();
        let frame = valid_frame(&request);
        // Injeção sintética de uma falha depois do rename. Os testes de
        // integração obtêm o estado de saída do processo de teste real.
        queue.store.queue.sync_directory = missing_sync;
        let reply = Completion::Exited {
            exit: ExitStatus::default(),
            frame: Some(&frame),
        };
        assert!(matches!(
            queue.complete(&mut attempt, ProcessCleanup::ConfirmedEmpty, reply),
            Err(ScratchError::Queue(
                crate::queue::QueueError::DurabilityUncertain(_)
            ))
        ));
        assert_eq!(queue.reserved_bytes(), 0);
        assert!(queue.issue(&mut attempt).is_err());
        assert!(queue.start(&[2]).is_err());
        drop(queue);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        let mut queue = EchoQueue::open(&path, &root, &contract).unwrap();
        assert_eq!(queue.jobs()[0].state, State::Succeeded);
        assert_eq!(queue.jobs()[1].state, State::Queued);
        assert!(queue.review(attempt.id()).is_err());
        assert!(queue.start(&[1]).is_err());
    }

    #[cfg(windows)]
    #[test]
    fn windows_meter_requires_one_complete_canonical_message() {
        let mut frame = b"BLQ1\x01".to_vec();
        frame.extend_from_slice(&7_u32.to_be_bytes());
        frame.extend_from_slice(&18_u64.to_be_bytes());
        frame.extend_from_slice(&(SLOT_BYTES as u64).to_be_bytes());
        let records = measure::decode(&frame).unwrap();
        assert_eq!(records.len(), 1);
        assert_eq!(records[0].volume, 7);
        assert_eq!(records[0].index, 18);
        assert_eq!(records[0].bytes, SLOT_BYTES as u64);
        for prefix in 0..frame.len() {
            assert!(measure::decode(&frame[..prefix]).is_err());
        }
        let mut extra = frame.clone();
        extra.push(0);
        assert!(measure::decode(&extra).is_err());
        for (i, value) in [(0, 0), (3, b'2'), (4, 0), (4, 2), (4, 33)] {
            let mut other = frame.clone();
            other[i] = value;
            assert!(measure::decode(&other).is_err());
        }
    }

    #[cfg(windows)]
    #[test]
    fn windows_meter_failure_blocks_start_issue_and_success_without_erasing_other_state() {
        use super::super::allocation::Allocation;
        fn other(root: &Path) -> io::Result<Vec<Allocation>> {
            let mut rows = measure::sample(root)?;
            rows[0].index ^= 1;
            Ok(rows)
        }
        fn doubled(root: &Path) -> io::Result<Vec<Allocation>> {
            let mut rows = measure::sample(root)?;
            rows[0].bytes *= 2;
            Ok(rows)
        }

        let site = TaskWorkspace::create(&std::env::temp_dir(), "probe-size").unwrap();
        let root = site.path().join("slots");
        let path = site.path().join("queue");
        fs::create_dir(&root).unwrap();
        let plain = EchoContract::parse("1", PINNED, PINNED).unwrap();
        let mut queue = EchoQueue::create(&path, &root, &plain).unwrap();
        queue.submit(&["stopped", "checked", "waiting"]).unwrap();
        let before = fs::read(&path).unwrap();
        assert!(matches!(
            queue.start(&[1]),
            Err(ScratchError::AllocationUnconfirmed)
        ));
        drop(queue);
        let wrong = EchoContract::parse("1", PINNED, PINNED)
            .unwrap()
            .with_windows_meter(doubled);
        let mut queue = EchoQueue::open(&path, &root, &wrong).unwrap();
        assert!(matches!(
            queue.start(&[1, 2]),
            Err(ScratchError::AllocationUnconfirmed)
        ));
        assert_eq!(queue.reserved_bytes(), 0);
        assert_eq!(fs::read(&path).unwrap(), before);
        drop(queue);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        let contract = plain.with_windows_meter(measure::sample);
        let mut queue = EchoQueue::open(&path, &root, &contract).unwrap();
        let mut first = queue.start(&[1]).unwrap().pop().unwrap();
        // O observador muda só por injeção local do teste. O dono original
        // não recebe a projeção de IDs esperada nem transfere os handles.
        queue.store.meter = Some(other);
        assert!(matches!(
            queue.issue(&mut first),
            Err(ScratchError::AllocationUnconfirmed)
        ));
        queue.store.meter = Some(measure::sample);
        assert!(queue.issue(&mut first).is_err());
        drop(queue);

        let mut queue = EchoQueue::open(&path, &root, &contract).unwrap();
        assert_eq!(queue.jobs()[0].state, State::Interrupted);
        let mut second = queue.start(&[2]).unwrap().pop().unwrap();
        let request = queue.issue(&mut second).unwrap();
        let before = fs::read(&path).unwrap();
        let frame = valid_frame(&request);
        let observed = Completion::Exited {
            exit: ExitStatus::default(),
            frame: Some(&frame),
        };
        queue.store.meter = Some(|_| Err(io::Error::other("indisponível")));
        assert!(matches!(
            queue.complete(&mut second, ProcessCleanup::ConfirmedEmpty, observed),
            Err(ScratchError::AllocationUnconfirmed)
        ));
        assert_eq!(queue.reserved_bytes(), 0);
        assert_eq!(fs::read(&path).unwrap(), before);
        drop(queue);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0);
        let mut queue = EchoQueue::open(&path, &root, &contract).unwrap();
        assert_eq!(
            queue.jobs().iter().map(|j| j.state).collect::<Vec<_>>(),
            [State::Interrupted, State::Interrupted, State::Queued]
        );

        // A ausência de resposta no cancelamento não dispensa medir
        // a reserva antes de publicar a libertação.
        use std::os::windows::process::ExitStatusExt;
        let mut third = queue.start(&[3]).unwrap().pop().unwrap();
        queue.issue(&mut third).unwrap();
        let before = fs::read(&path).unwrap();
        queue.store.meter = Some(doubled);
        assert!(matches!(
            queue.complete(
                &mut third,
                ProcessCleanup::ConfirmedEmpty,
                Completion::Cancelled(ExitStatus::from_raw(25))
            ),
            Err(ScratchError::AllocationUnconfirmed)
        ));
        assert_eq!(queue.reserved_bytes(), 0);
        assert_eq!(fs::read(&path).unwrap(), before);
        drop(queue);
        let reopened = EchoQueue::open(&path, &root, &contract).unwrap();
        assert!(reopened
            .jobs()
            .iter()
            .all(|job| job.state == State::Interrupted));
    }
}
