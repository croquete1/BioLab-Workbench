//! Diagnóstico do contrato fixo. O registo transportável não restitui
//! uma testemunha, uma guarda de ficheiro ou uma autorização de execução.
use super::{
    fixed_payload, AdapterDescriptor, AttemptId, EchoAttempt, EchoContract, EchoQueue,
    FixtureReceipt, Phase, ScratchError, State, MAX_SLOTS, SLOT_BYTES,
};
use crate::exchange::Status;
use crate::exchange_log::{self, LogError};
use crate::queue::fixture::{match_jobs, LogReviewError, Reply};
use crate::queue::scratch::{review_reopening, Publication};
use crate::queue::QueueError;
use std::collections::BTreeSet;
use std::fmt::{self, Write as _};
use std::io::Read;
use std::path::Path;
use std::process::ExitStatus;
use std::sync::Arc;
use std::time::Duration;

#[path = "../../../adapter_json.rs"]
mod adapter_json;

#[derive(Debug)]
pub enum EchoReviewError {
    Queue(QueueError),
    Log(LogReviewError),
}

impl From<QueueError> for EchoReviewError {
    fn from(error: QueueError) -> Self {
        Self::Queue(error)
    }
}

impl From<LogReviewError> for EchoReviewError {
    fn from(error: LogReviewError) -> Self {
        Self::Log(error)
    }
}

impl fmt::Display for EchoReviewError {
    fn fmt(&self, output: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Queue(_) => output.write_str("publicação do eco indisponível ou divergente"),
            Self::Log(error) => error.fmt(output),
        }
    }
}

impl std::error::Error for EchoReviewError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        Some(match self {
            Self::Queue(error) => error,
            Self::Log(error) => error,
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EchoReply {
    Valid(Status),
    Invalid,
    NotExpected,
}

impl EchoReply {
    fn as_str(self) -> &'static str {
        match self {
            Self::Valid(status) => status.as_str(),
            Self::Invalid => "invalid",
            Self::NotExpected => "not_expected",
        }
    }

    pub fn payload_bytes(self) -> Option<usize> {
        match self {
            Self::Valid(Status::Ok) => Some(SLOT_BYTES),
            Self::Valid(Status::Rejected) => Some(0),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct EchoOutcome {
    pub id: AttemptId,
    pub request_id: u64,
    pub state: State,
    pub reply: EchoReply,
    /// Estado de saída do supervisor, não do processo que ele observa.
    pub supervisor_exit: Option<i32>,
    /// Desde a ligação dos canais até à conferência da saída pelo dono.
    pub observation: Option<Duration>,
    /// Desde a ligação até confirmar uma árvore antes incerta. Ausente no percurso direto.
    pub tree_recheck: Option<Duration>,
    pub captured_bytes: Option<u64>,
}

impl EchoOutcome {
    pub(super) fn observed(receipt: FixtureReceipt, exit: ExitStatus, elapsed: Duration) -> Self {
        let reply = match receipt.reply {
            Reply::Valid(status) => EchoReply::Valid(status),
            Reply::Malformed(_) | Reply::Missing => EchoReply::Invalid,
            Reply::NotExpected => EchoReply::NotExpected,
        };
        Self {
            id: receipt.id,
            request_id: receipt.request_id,
            state: receipt.state,
            reply,
            supervisor_exit: exit.code(),
            observation: Some(elapsed),
            tree_recheck: None,
            captured_bytes: receipt.captured_bytes,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Source {
    Saved,
    Observed,
    AfterLoss,
}

/// Apenas os percursos de conferência podem construir este relatório.
#[derive(Debug)]
pub struct EchoOutcomes {
    descriptor: AdapterDescriptor,
    shared: bool,
    source: Source,
    rows: Vec<EchoOutcome>,
}

impl EchoQueue {
    /// A ordem é a da seleção. Só as entregas publicadas pelo supervisor
    /// partilhado conservam a observação. Não aceita recibos do chamador.
    pub fn delivery_report(
        &mut self,
        attempts: &[&EchoAttempt],
    ) -> Result<EchoOutcomes, ScratchError> {
        if self.shared.is_none() || !(1..=MAX_SLOTS).contains(&attempts.len()) {
            return Err(ScratchError::Selection);
        }
        self.store.check()?;
        let mut jobs = BTreeSet::new();
        let mut rows = Vec::with_capacity(attempts.len());
        let queue = &self.store.queue;
        for attempt in attempts {
            let Phase::Reported(outcome) = attempt.phase else {
                return Err(ScratchError::Selection);
            };
            let id = attempt.id();
            if !Arc::ptr_eq(&attempt.owner.opening, queue.opening())
                || id != outcome.id
                || !jobs.insert(id.job_id)
                || queue
                    .current_attempt(id.job_id, id.attempt, Some(&self.descriptor.adapter_id))?
                    .state
                    != outcome.state
            {
                return Err(ScratchError::Selection);
            }
            rows.push(outcome);
        }
        self.store.check()?;
        Ok(EchoOutcomes::observed(self.descriptor.clone(), rows))
    }
}

impl EchoOutcomes {
    pub(super) fn observed(descriptor: AdapterDescriptor, rows: Vec<EchoOutcome>) -> Self {
        Self {
            descriptor,
            shared: true,
            source: Source::Observed,
            rows,
        }
    }

    pub(super) fn after_loss(descriptor: AdapterDescriptor, row: EchoOutcome) -> Self {
        Self {
            descriptor,
            shared: true,
            source: Source::AfterLoss,
            rows: vec![row],
        }
    }

    /// Lê o fluxo sem bloquear o dono. As duas observações locais devem
    /// coincidir, incluindo a identidade dos originais e a publicação.
    pub fn check_saved(
        path: &Path,
        root: &Path,
        version: &str,
        input: &mut impl Read,
    ) -> Result<Self, EchoReviewError> {
        if version != crate::SCHEMA_VERSION {
            return Err(LogReviewError::Input(LogError::UnsupportedVersion.into()).into());
        }
        let review = review_reopening(path, root)?;
        let summary = review.publication().summary;
        if !summary.echo || summary.publication != Publication::Settled {
            return Err(QueueError::BindingMismatch.into());
        }
        review.check_layout()?;
        let contract = EchoContract::pinned()?;
        let expected = fixed_payload();
        let mut different = None;
        let mut pairs = Vec::new();
        let (descriptor, _) = exchange_log::read_log(version, input, |pair, bytes| {
            pairs.push(pair);
            if bytes != expected {
                different.get_or_insert(pairs.len());
            }
        })
        .map_err(LogReviewError::Input)?;
        if descriptor != contract.descriptor {
            return Err(LogReviewError::WrongAdapter(1).into());
        }
        if let Some(number) = different {
            return Err(LogReviewError::DifferentOriginal(number).into());
        }
        let jobs = review.original_jobs()?;
        let mut rows = Vec::with_capacity(pairs.len());
        for (index, pair) in pairs.into_iter().enumerate() {
            let matched = match_jobs(&jobs, &descriptor.adapter_id, pair, index + 1)?;
            // No perfil partilhado o eco normal só pode terminar com
            // sucesso do supervisor. Uma resposta válida com saída
            // não zero não permite publicar a conclusão.
            if summary.shared && pair.status == Status::Ok && matched.state != State::Succeeded {
                return Err(LogReviewError::WrongState(index + 1).into());
            }
            rows.push(EchoOutcome {
                id: matched.id,
                request_id: pair.request_id,
                state: matched.state,
                reply: EchoReply::Valid(pair.status),
                supervisor_exit: None,
                observation: None,
                tree_recheck: None,
                captured_bytes: None,
            });
        }
        review.recheck()?;
        Ok(Self {
            descriptor,
            shared: summary.shared,
            source: Source::Saved,
            rows,
        })
    }

    pub fn rows(&self) -> &[EchoOutcome] {
        &self.rows
    }

    pub fn descriptor(&self) -> &AdapterDescriptor {
        &self.descriptor
    }

    /// Sem chaves, identidade de ficheiro, conteúdo ou nomes locais.
    pub fn to_json(&self) -> String {
        let source = match self.source {
            Source::Observed => "observed_delivery",
            Source::AfterLoss => "observed_after_loss",
            Source::Saved => "saved_pairs",
        };
        let extended = self.source == Source::AfterLoss
            || self.rows.iter().any(|row| row.tree_recheck.is_some());
        let version = if extended { 2 } else { 1 };
        let mut output = format!(
            r#"{{"schema_version":{version},"scope":"declared_echo_outcomes","source":"{source}","shared":{},"descriptor":"#,
            self.shared
        );
        adapter_json::append_adapter_json(&mut output, &self.descriptor);
        write!(output, r#","count":{},"outcomes":["#, self.rows.len()).unwrap();
        for (index, row) in self.rows.iter().enumerate() {
            if index != 0 {
                output.push(',');
            }
            write!(
                output,
                concat!(
                    r#"{{"job_id":{},"attempt":{},"request_id":{},"state":"{}","reply":"{}","#,
                    r#""request_payload_bytes":{},"response_payload_bytes":{},"supervisor_exit":{},"#,
                    r#""observation_ns":{},"captured_bytes":{}"#,
                ),
                row.id.job_id, row.id.attempt, row.request_id, row.state.as_str(), row.reply.as_str(),
                SLOT_BYTES, number(row.reply.payload_bytes()), number(row.supervisor_exit),
                number(row.observation.map(|value| value.as_nanos())), number(row.captured_bytes)
            ).unwrap();
            if extended {
                write!(
                    output,
                    r#","tree_recheck_ns":{}"#,
                    number(row.tree_recheck.map(|t| t.as_nanos()))
                )
                .unwrap();
            }
            output.push('}');
        }
        output.push_str(r#"],"original_verified":false,"native_exit_verified":false,"ownership_verified":false,"cleanup_authorized":false,"execution_authorized":false}"#);
        output
    }
}

fn number(value: Option<impl fmt::Display>) -> String {
    value.map_or_else(|| "null".to_owned(), |value| value.to_string())
}
