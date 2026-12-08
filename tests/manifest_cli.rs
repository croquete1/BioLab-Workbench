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

#[test]
fn describes_all_references_in_input_order_without_claiming_verification() {
    let second = "a".repeat(64);
    for newline in ["\n", "\r\n"] {
        let input = format!("fixture-z\t{DIGEST}{newline}fixture-a\t{second}{newline}");
        let result = manifest(&["describe-manifest", "1"], input.as_bytes());
        assert!(result.status.success());
        assert_eq!(
            String::from_utf8(result.stdout).unwrap().trim(),
            format!(
                r#"{{"schema_version":1,"format_valid":true,"reference_count":2,"references":[{{"identifier":"fixture-z","sha256":"{DIGEST}"}},{{"identifier":"fixture-a","sha256":"{second}"}}],"content_verified":false,"review_verified":false}}"#
            )
        );
        assert!(result.stderr.is_empty());
    }
}

#[test]
fn description_rejects_invalid_manifest_without_publishing_valid_prefix() {
    let prefix = format!("fixture\t{DIGEST}\n");
    for suffix in [
        format!("fixture\t{DIGEST}"),
        format!("bad/id\t{DIGEST}"),
        format!("bad\"id\t{DIGEST}"),
        format!("another\t{DIGEST}\textra"),
    ] {
        let input = format!("{prefix}{suffix}");
        let result = manifest(&["describe-manifest", "1"], input.as_bytes());
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(String::from_utf8(result.stderr)
            .unwrap()
            .contains("linha 2"));
    }
}

#[test]
fn description_preserves_manifest_limits_and_version_gate() {
    for input in [b"".as_slice(), b"\xff".as_slice()] {
        let result = manifest(&["describe-manifest", "1"], input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
    let input = vec![b'x'; biolab_core::manifest::MAX_MANIFEST_BYTES + 1];
    let result = manifest(&["describe-manifest", "1"], &input);
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    for args in [
        vec!["describe-manifest"],
        vec!["describe-manifest", "2"],
        vec!["describe-manifest", "1", "--approve"],
    ] {
        let result = manifest(&args, b"");
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn description_accepts_maximum_reference_count_and_rejects_excess() {
    let input: String = (0..biolab_core::manifest::MAX_REFERENCES)
        .map(|index| format!("fixture-{index}\t{DIGEST}\n"))
        .collect();
    let result = manifest(&["describe-manifest", "1"], input.as_bytes());
    assert!(result.status.success());
    let json = String::from_utf8(result.stdout).unwrap();
    assert!(json.contains("\"reference_count\":256"));
    assert_eq!(json.matches("\"identifier\":").count(), 256);
    let input = format!("{input}extra\t{DIGEST}\n");
    let result = manifest(&["describe-manifest", "1"], input.as_bytes());
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
}

#[test]
fn panel_reference_fixture_matches_real_cli_output() {
    let input = include_bytes!("fixtures/panel-references-v1.tsv");
    let expected = include_str!("fixtures/panel-references-v1.json");
    let result = manifest(&["describe-manifest", "1"], input);
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        expected.trim()
    );
    assert!(result.stderr.is_empty());
}

#[test]
fn a2_current_description_matches_comparison_fixture() {
    // A descrição usa precisamente o lado atual da fixture de comparação.
    let pair = include_str!("fixtures/panel-comparison-v1.tsv").replace("\r\n", "\n");
    let (_, current) = pair.split_once("\n---\n").expect("fixture com separador");
    let expected = include_str!("fixtures/a2-current-v1.json");
    let result = manifest(&["describe-manifest", "1"], current.as_bytes());
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        expected.trim()
    );
    assert!(result.stderr.is_empty());
}
