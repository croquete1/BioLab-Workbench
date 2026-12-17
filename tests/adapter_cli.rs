//! Processo real do descritor declarativo de adaptador v1 (fixture sem valor biológico).

use std::io::Write;
use std::process::{Command, Output, Stdio};

const FIXTURE: &str = include_str!("fixtures/adapter-descriptor-v1.tsv");
const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

fn run(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("executável de teste disponível");
    // Uma escrita interrompida é aceitável quando o processo rejeita antes de ler.
    let _ = child.stdin.take().unwrap().write_all(input);
    child.wait_with_output().unwrap()
}

/// Normaliza a fixture para LF, independentemente da conversão do checkout.
fn fixture_lf() -> String {
    FIXTURE.replace("\r\n", "\n")
}

#[test]
fn describes_fixture_with_explicit_negative_flags() {
    for newline in ["\n", "\r\n"] {
        let input = fixture_lf().replace('\n', newline);
        let result = run(&["describe-adapter", "1"], input.as_bytes());
        assert!(result.status.success(), "{:?}", result);
        assert!(result.stderr.is_empty());
        let expected = format!(
            r#"{{"schema_version":1,"format_valid":true,"adapter_id":"fixture-adapter","adapter_version":"1.2.3","backend":"cuda","requirements":{{"cpu_threads":4,"memory_mib":2048,"vram_mib":1024,"disk_mib":512,"timeout_s":600}},"network":"none","artifact_sha256":"{DIGEST}","artifact_verified":false,"resources_reserved":false,"execution_authorized":false,"review_verified":false}}"#
        );
        assert_eq!(
            String::from_utf8(result.stdout).unwrap().trim_end(),
            expected
        );
    }
}

#[test]
fn shared_fixture_matches_real_output() {
    // A mesma fixture JSON é consumida pelas provas Python do relatório A2.
    let expected = include_str!("fixtures/adapter-describe-v1.json").replace("\r\n", "\n");
    let result = run(&["describe-adapter", "1"], fixture_lf().as_bytes());
    assert!(result.status.success());
    assert_eq!(String::from_utf8(result.stdout).unwrap(), expected);
}

#[test]
fn check_reports_validity_without_details() {
    let result = run(&["check-adapter", "1"], fixture_lf().as_bytes());
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim_end(),
        r#"{"schema_version":1,"format_valid":true,"artifact_verified":false,"resources_reserved":false,"execution_authorized":false,"review_verified":false}"#
    );
}

#[test]
fn rejects_invalid_descriptors_with_empty_stdout() {
    let base = fixture_lf();
    let cases = [
        // Rede diferente de none é rejeitada em v1 (fail-closed).
        (base.replace("network\tnone", "network\thost"), "network"),
        (base.replace("backend\tcuda", "backend\tmetal"), "backend"),
        (base.replace("vram_mib\t1024", "vram_mib\t0"), "vram_mib"),
        (
            base.replace("cpu_threads\t4", "cpu_threads\t0"),
            "cpu_threads",
        ),
        (base.replace("backend\tcuda\n", ""), "backend"),
        (format!("{base}extra\tvalue\n"), "linha 11"),
        (base.replace("fixture-adapter", "../fixture"), "adapter_id"),
    ];
    for (input, needle) in cases {
        for command in ["check-adapter", "describe-adapter"] {
            let result = run(&[command, "1"], input.as_bytes());
            assert_eq!(result.status.code(), Some(2), "{command} {needle}");
            assert!(result.stdout.is_empty());
            let stderr = String::from_utf8(result.stderr).unwrap();
            assert!(stderr.contains(needle), "{stderr}");
            assert!(!stderr.contains("metal") && !stderr.contains("../"));
        }
    }
}

#[test]
fn rejects_versions_arguments_size_and_encoding() {
    for args in [
        vec!["describe-adapter"],
        vec!["describe-adapter", "2"],
        vec!["describe-adapter", "1", "--authorize"],
        vec!["check-adapter", "0"],
    ] {
        let result = run(&args, fixture_lf().as_bytes());
        assert_eq!(result.status.code(), Some(2), "{args:?}");
        assert!(result.stdout.is_empty());
    }
    for input in [
        vec![b'x'; biolab_core::adapter::MAX_DESCRIPTOR_BYTES + 1],
        b"\xff".to_vec(),
        Vec::new(),
    ] {
        let result = run(&["describe-adapter", "1"], &input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}


#[test]
fn catalog_shared_fixture_and_canonical_order() {
    let input = include_str!("fixtures/adapter-catalog-v1.tsv").replace("\r\n", "\n");
    let expected = include_str!("fixtures/adapter-catalog-v1.json").replace("\r\n", "\n");
    for newline in ["\n", "\r\n"] {
        let payload = input.replace('\n', newline);
        let result = run(&["describe-adapter-catalog", "1"], payload.as_bytes());
        assert!(result.status.success(), "{result:?}");
        assert!(result.stderr.is_empty());
        assert_eq!(String::from_utf8(result.stdout).unwrap(), expected);
    }
}

#[test]
fn catalog_invalid_late_block_and_duplicate_never_publish() {
    let base = fixture_lf();
    let wrong = base.replace("network\tnone", "network\tprivate-host");
    for input in [
        format!("{base}---\n{wrong}"),
        format!("{base}---\n{base}"),
        format!("{base}---\n"),
    ] {
        let result = run(&["describe-adapter-catalog", "1"], input.as_bytes());
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(!String::from_utf8(result.stderr)
            .unwrap()
            .contains("private-host"));
    }
    for args in [
        &["describe-adapter-catalog"][..],
        &["describe-adapter-catalog", "2"][..],
        &["describe-adapter-catalog", "1", "--authorize"][..],
    ] {
        let result = run(args, base.as_bytes());
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}
