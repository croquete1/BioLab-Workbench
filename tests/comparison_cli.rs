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

#[test]
fn describes_four_states_with_canonical_order_and_nulls() {
    let input = format!("removed\t{A}\nchanged\t{A}\nunchanged\t{B}\r\n---\r\nunchanged\t{B}\nadded\t{A}\nchanged\t{B}");
    let result = compare(&["describe-comparison", "1"], input.as_bytes());
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        format!(
            concat!(
                r#"{{"schema_version":1,"format_valid":true,"added":1,"removed":1,"changed":1,"unchanged":1,"entries":["#,
                r#"{{"identifier":"added","state":"added","previous_sha256":null,"current_sha256":"{}"}},"#,
                r#"{{"identifier":"changed","state":"changed","previous_sha256":"{}","current_sha256":"{}"}},"#,
                r#"{{"identifier":"removed","state":"removed","previous_sha256":"{}","current_sha256":null}},"#,
                r#"{{"identifier":"unchanged","state":"unchanged","previous_sha256":"{}","current_sha256":"{}"}}"#,
                r#"],"content_verified":false,"review_verified":false}}"#
            ),
            A, A, B, A, B, B
        )
    );
    assert!(result.stderr.is_empty());
}

#[test]
fn description_rejects_both_invalid_manifests_without_partial_output() {
    let valid = format!("fixture\t{A}\n");
    let invalid = format!("{valid}fixture\t{B}\n");
    for (previous, current, expected) in [
        (&invalid, &valid, "manifesto anterior:"),
        (&valid, &invalid, "manifesto atual:"),
    ] {
        let input = format!("{previous}---\n{current}");
        let result = compare(&["describe-comparison", "1"], input.as_bytes());
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(String::from_utf8(result.stderr).unwrap().contains(expected));
    }
}

#[test]
fn description_rejects_invalid_transport_version_and_limits() {
    for input in [
        b"---\n---".to_vec(),
        b"no separator".to_vec(),
        vec![b'x'; biolab_core::comparison::MAX_COMPARISON_BYTES + 1],
    ] {
        let result = compare(&["describe-comparison", "1"], &input);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
    for args in [
        vec!["describe-comparison"],
        vec!["describe-comparison", "2"],
        vec!["describe-comparison", "1", "--approve"],
    ] {
        let result = compare(&args, b"");
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn panel_comparison_fixture_matches_real_cli_output() {
    let input = include_bytes!("fixtures/panel-comparison-v1.tsv");
    let expected = include_str!("fixtures/panel-comparison-v1.json");
    let result = compare(&["describe-comparison", "1"], input);
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        expected.trim()
    );
    assert!(result.stderr.is_empty());
}

#[test]
fn pair_matches_both_existing_cli_responses() {
    for newline in ["\n", "\r\n"] {
        let previous = format!("removed\t{A}{newline}changed\t{A}{newline}");
        let current = format!("changed\t{B}{newline}added\t{A}");
        let input = format!("{previous}---{newline}{current}");
        let refs = compare(&["describe-manifest", "1"], current.as_bytes());
        let changes = compare(&["describe-comparison", "1"], input.as_bytes());
        let pair = compare(&["describe-pair", "1"], input.as_bytes());
        assert!(refs.status.success() && changes.status.success() && pair.status.success());
        assert!(pair.stderr.is_empty());
        assert_eq!(
            String::from_utf8(pair.stdout).unwrap().trim(),
            format!(
                r#"{{"schema_version":1,"references":{},"comparison":{}}}"#,
                String::from_utf8(refs.stdout).unwrap().trim(),
                String::from_utf8(changes.stdout).unwrap().trim()
            )
        );
    }
}

#[test]
fn pair_rejects_invalid_sides_and_transport() {
    let valid = format!("fixture\t{A}\n");
    let invalid = format!("{valid}fixture\t{B}\n");
    for input in [
        format!("{invalid}---\n{valid}").into_bytes(),
        format!("{valid}---\n{invalid}").into_bytes(),
        b"---\n---".to_vec(),
        b"no separator".to_vec(),
        vec![b'x'; biolab_core::comparison::MAX_COMPARISON_BYTES + 1],
    ] {
        let pair = compare(&["describe-pair", "1"], &input);
        let description = compare(&["describe-comparison", "1"], &input);
        assert_eq!(pair.status.code(), Some(2));
        assert!(pair.stdout.is_empty());
        assert_eq!(pair.stderr, description.stderr);
    }
}
