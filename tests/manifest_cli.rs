use std::io::Write;
use std::process::{Command, Output, Stdio};

const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

fn manifest(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("executável de teste disponível");
    // O fecho da pipe sinaliza EOF e permite validar o comportamento do processo real.
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn accepts_manifest_without_claiming_verification() {
    let input = format!("fixture-1\t{DIGEST}\r\nfixture-2\t{DIGEST}\r\n");
    let result = manifest(&["check-manifest", "1"], input.as_bytes());
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        r#"{"schema_version":1,"format_valid":true,"reference_count":2,"content_verified":false,"review_verified":false}"#
    );
    assert!(result.stderr.is_empty());
}

#[test]
fn duplicate_identifier_returns_no_partial_success() {
    let input = format!("fixture\t{DIGEST}\nfixture\t{DIGEST}");
    let result = manifest(&["check-manifest", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(String::from_utf8(result.stderr)
        .unwrap()
        .contains("linha 2"));
}

#[test]
fn rejects_empty_and_invalid_encoding() {
    for input in [b"".as_slice(), b"\xff".as_slice()] {
        let result = manifest(&["check-manifest", "1"], input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn rejects_excess_input() {
    let input = vec![b'x'; biolab_core::manifest::MAX_MANIFEST_BYTES + 1];
    let result = manifest(&["check-manifest", "1"], &input);
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
}

#[test]
fn rejects_extra_arguments_and_versions() {
    for args in [
        vec!["check-manifest"],
        vec!["check-manifest", "1", "--approve"],
        vec!["check-manifest", "2"],
    ] {
        let result = manifest(&args, b"");
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}
