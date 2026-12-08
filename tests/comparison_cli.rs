use std::io::Write;
use std::process::{Command, Output, Stdio};

const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

fn compare(args: &[&str], input: &[u8]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("executável de teste disponível");
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn compares_metadata_without_claiming_verification() {
    let input = format!("a\t{A}\nb\t{A}\nc\t{B}\r\n---\r\nb\t{B}\nc\t{B}\nd\t{A}");
    let result = compare(&["compare-manifests", "1"], input.as_bytes());
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        r#"{"schema_version":1,"format_valid":true,"added":1,"removed":1,"changed":1,"unchanged":1,"content_verified":false,"review_verified":false}"#
    );
    assert!(result.stderr.is_empty());
}

#[test]
fn invalid_current_manifest_has_no_partial_success() {
    let input = format!("a\t{A}\n---\na\t{A}\na\t{B}");
    let result = compare(&["compare-manifests", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(String::from_utf8(result.stderr)
        .unwrap()
        .contains("manifesto atual: linha 2"));
}

#[test]
fn malformed_transport_rejected() {
    for input in [b"no separator".as_slice(), b"---\n---".as_slice()] {
        let result = compare(&["compare-manifests", "1"], input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn rejects_arguments_outside_contract() {
    for args in [
        vec!["compare-manifests"],
        vec!["compare-manifests", "2"],
        vec!["compare-manifests", "1", "--approve"],
    ] {
        let result = compare(&args, b"");
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn invalid_encoding_in_either_manifest_has_no_partial_success() {
    let valid = format!("fixture\t{A}\n");
    for (previous, current, expected) in [
        (
            b"\xff\n".as_slice(),
            valid.as_bytes(),
            "manifesto anterior:",
        ),
        (valid.as_bytes(), b"\xff".as_slice(), "manifesto atual:"),
    ] {
        let mut input = previous.to_vec();
        input.extend_from_slice(b"---\n");
        input.extend_from_slice(current);
        let result = compare(&["compare-manifests", "1"], &input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        let diagnostic = String::from_utf8(result.stderr).unwrap();
        assert!(diagnostic.contains(expected));
        assert!(diagnostic.contains("codificação inválida"));
    }
}
