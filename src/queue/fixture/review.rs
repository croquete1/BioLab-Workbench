//! Confrontar pares do contrato com uma fotografia ou com os originais
//! ainda na posse do observador. Nenhum destes percursos altera a fila.
use super::contract::{ATTEMPTS_PER_JOB, LAST_FIXTURE_JOB};
use super::{FixtureAttempt, Reply};
use crate::exchange::Status;
use crate::exchange_log::{self, LogDescription, LogReadError, PairSummary, MAX_PAIRS};
use crate::queue::history::HistoryError;
use crate::queue::{Queue, State, TrackedSnapshot};
use crate::recovery::{AttemptId, ReleaseError};
use std::fmt;
use std::io::Read;
use std::path::Path;

#[derive(Debug)]
pub enum LogReviewError {
    Input(LogReadError),
    Snapshot(HistoryError),
    Custody(ReleaseError),
    Selection,
    UnknownJob(usize),
    WrongAdapter(usize),
    StaleAttempt(usize),
    WrongState(usize),
    DifferentOriginal(usize),
}

impl fmt::Display for LogReviewError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Input(error) => error.fmt(out),
            Self::Snapshot(error) => error.fmt(out),
            Self::Custody(error) => error.fmt(out),
            Self::Selection => {
                out.write_str("seleção de tentativas ausente, repetida ou incompleta")
            }
            Self::UnknownJob(n) => write!(out, "par {n} sem tarefa elegível na fila"),
            Self::WrongAdapter(n) => write!(out, "adaptador divergente no par {n}"),
            Self::StaleAttempt(n) => write!(out, "tentativa divergente no par {n}"),
            Self::WrongState(n) => write!(out, "estado da fila incompatível com o par {n}"),
            Self::DifferentOriginal(n) => write!(out, "par {n} diferente da entrega registada"),
        }
    }
}

impl std::error::Error for LogReviewError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Input(error) => Some(error),
            Self::Snapshot(error) => Some(error),
            Self::Custody(error) => Some(error),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AttemptMatch {
    pub id: AttemptId,
    pub request_id: u64,
    pub state: State,
    /// Associação na fotografia. Não comprova a existência física da área.
    pub area_registered: bool,
}

#[derive(Debug)]
pub struct FixtureLog {
    pub exchange: LogDescription,
    pub attempts: Vec<AttemptMatch>,
}

fn match_pair(
    snapshot: &TrackedSnapshot,
    adapter: &str,
    pair: PairSummary,
    number: usize,
) -> Result<AttemptMatch, LogReviewError> {
    let mut matched = match_jobs(snapshot.jobs(), adapter, pair, number)?;
    matched.area_registered = snapshot.tracking.areas.contains_key(&matched.id.job_id);
    Ok(matched)
}

pub(in crate::queue) fn match_jobs(
    jobs: &[crate::queue::Job],
    adapter: &str,
    pair: PairSummary,
    number: usize,
) -> Result<AttemptMatch, LogReviewError> {
    // O parser garante request_id positivo. O último intervalo incompleto
    // de IDs v1 nunca é emitido pela submissão, mesmo na primeira tentativa.
    let slot = pair.request_id - 1;
    let job_id = slot / ATTEMPTS_PER_JOB + 1;
    let attempt = (slot % ATTEMPTS_PER_JOB + 1) as u32;
    if job_id > LAST_FIXTURE_JOB {
        return Err(LogReviewError::UnknownJob(number));
    }
    let index = jobs
        .binary_search_by_key(&job_id, |job| job.id)
        .map_err(|_| LogReviewError::UnknownJob(number))?;
    let job = &jobs[index];
    if job.adapter_id != adapter {
        return Err(LogReviewError::WrongAdapter(number));
    }
    if job.attempts != attempt {
        return Err(LogReviewError::StaleAttempt(number));
    }
    // Mesmo um eco válido pode ter sido seguido de uma saída não zero.
    if !matches!(
        (job.state, pair.status),
        (State::Failed, _) | (State::Succeeded, Status::Ok)
    ) {
        return Err(LogReviewError::WrongState(number));
    }
    Ok(AttemptMatch {
        id: AttemptId { job_id, attempt },
        request_id: pair.request_id,
        state: job.state,
        area_registered: false,
    })
}

impl FixtureLog {
    /// Confere também a estabilidade da fotografia antes e depois do lote.
    pub fn from_file(
        path: &Path,
        version: &str,
        reader: &mut impl Read,
    ) -> Result<Self, LogReviewError> {
        if version != crate::SCHEMA_VERSION {
            return Err(LogReviewError::Input(
                exchange_log::LogError::UnsupportedVersion.into(),
            ));
        }
        TrackedSnapshot::with_file(path, |snapshot| snapshot.check_fixture_log(version, reader))
            .map_err(LogReviewError::Snapshot)?
    }
}

impl TrackedSnapshot {
    /// Conferência parcial explícita. A fotografia não contém os bytes de
    /// entrada, a versão do adaptador, o digest ou a saída nativa do processo.
    pub fn check_fixture_log(
        &self,
        version: &str,
        reader: &mut impl Read,
    ) -> Result<FixtureLog, LogReviewError> {
        let exchange =
            exchange_log::describe_log_reader(version, reader).map_err(LogReviewError::Input)?;
        let attempts = exchange
            .pairs
            .iter()
            .enumerate()
            .map(|(index, pair)| {
                match_pair(self, &exchange.descriptor.adapter_id, *pair, index + 1)
            })
            .collect::<Result<_, _>>()?;
        Ok(FixtureLog { exchange, attempts })
    }
}

/// Conferência mais forte antes de entregar as guardas à reconciliação.
/// Exige a seleção exata de tentativas publicadas, em qualquer ordem, e a
/// igualdade dos bytes, do descritor completo e da resposta com cada recibo.
/// Não aceita recibos fornecidos pelo chamador ou reconstruídos do TSV.
pub fn check_recorded_log(
    queue: &Queue,
    originals: &[&FixtureAttempt],
    version: &str,
    reader: &mut impl Read,
) -> Result<LogDescription, LogReviewError> {
    if !(1..=MAX_PAIRS).contains(&originals.len()) {
        return Err(LogReviewError::Selection);
    }
    let mut expected = std::collections::BTreeMap::new();
    let descriptor = originals[0].descriptor();
    for attempt in originals {
        let (receipt, payload) = attempt.recorded().ok_or(LogReviewError::Selection)?;
        if attempt.descriptor() != descriptor
            || !matches!(receipt.reply, Reply::Valid(_))
            || expected
                .insert(receipt.request_id, (receipt, payload))
                .is_some()
        {
            return Err(LogReviewError::Selection);
        }
    }
    let mut pairs = Vec::with_capacity(originals.len());
    let mut mismatch = None;
    let (observed, summary) = exchange_log::read_log(version, reader, |pair, bytes| {
        pairs.push(pair);
        let same = expected
            .remove(&pair.request_id)
            .is_some_and(|(receipt, payload)| {
                receipt.reply == Reply::Valid(pair.status) && payload == bytes
            });
        if !same {
            mismatch.get_or_insert(pairs.len());
        }
    })
    .map_err(LogReviewError::Input)?;
    if observed != *descriptor {
        return Err(LogReviewError::DifferentOriginal(1));
    }
    if let Some(number) = mismatch {
        return Err(LogReviewError::DifferentOriginal(number));
    }
    if !expected.is_empty() {
        return Err(LogReviewError::Selection);
    }
    queue
        .check_document()
        .map_err(|error| LogReviewError::Custody(error.into()))?;
    for attempt in originals {
        attempt
            .check_recorded(queue)
            .map_err(LogReviewError::Custody)?;
        let (receipt, _) = attempt.recorded().ok_or(LogReviewError::Selection)?;
        if queue.get(receipt.id.job_id).map(|job| job.state) != Some(receipt.state) {
            return Err(LogReviewError::Selection);
        }
    }
    queue
        .check_document()
        .map_err(|error| LogReviewError::Custody(error.into()))?;
    Ok(LogDescription {
        descriptor: observed,
        summary,
        pairs,
    })
}
