//! Diagnóstico offline de lotes de mensagens sintéticas já guardadas.
//!
//! O envelope delimita bytes, não é um protocolo de execução. Reutiliza os
//! parsers v1 existentes; não abre processos, ficheiros, canais ou rede.

use crate::adapter::{
    parse_canonical_integer, parse_descriptor, AdapterDescriptor, DescriptorError,
    MAX_DESCRIPTOR_BYTES,
};
use crate::exchange::{
    parse_request_view, parse_response_view, ExchangeError, RequestView, ResponseView, Status,
    MAX_FRAME_BYTES,
};
use crate::SCHEMA_VERSION;
use std::collections::BTreeSet;
use std::fmt;
use std::io::{self, BufReader, Read, Take};

const MAGIC: &[u8] = b"biolab-exchange-log\t1\n";
const MAX_ROW_BYTES: usize = 64;
pub const MAX_PAIRS: usize = 32;
/// Duas linhas de comprimento por par e duas no cabeçalho, mais os bytes delimitados.
pub const MAX_LOG_BYTES: usize = MAGIC.len()
    + 2 * MAX_ROW_BYTES
    + MAX_DESCRIPTOR_BYTES
    + MAX_PAIRS * (2 * MAX_ROW_BYTES + 2 * MAX_FRAME_BYTES);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LogSummary {
    pub pairs: usize,
    pub ok: usize,
    pub rejected: usize,
    pub request_payload_bytes: usize,
    pub response_payload_bytes: usize,
}

/// Só os campos necessários para conferir uma resposta, sem conteúdo opaco.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PairSummary {
    pub request_id: u64,
    pub operation: &'static str,
    pub status: Status,
    pub request_payload_bytes: usize,
    pub response_payload_bytes: usize,
}

/// O descritor provém do próprio lote. Um nome e versão iguais não garantem
/// que os requisitos ou o artefacto sejam os mesmos de outro documento.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LogDescription {
    pub descriptor: AdapterDescriptor,
    pub summary: LogSummary,
    pub pairs: Vec<PairSummary>,
}

impl LogSummary {
    fn empty(pairs: usize) -> Self {
        Self {
            pairs,
            ok: 0,
            rejected: 0,
            request_payload_bytes: 0,
            response_payload_bytes: 0,
        }
    }

    fn record(&mut self, request: RequestView<'_>, response: ResponseView<'_>) -> PairSummary {
        match response.status {
            Status::Ok => self.ok += 1,
            Status::Rejected => self.rejected += 1,
        }
        self.request_payload_bytes += request.payload.len();
        self.response_payload_bytes += response.payload.len();
        PairSummary {
            request_id: request.request_id,
            operation: request.operation,
            status: response.status,
            request_payload_bytes: request.payload.len(),
            response_payload_bytes: response.payload.len(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LogError {
    UnsupportedVersion,
    TooLarge,
    InvalidHeader,
    InvalidLength { field: &'static str },
    Truncated { field: &'static str },
    Descriptor(DescriptorError),
    Request { pair: usize, error: ExchangeError },
    Response { pair: usize, error: ExchangeError },
    DuplicateRequest { pair: usize },
    TrailingBytes,
}

impl fmt::Display for LogError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedVersion => f.write_str("versão de contrato não suportada"),
            Self::TooLarge => f.write_str("lote excede o limite de bytes"),
            Self::InvalidHeader => f.write_str("cabeçalho do lote inválido"),
            Self::InvalidLength { field } => write!(f, "comprimento inválido: {field}"),
            Self::Truncated { field } => write!(f, "lote truncado: {field}"),
            Self::Descriptor(error) => write!(f, "descritor inválido: {error}"),
            Self::Request { pair, error } => write!(f, "par {pair}, pedido: {error}"),
            Self::Response { pair, error } => write!(f, "par {pair}, resposta: {error}"),
            Self::DuplicateRequest { pair } => write!(f, "par {pair}: ID de pedido repetido"),
            Self::TrailingBytes => f.write_str("bytes após o último par declarado"),
        }
    }
}

impl std::error::Error for LogError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Descriptor(error) => Some(error),
            Self::Request { error, .. } | Self::Response { error, .. } => Some(error),
            _ => None,
        }
    }
}

// Comprimentos só em ASCII decimal canónico. A procura de LF é limitada;
// o payload não é descodificado, separado por marcadores ou interpretado.
fn length(input: &mut &[u8], field: &'static str, max: usize) -> Result<usize, LogError> {
    let end = input[..input.len().min(MAX_ROW_BYTES)]
        .iter()
        .position(|&byte| byte == b'\n')
        .ok_or(LogError::InvalidLength { field })?;
    let row = std::str::from_utf8(&input[..end]).map_err(|_| LogError::InvalidLength { field })?;
    let (name, value) = row
        .split_once('\t')
        .ok_or(LogError::InvalidLength { field })?;
    if name != field {
        return Err(LogError::InvalidLength { field });
    }
    let count = parse_canonical_integer(value, max as u64)
        .filter(|&value| value > 0)
        .ok_or(LogError::InvalidLength { field })? as usize;
    *input = &input[end + 1..];
    Ok(count)
}

fn take<'a>(input: &mut &'a [u8], count: usize, field: &'static str) -> Result<&'a [u8], LogError> {
    if input.len() < count {
        return Err(LogError::Truncated { field });
    }
    let (bytes, remainder) = input.split_at(count);
    *input = remainder;
    Ok(bytes)
}

/// Validar integralmente o envelope e todos os pares; nunca devolver payloads.
pub fn check_log(version: &str, bytes: &[u8]) -> Result<LogSummary, LogError> {
    if version != SCHEMA_VERSION {
        return Err(LogError::UnsupportedVersion);
    }
    if bytes.len() > MAX_LOG_BYTES {
        return Err(LogError::TooLarge);
    }
    let mut input = bytes.strip_prefix(MAGIC).ok_or(LogError::InvalidHeader)?;
    let descriptor_bytes = length(&mut input, "descriptor_bytes", MAX_DESCRIPTOR_BYTES)?;
    let pairs = length(&mut input, "pair_count", MAX_PAIRS)?;
    let descriptor = parse_descriptor(version, take(&mut input, descriptor_bytes, "descriptor")?)
        .map_err(LogError::Descriptor)?;
    let mut ids = BTreeSet::new();
    let mut summary = LogSummary::empty(pairs);
    for pair in 1..=pairs {
        let request_bytes = length(&mut input, "request_bytes", MAX_FRAME_BYTES)?;
        let response_bytes = length(&mut input, "response_bytes", MAX_FRAME_BYTES)?;
        let request = parse_request_view(
            version,
            &descriptor,
            take(&mut input, request_bytes, "request")?,
        )
        .map_err(|error| LogError::Request { pair, error })?;
        if !ids.insert(request.request_id) {
            return Err(LogError::DuplicateRequest { pair });
        }
        let response = parse_response_view(
            version,
            &request,
            take(&mut input, response_bytes, "response")?,
        )
        .map_err(|error| LogError::Response { pair, error })?;
        summary.record(request, response);
    }
    if !input.is_empty() {
        return Err(LogError::TrailingBytes);
    }
    Ok(summary)
}

/// Falha do contrato ou da leitura do stream fornecido pelo chamador.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LogReadError {
    Contract(LogError),
    Read(io::ErrorKind),
}

impl From<LogError> for LogReadError {
    fn from(error: LogError) -> Self {
        Self::Contract(error)
    }
}

impl fmt::Display for LogReadError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Contract(error) => fmt::Display::fmt(error, f),
            Self::Read(kind) => write!(f, "falha de leitura ({kind:?})"),
        }
    }
}

impl std::error::Error for LogReadError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Contract(error) => Some(error),
            Self::Read(_) => None,
        }
    }
}

struct LogReader<R> {
    reader: BufReader<Take<R>>,
    eof: bool,
}

impl<R: Read> LogReader<R> {
    fn new(reader: R) -> Self {
        Self {
            reader: BufReader::with_capacity(8192, reader.take((MAX_LOG_BYTES + 1) as u64)),
            eof: false,
        }
    }

    fn read_some(&mut self, out: &mut [u8]) -> Result<usize, LogReadError> {
        if self.eof || out.is_empty() {
            return Ok(0);
        }
        loop {
            match self.reader.read(out) {
                Ok(0) => {
                    self.eof = true;
                    return Ok(0);
                }
                Ok(count) => return Ok(count),
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                Err(error) => return Err(LogReadError::Read(error.kind())),
            }
        }
    }

    fn fill(&mut self, out: &mut [u8]) -> Result<bool, LogReadError> {
        let mut offset = 0;
        while offset < out.len() {
            let count = self.read_some(&mut out[offset..])?;
            if count == 0 {
                return Ok(false);
            }
            offset += count;
        }
        Ok(true)
    }

    fn block(&mut self, out: &mut [u8], field: &'static str) -> Result<(), LogReadError> {
        if !self.fill(out)? {
            return Err(LogError::Truncated { field }.into());
        }
        Ok(())
    }

    fn length(&mut self, field: &'static str, max: usize) -> Result<usize, LogReadError> {
        let mut row = [0; MAX_ROW_BYTES];
        for index in 0..MAX_ROW_BYTES {
            if !self.fill(&mut row[index..=index])? {
                break;
            }
            if row[index] == b'\n' {
                return length(&mut &row[..=index], field, max).map_err(Into::into);
            }
        }
        Err(LogError::InvalidLength { field }.into())
    }

    fn drain(&mut self) -> Result<usize, LogReadError> {
        let mut scratch = [0; 8192];
        let mut total = 0;
        loop {
            let count = self.read_some(&mut scratch)?;
            if count == 0 {
                return Ok(total);
            }
            total += count;
        }
    }
}

fn check_stream<R: Read>(
    version: &str,
    input: &mut LogReader<R>,
    mut record: impl FnMut(PairSummary, &[u8]),
) -> Result<(AdapterDescriptor, LogSummary), LogReadError> {
    let mut magic = [0; MAGIC.len()];
    if !input.fill(&mut magic)? || magic.as_slice() != MAGIC {
        return Err(LogError::InvalidHeader.into());
    }
    let descriptor_bytes = input.length("descriptor_bytes", MAX_DESCRIPTOR_BYTES)?;
    let pairs = input.length("pair_count", MAX_PAIRS)?;
    let mut descriptor_buffer = [0; MAX_DESCRIPTOR_BYTES];
    input.block(&mut descriptor_buffer[..descriptor_bytes], "descriptor")?;
    let descriptor = parse_descriptor(version, &descriptor_buffer[..descriptor_bytes])
        .map_err(LogError::Descriptor)?;

    // Alocar uma vez, independentemente do número de pares. Nunca conservar
    // payloads de pares anteriores nem materializar o envelope completo.
    let mut request_buffer = vec![0; MAX_FRAME_BYTES];
    let mut response_buffer = vec![0; MAX_FRAME_BYTES];
    let mut ids = BTreeSet::new();
    let mut summary = LogSummary::empty(pairs);
    for pair in 1..=pairs {
        let request_bytes = input.length("request_bytes", MAX_FRAME_BYTES)?;
        let response_bytes = input.length("response_bytes", MAX_FRAME_BYTES)?;
        let request_frame = &mut request_buffer[..request_bytes];
        input.block(request_frame, "request")?;
        let request = parse_request_view(version, &descriptor, request_frame)
            .map_err(|error| LogError::Request { pair, error })?;
        if !ids.insert(request.request_id) {
            return Err(LogError::DuplicateRequest { pair }.into());
        }
        let response_frame = &mut response_buffer[..response_bytes];
        input.block(response_frame, "response")?;
        let response = parse_response_view(version, &request, response_frame)
            .map_err(|error| LogError::Response { pair, error })?;
        record(summary.record(request, response), request.payload);
    }
    Ok((descriptor, summary))
}

/// Validar um lote sem conservar todos os bytes. Não abre canais nem processos.
///
/// Tal como a leitura integral anterior, uma falha de transporte prevalece
/// sobre sintaxe inválida, e o excesso global prevalece sobre erros internos.
/// Por isso, mesmo após um erro de contrato, consumir até à primeira EOF ou
/// MAX_LOG_BYTES + 1. O chamador continua responsável pelo prazo do stream.
pub fn check_log_reader(version: &str, reader: &mut impl Read) -> Result<LogSummary, LogReadError> {
    read_log(version, reader, |_, _| {}).map(|(_, summary)| summary)
}

/// Descrever o lote numa passagem. Nenhuma linha é entregue antes de validar
/// o último par, a ausência de bytes adicionais e os limites globais.
pub fn describe_log_reader(
    version: &str,
    reader: &mut impl Read,
) -> Result<LogDescription, LogReadError> {
    let mut pairs = Vec::new();
    let (descriptor, summary) = read_log(version, reader, |pair, _| pairs.push(pair))?;
    Ok(LogDescription {
        descriptor,
        summary,
        pairs,
    })
}

// O observador interno pode comparar o pedido original sem conservar um
// segundo lote. O callback não deve publicar efeitos antes do EOF confirmado.
pub(crate) fn read_log(
    version: &str,
    reader: &mut impl Read,
    record: impl FnMut(PairSummary, &[u8]),
) -> Result<(AdapterDescriptor, LogSummary), LogReadError> {
    if version != SCHEMA_VERSION {
        return Err(LogError::UnsupportedVersion.into());
    }
    let mut input = LogReader::new(reader);
    let result = check_stream(version, &mut input, record);
    if matches!(result, Err(LogReadError::Read(_))) {
        return result;
    }
    let trailing = input.drain()?;
    if input.reader.get_ref().limit() == 0 {
        return Err(LogError::TooLarge.into());
    }
    if result.is_ok() && trailing != 0 {
        return Err(LogError::TrailingBytes.into());
    }
    result
}
