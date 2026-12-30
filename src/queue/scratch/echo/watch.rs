//! Uma testemunha de processos pode sobreviver ao dono da fila sem reter
//! qualquer descritor das reservas. Não se cria uma testemunha a partir do
//! relatório, do PID ou de uma tentativa que já esteja interrompida.
mod delivery;
mod native;
mod progress;
pub use delivery::{
    DeliveryChoice, DeliveryGuard, DeliveryResult, EchoDelivery, InterruptedDelivery,
    StoppedDelivery, StoppingDelivery,
};
use native::NativeEnd;
use progress::Progress;

use super::{echo_request, EchoQueue, Job, LossReview, ProcessCleanup, ScratchError, State};
use crate::queue::storage::{RunningPublication, StorageSite};
use crate::queue::{QueueError, RecoveryError};
use crate::workspace::inventory::FileId;
use crate::workspace::ObjectReference;
use std::io::{self, Read};
use std::process::{Child, ChildStderr, ChildStdout, ExitStatus};
use std::sync::Arc;
use std::time::{Duration, Instant};

#[derive(PartialEq, Eq)]
enum Phase {
    Waiting,
    Active,
    Verified,
    Closed,
}

/// Referência exclusiva ao processo da testemunha local do supervisor.
/// O supervisor lança e recolhe a sua própria testemunha. Esta API não
/// inicia, sinaliza, termina nem adota processos encontrados no sistema.
#[must_use]
pub struct EchoWatch<'a> {
    witness: &'a mut Child,
    phase: Phase,
    target: Job,
    progress: Progress,
    site: StorageSite,
    root: FileId,
    path: std::path::PathBuf,
    slots: std::path::PathBuf,
    kind: super::Kind,
    _parent: ObjectReference,
    _marker: Arc<std::fs::File>,
    _directories: Vec<ObjectReference>,
    binding: Arc<()>,
    deadline: Instant,
}

#[derive(PartialEq, Eq)]
enum ChannelPhase {
    Pending,
    Rejected,
    Received,
    Accepted,
    Finished,
}

/// Canais retirados diretamente do mesmo Child. As leituras são limitadas
/// em bytes e bloqueantes. O supervisor mantém o seu prazo e faz as
/// leituras fora da thread de decisão. Uma leitura falhada consome o canal.
#[must_use]
pub struct WatchChannel {
    notification: ChildStderr,
    output: ChildStdout,
    expected: Vec<u8>,
    binding: Arc<()>,
    phase: ChannelPhase,
}

impl WatchChannel {
    pub fn read_ready(mut self) -> io::Result<Self> {
        self.receive_ready()?;
        Ok(self)
    }

    /// Manter a custódia dos pipes para observar a saída mesmo se a
    /// prontidão for recusada. Depois de uma falha, não aceitar nova leitura.
    pub fn receive_ready(&mut self) -> io::Result<()> {
        let pending = self.phase == ChannelPhase::Pending;
        self.phase = ChannelPhase::Rejected;
        if !pending {
            return Err(io::Error::other("canal já lido"));
        }
        // Primeiro o tipo e o pedido. Um diálogo sem área partilhada
        // nunca deve ficar à espera dos 16 bytes de uma identidade.
        let mut header = [0; 5];
        self.notification.read_exact(&mut header)?;
        if header != self.expected[..5] {
            return Err(io::Error::other("prontidão divergente"));
        }
        if self.expected.len() != 5 {
            let mut identity = [0; 16];
            self.notification.read_exact(&mut identity)?;
            if identity != self.expected[5..] {
                return Err(io::Error::other("pasta de entrega divergente"));
            }
            let mut extent = [0; native::EXTENT_BYTES];
            self.notification.read_exact(&mut extent)?;
            self.expected.extend(extent);
            native::live_extent(&self.expected)?;
        }
        self.phase = ChannelPhase::Received;
        Ok(())
    }

    pub fn read_end(mut self) -> io::Result<Self> {
        if self.phase != ChannelPhase::Accepted
            || self.expected[0] == delivery::TAG
            || NativeEnd::read(&mut self.notification, &self.expected)? != NativeEnd::SupervisorLost
            || self.output.read(&mut [0])? != 0
        {
            return Err(io::Error::other("fim da observação por confirmar"));
        }
        self.phase = ChannelPhase::Finished;
        Ok(self)
    }
}

fn unconfirmed() -> ScratchError {
    RecoveryError::CleanupUnconfirmed.into()
}

fn status(child: &mut Child) -> Result<Option<ExitStatus>, ScratchError> {
    child.try_wait().map_err(|_| unconfirmed())
}

impl EchoWatch<'_> {
    /// Ligar uma única mensagem de prontidão à publicação em curso.
    pub fn ready(&mut self, signal: &mut WatchChannel) -> Result<(), ScratchError> {
        let waiting = self.phase == Phase::Waiting;
        self.phase = Phase::Closed;
        if !waiting
            || !Arc::ptr_eq(&self.binding, &signal.binding)
            || signal.phase != ChannelPhase::Received
        {
            return Err(unconfirmed());
        }
        let publication = self.running_publication()?;
        self.progress.ready(publication)?;
        self.require_live()?;
        signal.phase = ChannelPhase::Accepted;
        self.phase = Phase::Active;
        Ok(())
    }

    fn require_live(&mut self) -> Result<(), ScratchError> {
        if status(self.witness)?.is_some() || Instant::now() >= self.deadline {
            return Err(unconfirmed());
        }
        Ok(())
    }

    fn running_publication(&mut self) -> Result<RunningPublication, ScratchError> {
        self.require_live()?;
        if crate::workspace::directory_id(&self.slots)? != self.root {
            return Err(ScratchError::Selection);
        }
        let mut active = self.target.clone();
        active.state = State::Running;
        Ok(self
            .site
            .observe_running(&self.path, self.root, &self.kind, &active)?)
    }

    /// Sondagem sem espera e sem abrir outro processo pelo número de PID.
    pub fn exit_status(&mut self) -> Result<Option<ExitStatus>, ScratchError> {
        if !matches!(self.phase, Phase::Active | Phase::Verified) {
            return Err(unconfirmed());
        }
        status(self.witness).inspect_err(|_| self.phase = Phase::Closed)
    }

    /// O prazo inclui a confirmação de saída. Uma prova obtida a tempo
    /// continua disponível durante a revisão posterior da interrupção.
    pub fn finish(&mut self, signal: WatchChannel) -> Result<(), ScratchError> {
        let active = self.phase == Phase::Active;
        self.phase = Phase::Closed;
        if !active
            || !Arc::ptr_eq(&self.binding, &signal.binding)
            || signal.phase != ChannelPhase::Finished
            || !status(self.witness)?.is_some_and(|exit| exit.success())
            || Instant::now() >= self.deadline
        {
            return Err(unconfirmed());
        }
        self.phase = Phase::Verified;
        Ok(())
    }

    fn require_success(&mut self) -> Result<(), ScratchError> {
        match self.exit_status()? {
            Some(exit) if exit.success() && self.phase == Phase::Verified => Ok(()),
            Some(exit) if exit.success() => Err(unconfirmed()),
            Some(_) => {
                self.phase = Phase::Closed;
                Err(unconfirmed())
            }
            None => Err(RecoveryError::ProcessesRemaining.into()),
        }
    }

    pub(in crate::queue::scratch) fn check_recovery(
        &mut self,
        review: &super::ScratchReopeningReview,
        job: &Job,
        original: &[Job],
    ) -> Result<(), ScratchError> {
        self.check_site(review)?;
        self.progress.check_review(&self.path, review, original)?;
        if self.target != *job {
            return Err(ScratchError::Selection);
        }
        self.require_success()
    }

    fn check_site(&self, review: &super::ScratchReopeningReview) -> Result<(), ScratchError> {
        self.kind.verify_layout(self.root)?;
        if crate::workspace::directory_id(&self.slots)? != self.root
            || !review.matches_origin(&self.path, self.root, self.site, &self.kind)
        {
            return Err(ScratchError::Selection);
        }
        Ok(())
    }
}

impl EchoQueue {
    fn scope(&self) -> Result<(StorageSite, FileId), ScratchError> {
        let queue = &self.store.queue;
        let site = queue.storage_site();
        let root = queue.tracking().ok_or(QueueError::BindingMismatch)?.root;
        Ok((site, root))
    }

    /// Ligar antes do arranque o processo observado à pertença da fila,
    /// à chave, ao adaptador e ao próximo número de tentativa.
    pub fn watch_next<'a>(
        &mut self,
        id: u64,
        witness: &'a mut Child,
    ) -> Result<(EchoWatch<'a>, WatchChannel), ScratchError> {
        let deadline = Instant::now() + Duration::from_secs(self.descriptor.requirements.timeout_s);
        let tag = if self.shared.is_some() { b'S' } else { b'R' };
        self.bind_next(id, witness, tag, deadline)
    }

    fn bind_next<'a>(
        &mut self,
        id: u64,
        witness: &'a mut Child,
        tag: u8,
        deadline: Instant,
    ) -> Result<(EchoWatch<'a>, WatchChannel), ScratchError> {
        self.store.check()?;
        let _idle = self.idle()?;
        let mut target = self
            .store
            .queue
            .get(id)
            .ok_or(QueueError::UnknownJob)?
            .clone();
        if target.state != State::Queued {
            return Err(ScratchError::Selection);
        }
        target.validate_transition(State::Running)?;
        target.attempts += 1;
        self.bind(target, witness, tag, deadline)
    }

    fn bind<'a>(
        &self,
        mut target: Job,
        witness: &'a mut Child,
        tag: u8,
        deadline: Instant,
    ) -> Result<(EchoWatch<'a>, WatchChannel), ScratchError> {
        let (site, root) = self.scope()?;
        if status(witness)?.is_some() || Instant::now() >= deadline {
            return Err(ScratchError::Selection);
        }
        target.state = State::Interrupted;
        let request = echo_request(target.id, target.attempts, &self.descriptor, Vec::new());
        let number = u32::try_from(request.request_id).map_err(|_| ScratchError::Selection)?;
        let mut expected = vec![tag];
        expected.extend_from_slice(&number.to_be_bytes());
        if let Some(shared) = &self.shared {
            expected.extend_from_slice(&root.0.to_be_bytes());
            expected.extend_from_slice(&shared.directories.delivery.1.to_be_bytes());
        }
        let binding = Arc::new(());
        let path = std::path::absolute(&self.store.queue.path).map_err(QueueError::from)?;
        let kind = super::shared::kind(&self.descriptor.artifact_sha256, self.shared.as_ref());
        let parent = site.retain_parent(&path)?;
        let directories = kind.retain_directories(&self.store.root, root)?;
        if witness.stderr.is_none() || witness.stdout.is_none() {
            return Err(unconfirmed());
        }
        let channel = WatchChannel {
            binding: Arc::clone(&binding),
            expected,
            notification: witness.stderr.take().ok_or_else(unconfirmed)?,
            output: witness.stdout.take().ok_or_else(unconfirmed)?,
            phase: ChannelPhase::Pending,
        };
        Ok((
            EchoWatch {
                witness,
                phase: Phase::Waiting,
                target,
                progress: Progress::Bound(self.jobs().into()),
                site,
                root,
                binding,
                path,
                deadline,
                slots: self.store.root.clone(),
                kind,
                _parent: parent,
                _marker: self.store.queue.retain_marker(),
                _directories: directories,
            },
            channel,
        ))
    }

    fn check_watched(
        &mut self,
        items: &mut [(&LossReview, &mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(), ScratchError> {
        self.store.check_reviews(items.iter().map(|(r, _, _)| *r))?;
        let scope = self.scope()?;
        let kind = super::shared::kind(&self.descriptor.artifact_sha256, self.shared.as_ref());
        for (review, watch, tree) in &mut *items {
            let id = review.id();
            let job = self.store.queue.current_attempt(
                id.job_id,
                id.attempt,
                Some(&self.descriptor.adapter_id),
            )?;
            if (watch.site, watch.root) != scope || watch.kind != kind || job != &watch.target {
                return Err(ScratchError::Selection);
            }
            tree.require_empty()?;
            watch.progress.check_reopened(&self.store.queue)?;
            watch.require_success()?;
        }
        Ok(())
    }

    pub(in crate::queue::scratch) fn prepare_watched<'a>(
        &'a mut self,
        items: &mut [(&LossReview, &mut EchoWatch<'_>, ProcessCleanup)],
        idle: Option<&'a super::DeliveryLease>,
    ) -> Result<WatchedRecovery<'a>, ScratchError> {
        self.check_watched(items)?;
        match (&self.shared, idle) {
            (Some(owner), Some(guard)) => guard.check_owner(owner)?,
            (None, None) => {}
            _ => return Err(ScratchError::Selection),
        }
        Ok(WatchedRecovery { queue: self, idle })
    }

    /// Após perda da abertura, uma declaração de árvore vazia não basta.
    /// Conferir cada testemunha antes da única publicação do lote.
    pub fn retry_watched(
        &mut self,
        items: &mut [(&LossReview, &mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(), ScratchError> {
        self.store.check_reviews(items.iter().map(|(r, _, _)| *r))?;
        let idle = self.idle()?;
        self.prepare_watched(items, idle.as_ref())?.publish(items)
    }
}

// Impede outra entrega no volume partilhado entre a primeira confirmação
// sob bloqueio, as desistências e a única publicação das retomas.
pub(in crate::queue::scratch) struct WatchedRecovery<'a> {
    queue: &'a mut EchoQueue,
    idle: Option<&'a super::DeliveryLease>,
}

impl WatchedRecovery<'_> {
    pub(in crate::queue::scratch) fn store(&mut self) -> &mut crate::queue::scratch::ScratchQueue {
        &mut self.queue.store
    }

    pub(in crate::queue::scratch) fn publish(
        self,
        items: &mut [(&LossReview, &mut EchoWatch<'_>, ProcessCleanup)],
    ) -> Result<(), ScratchError> {
        self.queue.check_watched(items)?;
        if let Some(guard) = self.idle {
            guard.verify()?;
        }
        let observed = items
            .iter()
            .map(|(review, _, tree)| (*review, *tree))
            .collect::<Vec<_>>();
        self.queue.store.retry(&observed)?;
        for (review, watch, _) in items {
            watch.phase = Phase::Closed;
            self.queue.confirmed_here.remove(&review.id());
        }
        Ok(())
    }
}
