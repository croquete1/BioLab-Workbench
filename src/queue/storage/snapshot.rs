//! Uma cópia não constitui prova de posse, identidade ou atualidade.
mod local;
use super::{checkpoint, parse_document, serialize, Job, QueueError, MAX_FILE_BYTES};
use crate::queue::{parse_number, scratch, State};
pub use local::{check_local_reopening, inspect_local, PendingAttempt, ScratchInspection};

const MAX_HEADER: usize = 256;
const BOUNDARY: &[u8] = b"\n===\n";
pub const MAX_DOCUMENT_BYTES: usize = MAX_FILE_BYTES as usize + MAX_HEADER;
pub const MAX_PUBLICATION_BYTES: usize =
    MAX_DOCUMENT_BYTES + BOUNDARY.len() - 1 + checkpoint::MAX_BYTES;

pub(super) struct Document<'a> {
    pub(super) header: &'a [u8],
    pub(super) version: u8,
    pin: Option<&'a str>,
    shared: bool,
    pub(super) jobs: Vec<Job>,
}

impl<'a> Document<'a> {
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
        // Analisar os seis números sem criar identidades para uso operacional.
        let mut ids = [0; 6];
        for value in &mut ids {
            *value = fields
                .next()
                .and_then(|v| parse_number(v, u64::MAX))
                .ok_or(QueueError::BindingMismatch)?;
        }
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
        let limit = if shared {
            let delivery = fields
                .next()
                .and_then(|v| parse_number(v, u64::MAX))
                .ok_or(QueueError::BindingMismatch)?;
            if ids[1] == delivery {
                return Err(QueueError::BindingMismatch);
            }
            scratch::echo::SHARED_QUEUE_SLOTS
        } else {
            scratch::MAX_SLOTS
        };
        if fields.next().is_some() {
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
        {
            return Err(QueueError::BindingMismatch);
        }
        Ok(Self {
            header,
            pin,
            shared,
            version,
            jobs,
        })
    }

    fn summary(&self, publication: Publication) -> ScratchSummary {
        let mut summary = ScratchSummary {
            version: self.version,
            echo: self.pin.is_some(),
            shared: self.shared,
            publication,
            job_count: self.jobs.len(),
            queued: 0,
            running: 0,
            interrupted: 0,
            succeeded: 0,
            failed: 0,
            cancelled: 0,
            total_attempts: 0,
        };
        for job in &self.jobs {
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

/// Resumo anónimo das versões 1 e 2. A versão 1 só admite diagnóstico.
pub fn describe_document(bytes: &[u8]) -> Result<ScratchSummary, QueueError> {
    Ok(Document::parse(bytes)?.summary(Publication::Unchecked))
}

/// Documento v2, linha `===`, registo de publicação. `None` indica dois
/// documentos bem formados mas divergentes. Não comprova identidades no SO.
pub fn check_publication(bytes: &[u8]) -> Result<Option<ScratchSummary>, QueueError> {
    Ok(pair(bytes)?.map(|(doc, position, _)| doc.summary(position)))
}

fn pair(bytes: &[u8]) -> Result<Option<(Document<'_>, Publication, super::FileId)>, QueueError> {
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
    let position = checkpoint::locate(first, &bytes[split + BOUNDARY.len()..])?;
    Ok(position.map(|(position, file)| (document, position, file)))
}
