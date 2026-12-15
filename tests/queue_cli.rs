//! `describe-queue 1`: descrição só de leitura de um ficheiro de fila recebido por stdin.

use std::io::Write;
use std::process::{Command, Output, Stdio};

fn run(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    // Uma escrita pode falhar se o processo rejeitar os argumentos sem ler; não importa aqui.
    let _ = child.stdin.take().unwrap().write_all(input);
    child.wait_with_output().unwrap()
}

#[test]
fn describes_jobs_and_counts_exactly() {
    let input = "biolab-queue\t1\n1\tjob-a\tfixture-adapter\tsucceeded\t1\n2\tjob-b\tfixture-adapter\tinterrupted\t1\n4\tjob-c\tother-adapter\tqueued\t0\n";
    let result = run(&["describe-queue", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(0));
    assert_eq!(
        String::from_utf8(result.stdout).unwrap(),
        concat!(
            r#"{"schema_version":1,"format_valid":true,"jobs":["#,
            r#"{"id":1,"key":"job-a","adapter_id":"fixture-adapter","state":"succeeded","attempts":1},"#,
            r#"{"id":2,"key":"job-b","adapter_id":"fixture-adapter","state":"interrupted","attempts":1},"#,
            r#"{"id":4,"key":"job-c","adapter_id":"other-adapter","state":"queued","attempts":0}],"#,
            r#""counts":{"queued":1,"running":0,"succeeded":1,"failed":0,"cancelled":0,"interrupted":1},"#,
            r#""execution_authorized":false,"review_verified":false}"#,
            "\n"
        )
    );
}

#[test]
fn describes_empty_queue() {
    let result = run(&["describe-queue", "1"], b"biolab-queue\t1\n");
    assert_eq!(result.status.code(), Some(0));
    assert!(String::from_utf8(result.stdout)
        .unwrap()
        .starts_with(r#"{"schema_version":1,"format_valid":true,"jobs":[],"counts":{"queued":0,"#));
}

#[test]
fn describes_maximum_queue_with_all_states_and_sparse_ids() {
    use biolab_core::queue::MAX_JOBS;
    use std::fmt::Write as _;

    let states = [
        "queued",
        "running",
        "succeeded",
        "failed",
        "cancelled",
        "interrupted",
    ];
    let mut input = String::from("biolab-queue\t1\n");
    let mut expected = String::from(r#"{"schema_version":1,"format_valid":true,"jobs":["#);
    for index in 0..MAX_JOBS {
        let id = 2 * index + 1;
        let state = states[index % states.len()];
        let attempts = usize::from(state != "queued");
        writeln!(input, "{id}\tjob-{id}\tx\t{state}\t{attempts}").unwrap();
        if index != 0 {
            expected.push(',');
        }
        write!(
            expected,
            r#"{{"id":{id},"key":"job-{id}","adapter_id":"x","state":"{state}","attempts":{attempts}}}"#
        )
        .unwrap();
    }
    expected.push_str(r#"],"counts":{"#);
    for (index, state) in states.iter().enumerate() {
        if index != 0 {
            expected.push(',');
        }
        let count = MAX_JOBS / states.len() + usize::from(index < MAX_JOBS % states.len());
        write!(expected, r#""{state}":{count}"#).unwrap();
    }
    expected.push_str(r#"},"execution_authorized":false,"review_verified":false}"#);
    expected.push('\n');
    let result = run(&["describe-queue", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(0));
    assert!(result.stderr.is_empty());
    assert_eq!(result.stdout, expected.as_bytes());
}

#[test]
fn rejects_invalid_input_versions_and_arguments_without_output() {
    for (args, input) in [
        (vec!["describe-queue", "2"], &b"biolab-queue\t1\n"[..]),
        (vec!["describe-queue"], b"biolab-queue\t1\n"),
        (vec!["describe-queue", "1", "extra"], b"biolab-queue\t1\n"),
        (vec!["describe-queue", "1"], b"biolab-queue\t2\n"),
        (
            vec!["describe-queue", "1"],
            b"biolab-queue\t1\n1\tA\tx\tqueued\t0\n",
        ),
        (vec!["describe-queue", "1"], b""),
        (vec!["describe-queue", "1"], b"biolab-queue\t1"),
        (
            vec!["describe-queue", "1"],
            b"biolab-queue\t1\n1\ta\tx\tqueued\t0",
        ),
    ] {
        let result = run(&args, input);
        assert_eq!(result.status.code(), Some(2), "{args:?}");
        assert!(result.stdout.is_empty());
    }
    let oversized = vec![b'x'; 2 * 1024 * 1024 + 1];
    let result = run(&["describe-queue", "1"], &oversized);
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
}
