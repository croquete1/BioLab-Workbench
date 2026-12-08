use std::process::{Command, Output};

const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

fn cli(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_biolab-core"))
        .args(args)
        .output()
        .expect("executável de teste disponível")
}

#[test]
fn format_success_is_not_verification() {
    let result = cli(&["check-reference", "1", "fixture-1", DIGEST]);
    assert!(result.status.success());
    assert_eq!(
        String::from_utf8(result.stdout).unwrap().trim(),
        r#"{"schema_version":1,"format_valid":true,"content_verified":false,"review_verified":false}"#
    );
    assert!(result.stderr.is_empty());
}

#[test]
fn invalid_reference_has_no_success_output() {
    for args in [
        ["check-reference", "2", "fixture", DIGEST],
        ["check-reference", "1", "../fixture", DIGEST],
        ["check-reference", "1", "fixture", "invalid"],
    ] {
        let result = cli(&args);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
        assert!(!result.stderr.is_empty());
    }
}

#[test]
fn rejects_extra_arguments_and_missing_fields() {
    for args in [
        vec!["check-reference", "1", "fixture"],
        vec!["check-reference", "1", "fixture", DIGEST, "--approve"],
        vec![],
    ] {
        let result = cli(&args);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn no_execution_or_approval_command() {
    for command in ["run", "approve", "execute", "shell"] {
        let result = cli(&[command]);
        assert_eq!(result.status.code(), Some(2));
        assert!(result.stdout.is_empty());
    }
}

#[test]
fn help_is_local() {
    let result = cli(&["--help"]);
    assert!(result.status.success());
    assert!(String::from_utf8(result.stdout)
        .unwrap()
        .contains("check-reference"));
}
