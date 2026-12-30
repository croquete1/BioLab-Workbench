//! Uma cópia não constitui prova de posse, identidade ou atualidade.
mod local;
use super::{checkpoint, parse_document, serialize, FileId, Job, QueueError, MAX_FILE_BYTES};
use crate::queue::{parse_number, scratch, State};
pub use checkpoint::{AttemptChange, PublicationChange};
pub(in crate::queue) use local::compare_settled;
pub use local::{
    check_local_reopening, inspect_local, inspect_waiting, review_local_publication,
    review_reopening, LocalObservation, ScratchInspection, ScratchReopeningReview,
    WaitingInspection,
};

const MAX_HEADER: usize = 256;
const BOUNDARY: &[u8] = b"\n===\n";
pub const MAX_DOCUMENT_BYTES: usize = MAX_FILE_BYTES as usize + MAX_HEADER;
pub const MAX_PUBLICATION_BYTES: usize =
    MAX_DOCUMENT_BYTES + BOUNDARY.len() - 1 + checkpoint::MAX_BYTES;

pub(super) struct Document<'a> {
    pub(super) header: &'a [u8],
    pub(super) version: u8,
    pin: Option<&'a str>,
    site: DeclaredSite,
    pub(super) jobs: Vec<Job>,
}

// Estas declarações servem apenas para recusar contradições. A abertura
// obtém as identidades operacionais diretamente do sistema de ficheiros.
struct DeclaredSite {
    slots: FileId,
    parent: FileId,
    lock: FileId,
    delivery: Option<FileId>,
}

impl DeclaredSite {
    fn contains(&self, id: FileId) -> bool {
        [self.slots, self.parent, self.lock].contains(&id)
    }

    fn consistent(&self) -> bool {
        self.slots != self.parent
            && self.slots != self.lock
            && self.parent != self.lock
            && self.delivery.is_none_or(|id| !self.contains(id))
    }
}

fn declared_number(value: Option<&str>) -> Result<u64, QueueError> {
    value
        .and_then(|v| parse_number(v, u64::MAX))
        .ok_or(QueueError::BindingMismatch)
}

fn follows_fifo(jobs: &[Job]) -> bool {
    let mut never_started = false;
    for job in jobs {
        // Só uma retoma pode voltar a pôr em espera um ID anterior a
        // outra tarefa já iniciada. Nesse caso conserva as tentativas.
        if never_started && job.attempts != 0 {
            return false;
        }
        if job.state == State::Queued {
            if job.attempt_limit_reached() {
                return false;
            }
            never_started |= job.attempts == 0;
        }
    }
    true
}

impl<'a> Document<'a> {
    pub(super) fn allows_image(&self, file: FileId) -> bool {
        // O documento e o bloqueio são ficheiros vizinhos. A pasta de
        // reservas e a de entrega podem estar noutro volume.
        file.0 == self.site.lock.0 && !self.site.contains(file) && self.site.delivery != Some(file)
    }

    pub(super) fn parse(bytes: &'a [u8]) -> Result<Self, QueueError> {
        if bytes.len() > MAX_DOCUMENT_BYTES {
            return Err(QueueError::FileTooLarge);
        }
        let end = bytes
            .iter()
            .take(MAX_HEADER)
            .position(|&b| b == b'\n')
            .ok_or(QueueError::BindingMismatch)?;
        let line = std::str::from_utf8(&bytes[..end]).map_err(|_| QueueError::BindingMismatch)?;
        let mut fields = line.split('\t');
        let (echo, shared) = match fields.next() {
            Some("biolab-scratch-queue") => (false, false),
            Some("biolab-scratch-echo") => (true, false),
            Some("biolab-shared-echo") => (true, true),
            _ => return Err(QueueError::BindingMismatch),
        };
        let version = match fields.next() {
            Some("1") if !echo => 1,
            Some("2") => 2,
            _ => return Err(QueueError::BindingMismatch),
        };
        if !matches!(fields.next(), Some("windows" | "linux")) {
            return Err(QueueError::BindingMismatch);
        }
        let mut identity = || -> Result<FileId, QueueError> {
            Ok((
                declared_number(fields.next())?,
                declared_number(fields.next())?,
            ))
        };
        let slots = identity()?;
        let parent = identity()?;
        let lock = identity()?;
        let pin = if echo {
            let pin = fields.next().ok_or(QueueError::BindingMismatch)?;
            crate::validate_reference(crate::SCHEMA_VERSION, scratch::ECHO_ADAPTER, pin)
                .map_err(|_| QueueError::BindingMismatch)?;
            Some(pin)
        } else {
            None
        };
        let adapter = if echo {
            scratch::ECHO_ADAPTER
        } else {
            scratch::ADAPTER
        };
        let site = DeclaredSite {
            slots,
            parent,
            lock,
            delivery: if shared {
                Some((slots.0, declared_number(fields.next())?))
            } else {
                None
            },
        };
        let limit = if shared {
            scratch::echo::SHARED_QUEUE_SLOTS
        } else {
            scratch::MAX_SLOTS
        };
        if fields.next().is_some() || (version == 2 && !site.consistent()) {
            return Err(QueueError::BindingMismatch);
        }
        let (header, body) = bytes.split_at(end + 1);
        let jobs = parse_document(body)?;
        if jobs
            .iter()
            .enumerate()
            .any(|(i, j)| j.id != i as u64 + 1 || j.adapter_id != adapter)
            || serialize(&jobs).as_bytes() != body
            || jobs.iter().filter(|j| j.state == State::Running).count() > limit
            || (version == 2 && !follows_fifo(&jobs))
        {
            return Err(QueueError::BindingMismatch);
        }
        Ok(Self {
            header,
            pin,
            site,
            version,
            jobs,
        })
    }

    fn summary(&self, publication: Publication) -> ScratchSummary {
        ScratchSummary::from_jobs(
            self.version,
            self.pin.is_some(),
            self.site.delivery.is_some(),
            publication,
            &self.jobs,
        )
    }
}

impl ScratchSummary {
    pub(in crate::queue) fn from_jobs(
        version: u8,
        echo: bool,
        shared: bool,
        publication: Publication,
        jobs: &[Job],
    ) -> Self {
        let mut summary = ScratchSummary {
            version,
            echo,
            shared,
            publication,
            job_count: jobs.len(),
            queued: 0,
            running: 0,
            interrupted: 0,
            succeeded: 0,
            failed: 0,
            cancelled: 0,
            total_attempts: 0,
        };
        for job in jobs {
            summary.total_attempts += u64::from(job.attempts);
            match job.state {
                State::Queued => summary.queued += 1,
                State::Running => summary.running += 1,
                State::Interrupted => summary.interrupted += 1,
                State::Succeeded => summary.succeeded += 1,
                State::Failed => summary.failed += 1,
                State::Cancelled => summary.cancelled += 1,
            }
        }
        summary
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Publication {
    Unchecked,
    Settled,
    Before,
    After,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ScratchSummary {
    pub version: u8,
    pub echo: bool,
    pub shared: bool,
    pub publication: Publication,
    pub job_count: usize,
    pub total_attempts: u64,
    pub queued: usize,
    pub running: usize,
    pub interrupted: usize,
    pub succeeded: usize,
    pub failed: usize,
    pub cancelled: usize,
}

/// A publicação visível e a diferença que ainda é possível observar.
/// Sem uma segunda imagem não há informação sobre a última alteração.
#[derive(Debug, PartialEq, Eq)]
pub struct PublicationReview {
    pub summary: ScratchSummary,
    pub change: Option<PublicationChange>,
    /// Ausente quando a entrada é uma cópia fornecida pelo operador.
    pub local: Option<LocalObservation>,
}

impl PublicationReview {
    fn new(
        doc: &Document<'_>,
        located: checkpoint::Located,
        local: Option<LocalObservation>,
    ) -> Self {
        Self {
            summary: doc.summary(located.position),
            change: located.change,
            local,
        }
    }
}

/// Resumo anónimo das versões 1 e 2. A versão 1 só admite diagnóstico.
pub fn describe_document(bytes: &[u8]) -> Result<ScratchSummary, QueueError> {
    Ok(Document::parse(bytes)?.summary(Publication::Unchecked))
}

/// Documento v2, linha `===`, registo de publicação. `None` indica dois
/// documentos bem formados mas divergentes. Não comprova identidades no SO.
pub fn check_publication(bytes: &[u8]) -> Result<Option<ScratchSummary>, QueueError> {
    Ok(review_publication(bytes)?.map(|review| review.summary))
}

/// Identifica exatamente as tarefas que diferem entre as duas imagens.
/// Não presume a execução de uma tarefa nem a origem do par apresentado.
pub fn review_publication(bytes: &[u8]) -> Result<Option<PublicationReview>, QueueError> {
    Ok(pair(bytes)?.map(|(doc, located)| PublicationReview::new(&doc, located, None)))
}

fn pair(bytes: &[u8]) -> Result<Option<(Document<'_>, checkpoint::Located)>, QueueError> {
    if bytes.len() > MAX_PUBLICATION_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    let split = bytes
        .windows(BOUNDARY.len())
        .position(|s| s == BOUNDARY)
        .ok_or(QueueError::DocumentChanged)?;
    let first = &bytes[..=split];
    let document = Document::parse(first)?;
    if document.version != 2 {
        return Err(QueueError::BindingMismatch);
    }
    let located = checkpoint::locate(first, &bytes[split + BOUNDARY.len()..], None)?;
    Ok(located.map(|located| (document, located)))
}
