use biolab_core::adapter::Version;
use biolab_core::exchange::{
    encode_request, encode_response, ExchangeError, Request, Response, Status,
};
use biolab_core::exchange_log::{
    check_log, check_log_reader, describe_log_reader, LogError, LogReadError, MAX_LOG_BYTES,
    MAX_PAIRS,
};
use std::io::{self, Read, Write};
use std::process::{Command, Output, Stdio};

const DESCRIPTOR: &[u8] = include_bytes!("fixtures/adapter-descriptor-v1.tsv");

fn pair(id: u64, payload: &[u8], status: Status) -> (Vec<u8>, Vec<u8>) {
    let request = Request {
        request_id: id,
        adapter_id: "fixture-adapter".to_owned(),
        adapter_version: Version {
            major: 1,
            minor: 2,
            patch: 3,
        },
        operation: "fixture-echo",
        payload: payload.to_vec(),
    };
    let response = Response {
        request_id: id,
        status,
        payload: if status == Status::Ok {
            payload.to_vec()
        } else {
            Vec::new()
        },
    };
    (
        encode_request(&request),
        encode_response(&request, &response),
    )
}

fn log(descriptor: &[u8], pairs: &[(Vec<u8>, Vec<u8>)]) -> Vec<u8> {
    let mut output = format!(
        "biolab-exchange-log\t1\ndescriptor_bytes\t{}\npair_count\t{}\n",
        descriptor.len(),
        pairs.len()
    )
    .into_bytes();
    output.extend_from_slice(descriptor);
    for (request, response) in pairs {
        write!(
            output,
            "request_bytes\t{}\nresponse_bytes\t{}\n",
            request.len(),
            response.len()
        )
        .unwrap();
        output.extend_from_slice(request);
        output.extend_from_slice(response);
    }
    output
}

fn cli(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn description_keeps_the_embedded_descriptor_and_redacts_payloads() {
    let pairs = [
        pair(9, b"private-echo\x00\xff", Status::Ok),
        pair(1, b"", Status::Ok),
        pair(7, b"private-rejected", Status::Rejected),
    ];
    let input = log(DESCRIPTOR, &pairs);
    let detail = describe_log_reader("1", &mut Fragmented::new(&input, 1)).unwrap();
    assert_eq!(
        detail.descriptor,
        biolab_core::adapter::parse_descriptor("1", DESCRIPTOR).unwrap()
    );
    assert_eq!(detail.summary, check_log("1", &input).unwrap());
    assert_eq!(detail.pairs.len(), 3);
    assert_eq!(detail.pairs[0].request_id, 9);
    assert_eq!(detail.pairs[1].response_payload_bytes, 0);
    assert_eq!(detail.pairs[2].status, Status::Rejected);
    assert_eq!(detail.pairs[2].request_payload_bytes, 16);
    assert_eq!(detail.pairs[2].response_payload_bytes, 0);
    assert!(!format!("{detail:?}").contains("private"));
    let result = cli(&["describe-exchange-log", "1"], &input);
    assert!(result.status.success());
    assert!(result.stderr.is_empty());
    let json = String::from_utf8(result.stdout).unwrap();
    assert!(!json.contains("private"));
    let adapter = cli(&["describe-adapter", "1"], DESCRIPTOR);
    let summary = cli(&["check-exchange-log", "1"], &input);
    for (name, output) in [("descriptor", adapter), ("summary", summary)] {
        assert!(output.status.success());
        let value = String::from_utf8(output.stdout).unwrap();
        assert!(json.contains(&format!("\"{name}\":{},", value.trim_end())));
    }
}

#[test]
fn description_never_publishes_a_valid_prefix_or_masks_io_failure() {
    let pairs = [
        pair(1, b"private", Status::Ok),
        pair(2, b"private", Status::Ok),
    ];
    let input = log(DESCRIPTOR, &pairs);
    let mut broken = Fragmented::new(&input, 7);
    broken.end_error = Some(io::ErrorKind::BrokenPipe);
    assert_eq!(
        describe_log_reader("1", &mut broken),
        Err(LogReadError::Read(io::ErrorKind::BrokenPipe))
    );
    let mut invalid = input.clone();
    *invalid.last_mut().unwrap() ^= 1;
    let mut trailing = input.clone();
    trailing.push(0);
    let duplicate = log(DESCRIPTOR, &[pairs[0].clone(), pairs[0].clone()]);
    for bytes in [&input[..input.len() - 1], &invalid, &trailing, &duplicate] {
        let result = cli(&["describe-exchange-log", "1"], bytes);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(!String::from_utf8(result.stderr)
            .unwrap()
            .contains("private"));
    }
    let mut unread = Fragmented::new(&input, 1);
    assert_eq!(
        describe_log_reader("2", &mut unread),
        Err(LogError::UnsupportedVersion.into())
    );
    assert_eq!(unread.calls, 0);
}

#[test]
fn description_is_bounded_even_at_maximum_pair_and_frame_sizes() {
    let payload = vec![0xff; biolab_core::exchange::MAX_PAYLOAD_BYTES];
    let pairs: Vec<_> = (0..MAX_PAIRS)
        .map(|index| {
            pair(
                biolab_core::exchange::MAX_REQUEST_ID - index as u64,
                &payload,
                Status::Ok,
            )
        })
        .collect();
    let input = log(DESCRIPTOR, &pairs);
    let description = describe_log_reader("1", &mut input.as_slice()).unwrap();
    assert_eq!(description.pairs.len(), MAX_PAIRS);
    assert_eq!(description.summary, check_log("1", &input).unwrap());
    let output = cli(&["describe-exchange-log", "1"], &input);
    assert!(output.status.success());
    assert!(output.stdout.len() <= 16 * 1024);
    let excessive = vec![0; MAX_LOG_BYTES + 1];
    assert_eq!(
        describe_log_reader("1", &mut excessive.as_slice()),
        Err(LogError::TooLarge.into())
    );
}

#[test]
fn accepts_mixed_binary_pairs_and_empty_payload_without_disclosure() {
    // IDs fora de ordem: a validação não estabelece uma cronologia.
    let payload = b"private-fixture\x00\xff\n---\nrequest_bytes\t7\n";
    let pairs = [
        pair(9, payload, Status::Ok),
        pair(1, b"", Status::Ok),
        pair(7, b"private-rejected", Status::Rejected),
    ];
    let input = log(DESCRIPTOR, &pairs);
    let summary = check_log("1", &input).unwrap();
    assert_eq!(summary.pairs, 3);
    assert_eq!(summary.ok, 2);
    assert_eq!(summary.rejected, 1);
    assert_eq!(summary.request_payload_bytes, payload.len() + 16);
    assert_eq!(summary.response_payload_bytes, payload.len());
    let result = cli(&["check-exchange-log", "1"], &input);
    assert!(result.status.success());
    assert!(result.stderr.is_empty());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        format!(
            r#"{{"schema_version":1,"format_valid":true,"pair_count":3,"ok":2,"rejected":1,"request_payload_bytes":{},"response_payload_bytes":{},"transport_verified":false,"artifact_verified":false,"execution_authorized":false,"review_verified":false}}"#,
            payload.len() + 16,
            payload.len()
        )
    );
}

#[test]
fn rejects_every_truncated_prefix_and_trailing_bytes() {
    let input = log(
        DESCRIPTOR,
        &[
            pair(1, b"binary\x00\xff", Status::Ok),
            pair(2, b"last", Status::Rejected),
        ],
    );
    for end in 0..input.len() {
        assert!(check_log("1", &input[..end]).is_err(), "prefixo {end}");
    }
    let mut extra = input.clone();
    extra.push(0);
    assert_eq!(check_log("1", &extra), Err(LogError::TrailingBytes));
    for malformed in [&input[..input.len() - 1], extra.as_slice()] {
        let result = cli(&["check-exchange-log", "1"], malformed);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(!result.stderr.is_empty());
    }
}

#[test]
fn rejects_duplicate_ids_swapped_responses_and_wrong_echo() {
    let first = pair(7, b"private-first", Status::Ok);
    let second = pair(8, b"private-second", Status::Ok);
    let duplicate = log(DESCRIPTOR, &[first.clone(), first.clone()]);
    assert_eq!(
        check_log("1", &duplicate),
        Err(LogError::DuplicateRequest { pair: 2 })
    );
    let swapped = log(DESCRIPTOR, &[(first.0.clone(), second.1)]);
    assert_eq!(
        check_log("1", &swapped),
        Err(LogError::Response {
            pair: 1,
            error: ExchangeError::ResponseMismatch {
                field: "request_id"
            }
        })
    );
    let mut reply = first.1.clone();
    *reply.last_mut().unwrap() = b'X';
    let wrong = log(DESCRIPTOR, &[(first.0, reply)]);
    assert_eq!(
        check_log("1", &wrong),
        Err(LogError::Response {
            pair: 1,
            error: ExchangeError::EchoMismatch
        })
    );
    for input in [duplicate, swapped, wrong] {
        let result = cli(&["check-exchange-log", "1"], &input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(!String::from_utf8_lossy(&result.stderr).contains("private-"));
    }
}

#[test]
fn rejects_bad_header_lengths_and_descriptor() {
    let input = log(DESCRIPTOR, &[pair(1, b"", Status::Ok)]);
    assert_eq!(check_log("2", &input), Err(LogError::UnsupportedVersion));
    for malformed in [
        b"biolab-exchange-log\t2\n".as_slice(),
        b"biolab-exchange-log\t1\r\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t0\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t01\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t4097\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t1\npair_count\t0\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t1\npair_count\t33\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t1\npair_count\t-1\n".as_slice(),
        b"biolab-exchange-log\t1\ndescriptor_bytes\t\xff\n".as_slice(),
    ] {
        assert!(check_log("1", malformed).is_err());
    }
    let invalid_descriptor = log(b"private-invalid", &[pair(1, b"", Status::Ok)]);
    assert!(matches!(
        check_log("1", &invalid_descriptor),
        Err(LogError::Descriptor(_))
    ));
    for args in [
        vec!["check-exchange-log"],
        vec!["check-exchange-log", "2"],
        vec!["check-exchange-log", "1", "--approve"],
    ] {
        // Os argumentos inválidos são rejeitados antes da leitura.
        let result = cli(&args, b"");
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn validates_full_batch_at_payload_and_pair_limits() {
    let payload = vec![b'x'; biolab_core::exchange::MAX_PAYLOAD_BYTES];
    let pairs: Vec<_> = (1..=MAX_PAIRS)
        .map(|id| pair(id as u64, &payload, Status::Ok))
        .collect();
    let input = log(DESCRIPTOR, &pairs);
    assert!(input.len() <= MAX_LOG_BYTES);
    let summary = check_log("1", &input).unwrap();
    assert_eq!(summary.pairs, MAX_PAIRS);
    assert_eq!(summary.ok, MAX_PAIRS);
    assert_eq!(summary.request_payload_bytes, MAX_PAIRS * payload.len());
    assert_eq!(summary.response_payload_bytes, MAX_PAIRS * payload.len());
    assert!(cli(&["check-exchange-log", "1"], &input).status.success());
    assert_eq!(
        check_log("1", &vec![0; MAX_LOG_BYTES + 1]),
        Err(LogError::TooLarge)
    );
    let too_many = log(DESCRIPTOR, &vec![pair(1, b"", Status::Ok); MAX_PAIRS + 1]);
    assert!(matches!(
        check_log("1", &too_many),
        Err(LogError::InvalidLength {
            field: "pair_count"
        })
    ));
}

struct Fragmented<'a> {
    remaining: &'a [u8],
    chunk: usize,
    interrupted: bool,
    end_error: Option<io::ErrorKind>,
    calls: usize,
    eof_calls: usize,
}

impl<'a> Fragmented<'a> {
    fn new(remaining: &'a [u8], chunk: usize) -> Self {
        Self {
            remaining,
            chunk,
            interrupted: true,
            end_error: None,
            calls: 0,
            eof_calls: 0,
        }
    }
}

impl Read for Fragmented<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        self.calls += 1;
        if self.interrupted {
            self.interrupted = false;
            return Err(io::ErrorKind::Interrupted.into());
        }
        if self.remaining.is_empty() {
            self.eof_calls += 1;
            return match self.end_error {
                Some(kind) => Err(kind.into()),
                None => Ok(0),
            };
        }
        let count = out.len().min(self.chunk).min(self.remaining.len());
        out[..count].copy_from_slice(&self.remaining[..count]);
        self.remaining = &self.remaining[count..];
        Ok(count)
    }
}

#[test]
fn streaming_matches_slice_for_every_prefix_and_single_byte_mutation() {
    let input = log(
        DESCRIPTOR,
        &[
            pair(1, b"binary\x00\xff", Status::Ok),
            pair(2, b"last", Status::Rejected),
        ],
    );
    for end in 0..=input.len() {
        let data = &input[..end];
        let mut reader = Fragmented::new(data, 7);
        assert_eq!(
            check_log_reader("1", &mut reader),
            check_log("1", data).map_err(LogReadError::Contract),
            "prefixo {end}"
        );
        assert_eq!(reader.eof_calls, 1);
    }
    for index in 0..input.len() {
        let mut modified = input.clone();
        modified[index] ^= 0x80;
        assert_eq!(
            check_log_reader("1", &mut modified.as_slice()),
            check_log("1", &modified).map_err(LogReadError::Contract),
            "mutação {index}"
        );
    }
    let mut extra = input;
    extra.push(0);
    assert_eq!(
        check_log_reader("1", &mut extra.as_slice()),
        Err(LogError::TrailingBytes.into())
    );
}

#[test]
fn streaming_maximum_batch_and_global_limit() {
    let payload = vec![0xA5; 65_536];
    let pairs: Vec<_> = (1..=MAX_PAIRS)
        .map(|id| pair(id as u64, &payload, Status::Ok))
        .collect();
    let input = log(DESCRIPTOR, &pairs);
    for chunk in [37, 8192, 65_536] {
        let mut reader = Fragmented::new(&input, chunk);
        assert_eq!(
            check_log_reader("1", &mut reader),
            check_log("1", &input).map_err(LogReadError::Contract)
        );
        assert!(reader.remaining.is_empty());
        assert_eq!(reader.eof_calls, 1);
    }
    // Mesmo um cabeçalho inválido não esconde o excesso global.
    let extra = vec![0; MAX_LOG_BYTES + 128];
    let mut reader = Fragmented::new(&extra, 8192);
    assert_eq!(
        check_log_reader("1", &mut reader),
        Err(LogError::TooLarge.into())
    );
    assert_eq!(reader.remaining.len(), 127);
    assert_eq!(reader.eof_calls, 0);
}

#[test]
fn streaming_preserves_transport_precedence_and_first_eof() {
    let input = log(DESCRIPTOR, &[pair(1, b"fixture", Status::Ok)]);
    for prefix in [input.as_slice(), &input[..input.len() - 1], b"invalid"] {
        for kind in [io::ErrorKind::BrokenPipe, io::ErrorKind::UnexpectedEof] {
            let mut reader = Fragmented::new(prefix, 3);
            reader.end_error = Some(kind);
            assert_eq!(
                check_log_reader("1", &mut reader),
                Err(LogReadError::Read(kind))
            );
            assert_eq!(reader.eof_calls, 1);
        }
    }
    let mut reader = Fragmented::new(&input, 1);
    assert_eq!(
        check_log_reader("2", &mut reader),
        Err(LogError::UnsupportedVersion.into())
    );
    assert_eq!(reader.calls, 0);
    assert!(check_log_reader("1", &mut reader).is_ok());
    assert_eq!(reader.eof_calls, 1);
}

fn benchmark_fixture(count: usize, payload_bytes: usize) -> Vec<u8> {
    let payload = vec![0xA5; payload_bytes];
    let pairs: Vec<_> = (0..count)
        .map(|index| {
            let status = if index % 3 == 2 {
                Status::Rejected
            } else {
                Status::Ok
            };
            pair(index as u64 + 1, &payload, status)
        })
        .collect();
    log(DESCRIPTOR, &pairs)
}

fn assert_benchmark_summary(input: &[u8], count: usize, payload_bytes: usize) {
    let summary = check_log("1", input).unwrap();
    let rejected = count / 3;
    assert_eq!(summary.pairs, count);
    assert_eq!(summary.ok, count - rejected);
    assert_eq!(summary.rejected, rejected);
    assert_eq!(summary.request_payload_bytes, count * payload_bytes);
    assert_eq!(
        summary.response_payload_bytes,
        (count - rejected) * payload_bytes
    );
}

#[test]
fn benchmark_fixtures_match_expected_summary() {
    for count in [1, 8, MAX_PAIRS] {
        for size in [0, 4096, 65536] {
            let input = benchmark_fixture(count, size);
            assert_benchmark_summary(&input, count, size);
        }
    }
}

#[test]
#[ignore = "medição manual opt-in, sem limite temporal em CI partilhado"]
fn exchange_log_baseline_manual() {
    use std::hint::black_box;
    use std::time::Instant;

    const WARMUP: usize = 8;
    const SAMPLES: usize = 31;
    const BATCH: usize = 8;
    println!(
        "EXCHANGE_LOG_BASELINE os={} arch={} debug_assertions={} warmup={WARMUP}",
        std::env::consts::OS,
        std::env::consts::ARCH,
        cfg!(debug_assertions)
    );
    for count in [1, 8, MAX_PAIRS] {
        for size in [0, 4096, 65536] {
            let input = benchmark_fixture(count, size);
            assert_benchmark_summary(&input, count, size);
            for _ in 0..WARMUP {
                black_box(check_log("1", black_box(&input)).unwrap());
            }
            let mut times = Vec::with_capacity(SAMPLES);
            for _ in 0..SAMPLES {
                let start = Instant::now();
                for _ in 0..BATCH {
                    black_box(check_log("1", black_box(&input)).unwrap());
                }
                times.push(start.elapsed().as_nanos());
            }
            times.sort_unstable();
            let p95 = (SAMPLES * 95).div_ceil(100) - 1;
            println!(
                "EXCHANGE_LOG_BASELINE pairs={count} payload_bytes={size} samples={SAMPLES} batch={BATCH} median_batch_ns={} p95_batch_ns={}",
                times[SAMPLES / 2], times[p95]
            );
        }
    }
}
