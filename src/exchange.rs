//! Contrato de mensagens entre o núcleo e um adaptador externo (v1), ADR-001 opção B.
//!
//! Só valida bytes já recebidos. Não cria processos, não abre canais, não localiza nem
//! executa adaptadores e não concede autorização. A única operação v1 é
//! `fixture-echo`, sintética e sem significado biológico, destinada a provar o contrato.

use crate::adapter::{parse_canonical_integer, parse_version, AdapterDescriptor, Version};
use crate::{valid_identifier, SCHEMA_VERSION};
use std::fmt;

/// Limite do cabeçalho de uma mensagem, sem o payload.
pub const MAX_HEADER_BYTES: usize = 1_024;
/// Limite do payload; não é quota nem capacidade observada.
pub const MAX_PAYLOAD_BYTES: usize = 65_536;
pub const MAX_FRAME_BYTES: usize = MAX_HEADER_BYTES + MAX_PAYLOAD_BYTES;
pub const MAX_REQUEST_ID: u64 = 4_294_967_295;

/// Linha que separa o cabeçalho do payload; o cabeçalho usa só LF.
pub const SEPARATOR: &[u8] = b"---\n";

/// Operações admitidas em v1. Qualquer outra fica fora do âmbito do contrato.
pub const FIXTURE_ECHO: &str = "fixture-echo";
pub const OPERATIONS: [&str; 1] = [FIXTURE_ECHO];

pub const REQUEST_FIELDS: [&str; 6] = [
    "contract",
    "request_id",
    "adapter_id",
    "adapter_version",
    "operation",
    "payload_bytes",
];

pub const RESPONSE_FIELDS: [&str; 7] = [
    "contract",
    "request_id",
    "adapter_id",
    "adapter_version",
    "operation",
    "status",
    "payload_bytes",
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Status {
    Ok,
    Rejected,
}

impl Status {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Ok => "ok",
            Self::Rejected => "rejected",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Request {
    pub request_id: u64,
    pub adapter_id: String,
    pub adapter_version: Version,
    pub operation: &'static str,
    pub payload: Vec<u8>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Response {
    pub request_id: u64,
    pub status: Status,
    pub payload: Vec<u8>,
}

// Vistas internas ligadas aos frames originais. A API pública mantém a
// propriedade dos dados; consumidores de diagnóstico não precisam de cópias.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct RequestView<'a> {
    pub(crate) request_id: u64,
    adapter_id: &'a str,
    adapter_version: Version,
    pub(crate) operation: &'static str,
    pub(crate) payload: &'a [u8],
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct ResponseView<'a> {
    request_id: u64,
    pub(crate) status: Status,
    pub(crate) payload: &'a [u8],
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExchangeError {
    UnsupportedVersion,
    FrameTooLarge,
    Empty,
    MissingSeparator,
    InvalidEncoding,
    InvalidRow { line: usize },
    UnexpectedField { line: usize, expected: &'static str },
    MissingField { field: &'static str },
    InvalidValue { line: usize, field: &'static str },
    OutOfScopeOperation,
    PayloadTooLarge,
    TruncatedPayload,
    TrailingBytes,
    AdapterMismatch,
    ResponseMismatch { field: &'static str },
    RejectedWithPayload,
    EchoMismatch,
}

impl fmt::Display for ExchangeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // Os diagnósticos citam apenas nomes do esquema, nunca valores ou payload.
        match self {
            Self::UnsupportedVersion => f.write_str("versão de contrato não suportada"),
            Self::FrameTooLarge => f.write_str("mensagem excede o limite de bytes"),
            Self::Empty => f.write_str("mensagem vazia"),
            Self::MissingSeparator => f.write_str("separador de payload em falta"),
            Self::InvalidEncoding => f.write_str("cabeçalho com codificação inválida"),
            Self::InvalidRow { line } => write!(f, "linha {line}: formato inválido"),
            Self::UnexpectedField { line, expected } => {
                write!(f, "linha {line}: campo inesperado, esperado {expected}")
            }
            Self::MissingField { field } => write!(f, "campo em falta: {field}"),
            Self::InvalidValue { line, field } => {
                write!(f, "linha {line}: valor inválido para {field}")
            }
            Self::OutOfScopeOperation => f.write_str("operação fora do âmbito do contrato v1"),
            Self::PayloadTooLarge => f.write_str("payload excede o limite de bytes"),
            Self::TruncatedPayload => f.write_str("payload truncado"),
            Self::TrailingBytes => f.write_str("bytes após o payload declarado"),
            Self::AdapterMismatch => f.write_str("adaptador diferente do descritor"),
            Self::ResponseMismatch { field } => {
                write!(f, "resposta não corresponde ao pedido: {field}")
            }
            Self::RejectedWithPayload => f.write_str("resposta rejected com payload"),
            Self::EchoMismatch => f.write_str("payload de fixture-echo diferente do pedido"),
        }
    }
}

impl std::error::Error for ExchangeError {}

/// Separa cabeçalho e payload e valida os campos pela ordem canónica.
fn split_frame<'a, const N: usize>(
    version: &str,
    frame: &'a [u8],
    fields: &'static [&'static str; N],
) -> Result<([&'a str; N], &'a [u8]), ExchangeError> {
    if version != SCHEMA_VERSION {
        return Err(ExchangeError::UnsupportedVersion);
    }
    if frame.len() > MAX_FRAME_BYTES {
        return Err(ExchangeError::FrameTooLarge);
    }
    if frame.is_empty() {
        return Err(ExchangeError::Empty);
    }
    // O separador tem de começar uma linha; procurar só dentro do limite do cabeçalho.
    let window = &frame[..frame.len().min(MAX_HEADER_BYTES + SEPARATOR.len())];
    let header_end = if window.starts_with(SEPARATOR) {
        Some(0)
    } else {
        window
            .windows(SEPARATOR.len() + 1)
            .position(|bytes| bytes[0] == b'\n' && &bytes[1..] == SEPARATOR)
            .map(|position| position + 1)
    };
    let header_end = match header_end {
        Some(end) if end <= MAX_HEADER_BYTES => end,
        Some(_) => return Err(ExchangeError::FrameTooLarge),
        None if frame.len() > MAX_HEADER_BYTES => return Err(ExchangeError::FrameTooLarge),
        None => return Err(ExchangeError::MissingSeparator),
    };
    let header =
        std::str::from_utf8(&frame[..header_end]).map_err(|_| ExchangeError::InvalidEncoding)?;
    let payload = &frame[header_end + SEPARATOR.len()..];

    let mut values: [&str; N] = [""; N];
    let mut seen = 0;
    // Cada linha termina em LF; CR, tabulações extra e espaços não são normalizados.
    for (index, row) in header.split_terminator('\n').enumerate() {
        let line = index + 1;
        if seen == N {
            return Err(ExchangeError::InvalidRow { line });
        }
        let (key, value) = row
            .split_once('\t')
            .ok_or(ExchangeError::InvalidRow { line })?;
        if value.contains('\t') || value.contains('\r') {
            return Err(ExchangeError::InvalidRow { line });
        }
        let expected = fields[seen];
        if key != expected {
            return Err(ExchangeError::UnexpectedField { line, expected });
        }
        values[seen] = value;
        seen += 1;
    }
    if seen < N {
        return Err(ExchangeError::MissingField {
            field: fields[seen],
        });
    }
    if values[0] != SCHEMA_VERSION {
        return Err(ExchangeError::UnsupportedVersion);
    }
    Ok((values, payload))
}

fn invalid(fields: &'static [&'static str], index: usize) -> ExchangeError {
    ExchangeError::InvalidValue {
        line: index + 1,
        field: fields[index],
    }
}

fn parse_request_id(value: &str, fields: &'static [&'static str]) -> Result<u64, ExchangeError> {
    parse_canonical_integer(value, MAX_REQUEST_ID)
        .filter(|id| *id >= 1)
        .ok_or_else(|| invalid(fields, 1))
}

/// Confirma o tamanho sem copiar; materializar só depois de aceitar a mensagem.
fn bounded_payload<'a>(
    declared: &str,
    payload: &'a [u8],
    fields: &'static [&'static str],
    index: usize,
) -> Result<&'a [u8], ExchangeError> {
    let declared =
        parse_canonical_integer(declared, u64::MAX).ok_or_else(|| invalid(fields, index))?;
    if declared > MAX_PAYLOAD_BYTES as u64 {
        return Err(ExchangeError::PayloadTooLarge);
    }
    let declared = declared as usize;
    match payload.len() {
        length if length < declared => Err(ExchangeError::TruncatedPayload),
        length if length > declared => Err(ExchangeError::TrailingBytes),
        _ => Ok(payload),
    }
}

fn parse_operation(value: &str) -> Result<&'static str, ExchangeError> {
    // Correspondência exata; nomes desconhecidos são fora do âmbito, não erro de sintaxe.
    OPERATIONS
        .iter()
        .copied()
        .find(|operation| *operation == value)
        .ok_or(ExchangeError::OutOfScopeOperation)
}

/// Valida um pedido contra o descritor já validado do adaptador.
pub fn parse_request(
    version: &str,
    descriptor: &AdapterDescriptor,
    frame: &[u8],
) -> Result<Request, ExchangeError> {
    let view = parse_request_view(version, descriptor, frame)?;
    Ok(Request {
        request_id: view.request_id,
        adapter_id: view.adapter_id.to_owned(),
        adapter_version: view.adapter_version,
        operation: view.operation,
        payload: view.payload.to_vec(),
    })
}

pub(crate) fn parse_request_view<'a>(
    version: &str,
    descriptor: &AdapterDescriptor,
    frame: &'a [u8],
) -> Result<RequestView<'a>, ExchangeError> {
    let fields = &REQUEST_FIELDS;
    let (values, payload) = split_frame(version, frame, fields)?;
    let request_id = parse_request_id(values[1], fields)?;
    // split_frame já confirmou a versão do contrato.
    if !valid_identifier(values[2]) {
        return Err(invalid(fields, 2));
    }
    let adapter_version = parse_version(values[3]).ok_or_else(|| invalid(fields, 3))?;
    if values[2] != descriptor.adapter_id || adapter_version != descriptor.adapter_version {
        return Err(ExchangeError::AdapterMismatch);
    }
    let operation = parse_operation(values[4])?;
    let payload = bounded_payload(values[5], payload, fields, 5)?;
    Ok(RequestView {
        request_id,
        adapter_id: values[2],
        adapter_version,
        operation,
        payload,
    })
}

/// Valida uma resposta contra o pedido a que alegadamente responde.
pub fn parse_response(
    version: &str,
    request: &Request,
    frame: &[u8],
) -> Result<Response, ExchangeError> {
    let request = RequestView {
        request_id: request.request_id,
        adapter_id: &request.adapter_id,
        adapter_version: request.adapter_version,
        operation: request.operation,
        payload: &request.payload,
    };
    let view = parse_response_view(version, &request, frame)?;
    Ok(Response {
        request_id: view.request_id,
        status: view.status,
        payload: view.payload.to_vec(),
    })
}

pub(crate) fn parse_response_view<'a>(
    version: &str,
    request: &RequestView<'_>,
    frame: &'a [u8],
) -> Result<ResponseView<'a>, ExchangeError> {
    let fields = &RESPONSE_FIELDS;
    let (values, payload) = split_frame(version, frame, fields)?;
    let request_id = parse_request_id(values[1], fields)?;
    if request_id != request.request_id {
        return Err(ExchangeError::ResponseMismatch {
            field: "request_id",
        });
    }
    if values[2] != request.adapter_id {
        return Err(ExchangeError::ResponseMismatch {
            field: "adapter_id",
        });
    }
    let adapter_version = parse_version(values[3]).ok_or_else(|| invalid(fields, 3))?;
    if adapter_version != request.adapter_version {
        return Err(ExchangeError::ResponseMismatch {
            field: "adapter_version",
        });
    }
    if values[4] != request.operation {
        return Err(ExchangeError::ResponseMismatch { field: "operation" });
    }
    let status = match values[5] {
        "ok" => Status::Ok,
        "rejected" => Status::Rejected,
        _ => return Err(invalid(fields, 5)),
    };
    let payload = bounded_payload(values[6], payload, fields, 6)?;
    match status {
        Status::Rejected if !payload.is_empty() => Err(ExchangeError::RejectedWithPayload),
        // fixture-echo prova o transporte: o payload devolvido tem de ser idêntico.
        Status::Ok if payload != request.payload => Err(ExchangeError::EchoMismatch),
        _ => Ok(ResponseView {
            request_id,
            status,
            payload,
        }),
    }
}

/// Serializa um pedido canónico (usado para fixtures e testes de ida e volta).
pub fn encode_request(request: &Request) -> Vec<u8> {
    let mut frame = format!(
        "contract\t{SCHEMA_VERSION}\nrequest_id\t{}\nadapter_id\t{}\nadapter_version\t{}\noperation\t{}\npayload_bytes\t{}\n",
        request.request_id,
        request.adapter_id,
        request.adapter_version,
        request.operation,
        request.payload.len()
    )
    .into_bytes();
    frame.extend_from_slice(SEPARATOR);
    frame.extend_from_slice(&request.payload);
    frame
}

/// Serializa uma resposta canónica ao pedido indicado.
pub fn encode_response(request: &Request, response: &Response) -> Vec<u8> {
    let mut frame = format!(
        "contract\t{SCHEMA_VERSION}\nrequest_id\t{}\nadapter_id\t{}\nadapter_version\t{}\noperation\t{}\nstatus\t{}\npayload_bytes\t{}\n",
        response.request_id,
        request.adapter_id,
        request.adapter_version,
        request.operation,
        response.status.as_str(),
        response.payload.len()
    )
    .into_bytes();
    frame.extend_from_slice(SEPARATOR);
    frame.extend_from_slice(&response.payload);
    frame
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adapter::parse_descriptor;

    // Fixture sintética: identificadores e bytes sem significado biológico.
    const DESCRIPTOR: &str = "adapter_id\tfixture-adapter\nadapter_version\t1.2.3\nbackend\tcpu\ncpu_threads\t1\nmemory_mib\t64\nvram_mib\t0\ndisk_mib\t0\ntimeout_s\t10\nnetwork\tnone\nartifact_sha256\tabcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789\n";

    fn descriptor() -> AdapterDescriptor {
        parse_descriptor("1", DESCRIPTOR.as_bytes()).unwrap()
    }

    fn request(payload: &[u8]) -> Request {
        Request {
            request_id: 7,
            adapter_id: "fixture-adapter".to_owned(),
            adapter_version: Version {
                major: 1,
                minor: 2,
                patch: 3,
            },
            operation: "fixture-echo",
            payload: payload.to_vec(),
        }
    }

    fn header(rows: &[(&str, &str)]) -> Vec<u8> {
        let mut frame: Vec<u8> = rows
            .iter()
            .flat_map(|(key, value)| format!("{key}\t{value}\n").into_bytes())
            .collect();
        frame.extend_from_slice(SEPARATOR);
        frame
    }

    fn request_rows<'a>(overrides: &[(usize, &'a str)]) -> Vec<(&'static str, &'a str)> {
        let defaults = ["1", "7", "fixture-adapter", "1.2.3", "fixture-echo", "3"];
        REQUEST_FIELDS
            .iter()
            .zip(defaults)
            .enumerate()
            .map(|(index, (key, value))| {
                let value = overrides
                    .iter()
                    .find(|(position, _)| *position == index)
                    .map_or(value, |(_, replacement)| replacement);
                (*key, value)
            })
            .collect()
    }

    fn parse(frame: &[u8]) -> Result<Request, ExchangeError> {
        parse_request("1", &descriptor(), frame)
    }

    #[test]
    fn validated_payload_borrows_original_bytes() {
        let data = vec![b'x'; MAX_PAYLOAD_BYTES];
        let length = data.len().to_string();
        let validated = bounded_payload(&length, &data, &RESPONSE_FIELDS, 6).unwrap();
        assert!(std::ptr::eq(validated, data.as_slice()));
        assert_eq!(
            bounded_payload("65535", &data, &RESPONSE_FIELDS, 6),
            Err(ExchangeError::TrailingBytes)
        );
        assert_eq!(
            bounded_payload("65536", &data[..data.len() - 1], &RESPONSE_FIELDS, 6),
            Err(ExchangeError::TruncatedPayload)
        );
        assert_eq!(
            bounded_payload("65537", &data, &RESPONSE_FIELDS, 6),
            Err(ExchangeError::PayloadTooLarge)
        );
    }

    #[test]
    fn exchange_views_borrow_frames_and_preserve_owned_api() {
        let sent = request(&[b'x'; MAX_PAYLOAD_BYTES]);
        let descriptor = descriptor();
        let request_frame = encode_request(&sent);
        let view = parse_request_view("1", &descriptor, &request_frame).unwrap();
        assert!(std::ptr::eq(
            view.payload,
            &request_frame[request_frame.len() - MAX_PAYLOAD_BYTES..]
        ));
        assert_eq!(
            parse_request("1", &descriptor, &request_frame),
            Ok(sent.clone())
        );
        for status in [Status::Ok, Status::Rejected] {
            let response = Response {
                request_id: sent.request_id,
                status,
                payload: if status == Status::Ok {
                    sent.payload.clone()
                } else {
                    Vec::new()
                },
            };
            let frame = encode_response(&sent, &response);
            let parsed = parse_response_view("1", &view, &frame).unwrap();
            assert!(std::ptr::eq(
                parsed.payload,
                &frame[frame.len() - response.payload.len()..]
            ));
            assert_eq!(parsed.status, status);
            assert_eq!(parse_response("1", &sent, &frame), Ok(response));
            // O caminho emprestado e o público devolvem o mesmo erro.
            let truncated = &frame[..frame.len() - 1];
            assert_eq!(
                parse_response_view("1", &view, truncated).unwrap_err(),
                parse_response("1", &sent, truncated).unwrap_err()
            );
        }
    }

    #[test]
    fn large_response_rejections_preserve_error_precedence() {
        let sent = request(&[b'a'; MAX_PAYLOAD_BYTES]);
        let mut reply = Response {
            request_id: sent.request_id,
            status: Status::Ok,
            payload: sent.payload.clone(),
        };
        // A divergência só aparece no último byte.
        reply.payload[MAX_PAYLOAD_BYTES - 1] = b'b';
        let frame = encode_response(&sent, &reply);
        assert_eq!(
            parse_response("1", &sent, &frame),
            Err(ExchangeError::EchoMismatch)
        );
        assert_eq!(
            parse_response("1", &sent, &frame[..frame.len() - 1]),
            Err(ExchangeError::TruncatedPayload)
        );
        reply.status = Status::Rejected;
        assert_eq!(
            parse_response("1", &sent, &encode_response(&sent, &reply)),
            Err(ExchangeError::RejectedWithPayload)
        );
        reply.payload.clear();
        assert_eq!(
            parse_response("1", &sent, &encode_response(&sent, &reply)),
            Ok(reply)
        );
    }

    #[test]
    fn round_trip_of_canonical_exchange_including_binary_and_empty_payloads() {
        for payload in [
            &b"abc"[..],
            b"",
            b"\x00\xff\n---\n\r\t",
            &[b'z'; MAX_PAYLOAD_BYTES],
        ] {
            let sent = request(payload);
            let parsed = parse(&encode_request(&sent)).unwrap();
            assert_eq!(parsed, sent);
            let reply = Response {
                request_id: 7,
                status: Status::Ok,
                payload: payload.to_vec(),
            };
            assert_eq!(
                parse_response("1", &parsed, &encode_response(&parsed, &reply)),
                Ok(reply)
            );
            let rejected = Response {
                request_id: 7,
                status: Status::Rejected,
                payload: Vec::new(),
            };
            assert_eq!(
                parse_response("1", &parsed, &encode_response(&parsed, &rejected)),
                Ok(rejected)
            );
        }
    }

    #[test]
    fn rejects_unsupported_contract_versions() {
        let frame = encode_request(&request(b"abc"));
        for version in ["", "0", "2", "1.0", " 1"] {
            assert_eq!(
                parse_request(version, &descriptor(), &frame),
                Err(ExchangeError::UnsupportedVersion)
            );
        }
        for value in ["0", "2", "01", "1 "] {
            let mut frame = header(&request_rows(&[(0, value)]));
            frame.extend_from_slice(b"abc");
            assert_eq!(
                parse(&frame),
                Err(ExchangeError::UnsupportedVersion),
                "{value}"
            );
        }
    }

    #[test]
    fn rejects_excess_data() {
        let mut frame = header(&request_rows(&[(5, "65537")]));
        frame.extend_from_slice(&[b'z'; MAX_PAYLOAD_BYTES + 1]);
        assert_eq!(parse(&frame), Err(ExchangeError::PayloadTooLarge));
        let declared = header(&request_rows(&[(5, "18446744073709551615")]));
        assert_eq!(parse(&declared), Err(ExchangeError::PayloadTooLarge));
        assert_eq!(
            parse(&vec![b'x'; MAX_FRAME_BYTES + 1]),
            Err(ExchangeError::FrameTooLarge)
        );
        // Cabeçalho acima do limite, mesmo com separador posterior.
        let mut long = format!("contract\t1\n{}\n", "x".repeat(MAX_HEADER_BYTES)).into_bytes();
        long.extend_from_slice(SEPARATOR);
        assert_eq!(parse(&long), Err(ExchangeError::FrameTooLarge));
        // Payload declarado acima do limite na resposta.
        let sent = request(b"abc");
        let mut reply = header(&[
            ("contract", "1"),
            ("request_id", "7"),
            ("adapter_id", "fixture-adapter"),
            ("adapter_version", "1.2.3"),
            ("operation", "fixture-echo"),
            ("status", "ok"),
            ("payload_bytes", "65537"),
        ]);
        reply.extend_from_slice(b"abc");
        assert_eq!(
            parse_response("1", &sent, &reply),
            Err(ExchangeError::PayloadTooLarge)
        );
    }

    #[test]
    fn rejects_transport_failures() {
        let full = encode_request(&request(b"abc"));
        assert_eq!(parse(b""), Err(ExchangeError::Empty));
        // Qualquer corte antes do fim do payload falha; nunca há resultado parcial.
        let separator_end = full.len() - 3;
        for cut in 1..full.len() {
            let result = parse(&full[..cut]);
            if cut >= separator_end {
                assert_eq!(result, Err(ExchangeError::TruncatedPayload), "{cut}");
            } else {
                assert!(result.is_err(), "{cut}");
            }
        }
        let mut extra = full.clone();
        extra.push(b'!');
        assert_eq!(parse(&extra), Err(ExchangeError::TrailingBytes));
        let no_separator: Vec<u8> = full[..separator_end - SEPARATOR.len()].to_vec();
        assert_eq!(parse(&no_separator), Err(ExchangeError::MissingSeparator));
        let crlf = String::from_utf8(full[..separator_end].to_vec())
            .unwrap()
            .replace('\n', "\r\n");
        assert!(parse(crlf.as_bytes()).is_err());
        let mut invalid_utf8 = b"contract\t\xff\n".to_vec();
        invalid_utf8.extend_from_slice(SEPARATOR);
        assert_eq!(parse(&invalid_utf8), Err(ExchangeError::InvalidEncoding));
    }

    #[test]
    fn rejects_out_of_scope_operations() {
        for operation in [
            "run",
            "execute",
            "shell",
            "Fixture-echo",
            "fixture-echo ",
            "",
            "fixture-echo\u{0}",
        ] {
            let mut frame = header(&request_rows(&[(4, operation)]));
            frame.extend_from_slice(b"abc");
            assert_eq!(
                parse(&frame),
                Err(ExchangeError::OutOfScopeOperation),
                "{operation:?}"
            );
        }
    }

    #[test]
    fn rejects_adapter_identity_different_from_descriptor() {
        for (index, value) in [(2, "other-adapter"), (3, "1.2.4"), (3, "2.2.3")] {
            let mut frame = header(&request_rows(&[(index, value)]));
            frame.extend_from_slice(b"abc");
            assert_eq!(parse(&frame), Err(ExchangeError::AdapterMismatch));
        }
        for (index, value) in [(2, "../x"), (2, "Fixture"), (3, "1.2"), (3, "01.2.3")] {
            let mut frame = header(&request_rows(&[(index, value)]));
            frame.extend_from_slice(b"abc");
            assert!(matches!(
                parse(&frame),
                Err(ExchangeError::InvalidValue { .. })
            ));
        }
    }

    #[test]
    fn rejects_malformed_headers() {
        let mut rows = request_rows(&[]);
        rows.swap(1, 2);
        let mut frame = header(&rows);
        frame.extend_from_slice(b"abc");
        assert_eq!(
            parse(&frame),
            Err(ExchangeError::UnexpectedField {
                line: 2,
                expected: "request_id"
            })
        );
        let rows = request_rows(&[]);
        assert_eq!(
            parse(&header(&rows[..5])),
            Err(ExchangeError::MissingField {
                field: "payload_bytes"
            })
        );
        let mut extra = request_rows(&[]);
        extra.push(("extra", "x"));
        assert_eq!(
            parse(&header(&extra)),
            Err(ExchangeError::InvalidRow { line: 7 })
        );
        for id in ["0", "4294967296", "07", "-1", ""] {
            let mut frame = header(&request_rows(&[(1, id)]));
            frame.extend_from_slice(b"abc");
            assert_eq!(
                parse(&frame),
                Err(ExchangeError::InvalidValue {
                    line: 2,
                    field: "request_id"
                })
            );
        }
        let mut tabbed = header(&request_rows(&[(4, "fixture-echo\tx")]));
        tabbed.extend_from_slice(b"abc");
        assert_eq!(parse(&tabbed), Err(ExchangeError::InvalidRow { line: 5 }));
    }

    #[test]
    fn rejects_responses_that_do_not_match_the_request() {
        let sent = request(b"abc");
        let base = [
            ("contract", "1"),
            ("request_id", "7"),
            ("adapter_id", "fixture-adapter"),
            ("adapter_version", "1.2.3"),
            ("operation", "fixture-echo"),
            ("status", "ok"),
            ("payload_bytes", "3"),
        ];
        let reply = |index: usize, value: &'static str, payload: &[u8]| {
            let mut rows = base;
            rows[index].1 = value;
            let mut frame = header(&rows);
            frame.extend_from_slice(payload);
            parse_response("1", &sent, &frame)
        };
        assert!(reply(1, "7", b"abc").is_ok());
        assert_eq!(
            reply(1, "8", b"abc"),
            Err(ExchangeError::ResponseMismatch {
                field: "request_id"
            })
        );
        assert_eq!(
            reply(2, "other-adapter", b"abc"),
            Err(ExchangeError::ResponseMismatch {
                field: "adapter_id"
            })
        );
        assert_eq!(
            reply(3, "1.2.4", b"abc"),
            Err(ExchangeError::ResponseMismatch {
                field: "adapter_version"
            })
        );
        assert_eq!(
            reply(4, "run", b"abc"),
            Err(ExchangeError::ResponseMismatch { field: "operation" })
        );
        assert!(matches!(
            reply(5, "OK", b"abc"),
            Err(ExchangeError::InvalidValue { line: 6, .. })
        ));
        assert_eq!(
            reply(5, "rejected", b"abc"),
            Err(ExchangeError::RejectedWithPayload)
        );
        assert_eq!(reply(6, "3", b"abd"), Err(ExchangeError::EchoMismatch));
        assert_eq!(reply(6, "2", b"ab"), Err(ExchangeError::EchoMismatch));
        assert_eq!(reply(6, "3", b"ab"), Err(ExchangeError::TruncatedPayload));
        assert_eq!(reply(6, "3", b"abcd"), Err(ExchangeError::TrailingBytes));
    }

    #[test]
    fn diagnostics_never_echo_values_or_payload() {
        let mut frame = header(&request_rows(&[(4, "secret-operation")]));
        frame.extend_from_slice(b"payload-secret");
        let message = parse(&frame).unwrap_err().to_string();
        assert!(!message.contains("secret"), "{message}");
    }
}
