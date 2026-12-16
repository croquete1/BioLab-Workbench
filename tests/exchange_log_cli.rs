use biolab_core::adapter::Version;
use biolab_core::exchange::{
    encode_request, encode_response, ExchangeError, Request, Response, Status,
};
use biolab_core::exchange_log::{check_log, LogError, MAX_LOG_BYTES, MAX_PAIRS};
use std::io::Write;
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
