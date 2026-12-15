//! Diagnóstico offline de lotes de mensagens sintéticas já guardadas.
//!
//! O envelope delimita bytes, não é um protocolo de execução. Reutiliza os
//! parsers v1 existentes; não abre processos, ficheiros, canais ou rede.

use crate::adapter::{
    parse_canonical_integer, parse_descriptor, DescriptorError, MAX_DESCRIPTOR_BYTES,
};
use crate::exchange::{parse_request, parse_response, ExchangeError, Status, MAX_FRAME_BYTES};
use crate::SCHEMA_VERSION;
use std::collections::BTreeSet;
use std::fmt;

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
    let row = std::str::from_utf8(&input[..end])
        .map_err(|_| LogError::InvalidLength { field })?;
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
    let descriptor = parse_descriptor(
        version,
        take(&mut input, descriptor_bytes, "descriptor")?,
    )
    .map_err(LogError::Descriptor)?;
    let mut ids = BTreeSet::new();
    let mut summary = LogSummary {
        pairs,
        ok: 0,
        rejected: 0,
        request_payload_bytes: 0,
        response_payload_bytes: 0,
    };
    for pair in 1..=pairs {
        let request_bytes = length(&mut input, "request_bytes", MAX_FRAME_BYTES)?;
        let response_bytes = length(&mut input, "response_bytes", MAX_FRAME_BYTES)?;
        let request = parse_request(
            version,
            &descriptor,
            take(&mut input, request_bytes, "request")?,
        )
        .map_err(|error| LogError::Request { pair, error })?;
        if !ids.insert(request.request_id) {
            return Err(LogError::DuplicateRequest { pair });
        }
        let response = parse_response(
            version,
            &request,
            take(&mut input, response_bytes, "response")?,
        )
        .map_err(|error| LogError::Response { pair, error })?;
        match response.status {
            Status::Ok => summary.ok += 1,
            Status::Rejected => summary.rejected += 1,
        }
        summary.request_payload_bytes += request.payload.len();
        summary.response_payload_bytes += response.payload.len();
    }
    if !input.is_empty() {
        return Err(LogError::TrailingBytes);
    }
    Ok(summary)
}
