//! Codec limitado de streams já fornecidos pelo chamador, contrato v1.
//!
//! Um frame por stream, aceite só após EOF. Não abre canais, não cria
//! processos, não implementa prazos, cancelamento, isolamento ou autorização.
//! O chamador deve fornecer I/O com prazo e descartar um stream após erro.

use crate::adapter::AdapterDescriptor;
use crate::exchange::{
    encode_request, encode_response, parse_request, parse_request_view, parse_response,
    parse_response_view, ExchangeError, Request, Response, MAX_FRAME_BYTES, MAX_PAYLOAD_BYTES,
    OPERATIONS,
};
use crate::{valid_identifier, SCHEMA_VERSION};
use std::fmt;
use std::io::{self, Read, Write};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TransportError {
    Contract(ExchangeError),
    Read(io::ErrorKind),
    Write(io::ErrorKind),
    Flush(io::ErrorKind),
}

impl From<ExchangeError> for TransportError {
    fn from(error: ExchangeError) -> Self {
        Self::Contract(error)
    }
}

impl fmt::Display for TransportError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Contract(error) => write!(f, "contrato: {error}"),
            Self::Read(kind) => write!(f, "falha de leitura ({kind:?})"),
            Self::Write(kind) => write!(f, "falha de escrita ({kind:?})"),
            Self::Flush(kind) => write!(f, "falha de flush ({kind:?})"),
        }
    }
}

impl std::error::Error for TransportError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Contract(error) => Some(error),
            _ => None,
        }
    }
}

fn check_version(version: &str) -> Result<(), TransportError> {
    if version != SCHEMA_VERSION {
        return Err(ExchangeError::UnsupportedVersion.into());
    }
    Ok(())
}

pub(crate) fn read_frame(reader: &mut impl Read) -> Result<Vec<u8>, TransportError> {
    let mut frame = Vec::new();
    // Um byte de margem distingue o limite atingido de EOF. Uma leitura
    // parcial seguida de erro nunca é interpretada como uma mensagem válida.
    reader
        .take((MAX_FRAME_BYTES + 1) as u64)
        .read_to_end(&mut frame)
        .map_err(|error| TransportError::Read(error.kind()))?;
    if frame.len() > MAX_FRAME_BYTES {
        return Err(ExchangeError::FrameTooLarge.into());
    }
    Ok(frame)
}

// A API pública Request permite construção manual. Verificar os campos
// variáveis antes de serializar, para não alocar um frame sem limite.
fn request_frame(
    version: &str,
    descriptor: &AdapterDescriptor,
    request: &Request,
) -> Result<Vec<u8>, TransportError> {
    check_version(version)?;
    if !valid_identifier(&request.adapter_id) {
        return Err(ExchangeError::InvalidValue {
            line: 3,
            field: "adapter_id",
        }
        .into());
    }
    if !OPERATIONS.contains(&request.operation) {
        return Err(ExchangeError::OutOfScopeOperation.into());
    }
    if request.payload.len() > MAX_PAYLOAD_BYTES {
        return Err(ExchangeError::PayloadTooLarge.into());
    }
    let frame = encode_request(request);
    parse_request_view(version, descriptor, &frame)?;
    Ok(frame)
}

fn send(writer: &mut impl Write, frame: &[u8]) -> Result<(), TransportError> {
    writer
        .write_all(frame)
        .map_err(|error| TransportError::Write(error.kind()))?;
    writer
        .flush()
        .map_err(|error| TransportError::Flush(error.kind()))
}

/// Ler um pedido completo e conferir a identidade e versão do descritor.
pub fn read_request(
    version: &str,
    descriptor: &AdapterDescriptor,
    reader: &mut impl Read,
) -> Result<Request, TransportError> {
    check_version(version)?;
    Ok(parse_request(version, descriptor, &read_frame(reader)?)?)
}

/// Ler uma resposta completa, após validar o pedido que se espera.
pub fn read_response(
    version: &str,
    descriptor: &AdapterDescriptor,
    request: &Request,
    reader: &mut impl Read,
) -> Result<Response, TransportError> {
    request_frame(version, descriptor, request)?;
    Ok(parse_response(version, request, &read_frame(reader)?)?)
}

/// Validar antes de escrever. Falhas de transporte podem deixar um prefixo;
/// não repetir nesse stream nem considerar uma escrita parcial confirmada.
pub fn write_request(
    version: &str,
    descriptor: &AdapterDescriptor,
    request: &Request,
    writer: &mut impl Write,
) -> Result<(), TransportError> {
    send(writer, &request_frame(version, descriptor, request)?)
}

/// A resposta só é escrita após validação integral contra o pedido.
pub fn write_response(
    version: &str,
    descriptor: &AdapterDescriptor,
    request: &Request,
    response: &Response,
    writer: &mut impl Write,
) -> Result<(), TransportError> {
    let sent = request_frame(version, descriptor, request)?;
    let view = parse_request_view(version, descriptor, &sent)?;
    if response.payload.len() > MAX_PAYLOAD_BYTES {
        return Err(ExchangeError::PayloadTooLarge.into());
    }
    let frame = encode_response(request, response);
    parse_response_view(version, &view, &frame)?;
    send(writer, &frame)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adapter::{parse_descriptor, Version};
    use crate::exchange::Status;
    use std::io::Cursor;

    fn descriptor() -> AdapterDescriptor {
        parse_descriptor(
            "1",
            include_bytes!("../tests/fixtures/adapter-descriptor-v1.tsv"),
        )
        .unwrap()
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

    struct Fragmented {
        bytes: Cursor<Vec<u8>>,
        chunk: usize,
        interrupt: bool,
        end_error: Option<io::ErrorKind>,
        calls: usize,
    }

    impl Read for Fragmented {
        fn read(&mut self, output: &mut [u8]) -> io::Result<usize> {
            self.calls += 1;
            if self.interrupt {
                self.interrupt = false;
                return Err(io::ErrorKind::Interrupted.into());
            }
            if self.bytes.position() == self.bytes.get_ref().len() as u64 {
                if let Some(kind) = self.end_error {
                    return Err(kind.into());
                }
            }
            let limit = output.len().min(self.chunk);
            self.bytes.read(&mut output[..limit])
        }
    }

    fn reader(bytes: Vec<u8>, chunk: usize) -> Fragmented {
        Fragmented {
            bytes: Cursor::new(bytes),
            chunk,
            interrupt: true,
            end_error: None,
            calls: 0,
        }
    }

    #[derive(Default)]
    struct Sink {
        data: Vec<u8>,
        calls: usize,
        flushes: usize,
        interrupt: bool,
        stop: Option<usize>,
        zero: bool,
        flush_error: bool,
    }

    impl Write for Sink {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.calls += 1;
            if self.interrupt {
                self.interrupt = false;
                return Err(io::ErrorKind::Interrupted.into());
            }
            if self.stop.is_some_and(|limit| self.data.len() >= limit) {
                if self.zero {
                    return Ok(0);
                }
                return Err(io::ErrorKind::BrokenPipe.into());
            }
            let count = bytes.len().min(7);
            self.data.extend_from_slice(&bytes[..count]);
            Ok(count)
        }

        fn flush(&mut self) -> io::Result<()> {
            self.flushes += 1;
            if self.flush_error {
                return Err(io::ErrorKind::BrokenPipe.into());
            }
            Ok(())
        }
    }

    #[test]
    fn fragmented_binary_roundtrip_and_interrupted_io() {
        let descriptor = descriptor();
        let large = vec![b'x'; MAX_PAYLOAD_BYTES];
        for payload in [&b""[..], b"\0\xff\n---\n", &large] {
            let sent = request(payload);
            let mut out = Sink {
                interrupt: true,
                ..Sink::default()
            };
            write_request("1", &descriptor, &sent, &mut out).unwrap();
            assert_eq!(out.data, encode_request(&sent));
            assert_eq!(out.flushes, 1);
            let mut source = reader(out.data, 37);
            assert_eq!(
                read_request("1", &descriptor, &mut source),
                Ok(sent.clone())
            );
            for status in [Status::Ok, Status::Rejected] {
                let response = Response {
                    request_id: sent.request_id,
                    status,
                    payload: if status == Status::Ok {
                        payload.to_vec()
                    } else {
                        Vec::new()
                    },
                };
                let mut out = Sink::default();
                write_response("1", &descriptor, &sent, &response, &mut out).unwrap();
                assert_eq!(out.data, encode_response(&sent, &response));
                assert_eq!(out.flushes, 1);
                assert_eq!(
                    read_response("1", &descriptor, &sent, &mut reader(out.data, 19)),
                    Ok(response)
                );
            }
        }
    }

    #[test]
    fn complete_prefix_is_not_eof_and_trailing_or_truncated_frames_fail() {
        let descriptor = descriptor();
        let sent = request(b"fixture");
        let frame = encode_request(&sent);
        for kind in [io::ErrorKind::WouldBlock, io::ErrorKind::BrokenPipe] {
            let mut source = reader(frame.clone(), 13);
            source.end_error = Some(kind);
            assert_eq!(
                read_request("1", &descriptor, &mut source),
                Err(TransportError::Read(kind))
            );
        }
        assert_eq!(
            read_request(
                "1",
                &descriptor,
                &mut reader(frame[..frame.len() - 1].to_vec(), 11)
            ),
            Err(ExchangeError::TruncatedPayload.into())
        );
        let mut extra = frame;
        extra.push(0);
        assert_eq!(
            read_request("1", &descriptor, &mut reader(extra, 7)),
            Err(ExchangeError::TrailingBytes.into())
        );
    }

    #[test]
    fn oversized_stream_stops_at_exact_bound_plus_one() {
        let mut source = Cursor::new(vec![b'x'; MAX_FRAME_BYTES + 500]);
        assert_eq!(
            read_request("1", &descriptor(), &mut source),
            Err(ExchangeError::FrameTooLarge.into())
        );
        assert_eq!(source.position(), (MAX_FRAME_BYTES + 1) as u64);
    }

    #[test]
    fn invalid_version_and_request_are_rejected_before_io() {
        let descriptor = descriptor();
        let sent = request(b"fixture");
        let mut source = reader(encode_request(&sent), 1);
        assert_eq!(
            read_request("2", &descriptor, &mut source),
            Err(ExchangeError::UnsupportedVersion.into())
        );
        assert_eq!(source.calls, 0);
        let mut wrong = sent.clone();
        wrong.request_id = 0;
        assert!(read_response("1", &descriptor, &wrong, &mut source).is_err());
        assert_eq!(source.calls, 0);
        let mut sink = Sink::default();
        for bad in [
            wrong,
            Request {
                adapter_id: "x".repeat(10_000),
                ..sent.clone()
            },
            Request {
                payload: vec![0; MAX_PAYLOAD_BYTES + 1],
                ..sent.clone()
            },
            Request {
                operation: "not-authorized",
                ..sent.clone()
            },
        ] {
            assert!(write_request("1", &descriptor, &bad, &mut sink).is_err());
        }
        assert_eq!((sink.calls, sink.flushes), (0, 0));
    }

    #[test]
    fn response_mismatch_and_oversize_never_write() {
        let descriptor = descriptor();
        let sent = request(b"fixture");
        let mut sink = Sink::default();
        for response in [
            Response {
                request_id: 8,
                status: Status::Ok,
                payload: sent.payload.clone(),
            },
            Response {
                request_id: 7,
                status: Status::Ok,
                payload: b"wrong".to_vec(),
            },
            Response {
                request_id: 7,
                status: Status::Rejected,
                payload: b"wrong".to_vec(),
            },
            Response {
                request_id: 7,
                status: Status::Ok,
                payload: vec![0; MAX_PAYLOAD_BYTES + 1],
            },
        ] {
            assert!(write_response("1", &descriptor, &sent, &response, &mut sink).is_err());
        }
        assert_eq!((sink.calls, sink.flushes), (0, 0));
    }

    #[test]
    fn partial_writes_zero_progress_and_flush_failures_are_distinct() {
        let descriptor = descriptor();
        let sent = request(b"fixture");
        for (zero, kind) in [
            (false, io::ErrorKind::BrokenPipe),
            (true, io::ErrorKind::WriteZero),
        ] {
            let mut sink = Sink {
                stop: Some(7),
                zero,
                ..Sink::default()
            };
            assert_eq!(
                write_request("1", &descriptor, &sent, &mut sink),
                Err(TransportError::Write(kind))
            );
            assert_eq!(sink.data, encode_request(&sent)[..7]);
            assert_eq!(sink.flushes, 0);
        }
        let mut sink = Sink {
            flush_error: true,
            ..Sink::default()
        };
        assert_eq!(
            write_request("1", &descriptor, &sent, &mut sink),
            Err(TransportError::Flush(io::ErrorKind::BrokenPipe))
        );
        assert_eq!(sink.data, encode_request(&sent));
        assert_eq!(sink.flushes, 1);
    }
}
