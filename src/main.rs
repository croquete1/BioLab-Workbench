//! CLI local: valida metadados e distingue erros de entrada de falhas de I/O.
#![forbid(unsafe_code)]

use biolab_core::comparison::{
    compare_document, describe_document, describe_pair, ComparisonDetails, MAX_COMPARISON_BYTES,
};
use biolab_core::manifest::{parse_manifest, MAX_MANIFEST_BYTES};
use biolab_core::{EvidenceReference, SCHEMA_VERSION};
use std::env;
use std::ffi::OsString;
use std::io::{self, Read, Write};
use std::process::ExitCode;

const USAGE: &str = "Utilização: biolab-core check-reference <versão> <identificador> <sha256>\n       biolab-core check-manifest <versão> (TSV em stdin)\n       biolab-core describe-manifest <versão> (TSV em stdin)\n       biolab-core compare-manifests <versão> (dois TSV separados por --- em stdin)\n       biolab-core describe-comparison <versão> (mesmo transporte de comparação)\n       biolab-core describe-pair <versão> (mesmo transporte de comparação)";

#[derive(Debug)]
enum CliError {
    Invalid(String),
    Read,
}

fn invalid(message: impl Into<String>) -> CliError {
    CliError::Invalid(message.into())
}

fn read_bounded(input: &mut impl Read, limit: usize) -> Result<Vec<u8>, CliError> {
    // Um byte adicional distingue o limite exato de uma entrada excessiva.
    let mut bytes = Vec::new();
    input
        .take((limit + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| CliError::Read)?;
    Ok(bytes)
}

fn comparison_json(report: &ComparisonDetails) -> String {
    // Os valores foram validados como ASCII canónico; null distingue ausência.
    let json_digest = |digest: Option<&str>| match digest {
        Some(value) => format!(r#""{value}""#),
        None => "null".to_owned(),
    };
    let entries = report
        .entries
        .iter()
        .map(|entry| {
            format!(
                r#"{{"identifier":"{}","state":"{}","previous_sha256":{},"current_sha256":{}}}"#,
                entry.identifier,
                entry.state.as_str(),
                json_digest(entry.previous_sha256.as_deref()),
                json_digest(entry.current_sha256.as_deref())
            )
        })
        .collect::<Vec<_>>()
        .join(",");
    let counts = report.counts;
    format!(
        "{{\"schema_version\":1,\"format_valid\":true,\"added\":{},\"removed\":{},\"changed\":{},\"unchanged\":{},\"entries\":[{}],\"content_verified\":false,\"review_verified\":false}}",
        counts.added, counts.removed, counts.changed, counts.unchanged, entries
    )
}

fn manifest_json(references: &[EvidenceReference]) -> String {
    // O parser garante identificadores e digests ASCII canónicos, sem
    // caracteres que exijam escape JSON. Não serializar entradas brutas.
    // A ordem original permite apresentar a mesma sequência ao operador.
    let entries = references
        .iter()
        .map(|reference| {
            format!(
                r#"{{"identifier":"{}","sha256":"{}"}}"#,
                reference.identifier(),
                reference.sha256()
            )
        })
        .collect::<Vec<_>>()
        .join(",");
    format!(
        "{{\"schema_version\":1,\"format_valid\":true,\"reference_count\":{},\"references\":[{}],\"content_verified\":false,\"review_verified\":false}}",
        references.len(),
        entries
    )
}

fn response(
    mut args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
) -> Result<String, CliError> {
    let command = args.next().ok_or_else(|| invalid(USAGE))?;
    if command == "--help" && args.next().is_none() {
        return Ok(USAGE.to_owned());
    }

    if command == "check-manifest"
        || command == "describe-manifest"
        || command == "compare-manifests"
        || command == "describe-comparison"
        || command == "describe-pair"
    {
        let version = args.next().ok_or_else(|| invalid(USAGE))?;
        if args.next().is_some() {
            return Err(invalid(USAGE));
        }
        let version = version
            .to_str()
            .ok_or_else(|| invalid("argumentos com codificação inválida"))?;

        // Validar argumentos e versão antes de consumir uma entrada potencialmente bloqueante.
        if version != SCHEMA_VERSION {
            return Err(invalid("versão de contrato não suportada"));
        }

        if command == "describe-pair" {
            let bytes = read_bounded(input, MAX_COMPARISON_BYTES)?;
            let pair =
                describe_pair(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            return Ok(format!(
                r#"{{"schema_version":1,"references":{},"comparison":{}}}"#,
                manifest_json(&pair.current),
                comparison_json(&pair.comparison)
            ));
        }

        if command == "describe-comparison" {
            let bytes = read_bounded(input, MAX_COMPARISON_BYTES)?;
            let report =
                describe_document(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            return Ok(comparison_json(&report));
        }

        if command == "compare-manifests" {
            let bytes = read_bounded(input, MAX_COMPARISON_BYTES)?;
            let result =
                compare_document(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            return Ok(format!(
                "{{\"schema_version\":1,\"format_valid\":true,\"added\":{},\"removed\":{},\"changed\":{},\"unchanged\":{},\"content_verified\":false,\"review_verified\":false}}",
                result.added, result.removed, result.changed, result.unchanged
            ));
        }

        let bytes = read_bounded(input, MAX_MANIFEST_BYTES)?;
        let references =
            parse_manifest(version, &bytes).map_err(|error| invalid(error.to_string()))?;
        if command == "describe-manifest" {
            return Ok(manifest_json(&references));
        }
        return Ok(format!(
            "{{\"schema_version\":1,\"format_valid\":true,\"reference_count\":{},\"content_verified\":false,\"review_verified\":false}}",
            references.len()
        ));
    }

    if command != "check-reference" {
        return Err(invalid(USAGE));
    }

    // Aceitar apenas os três campos previstos, sem interpretar caminhos ou comandos.
    let values: Vec<_> = args.take(4).collect();
    let [version, identifier, sha256] = values.as_slice() else {
        return Err(invalid(USAGE));
    };
    let (Some(version), Some(identifier), Some(sha256)) =
        (version.to_str(), identifier.to_str(), sha256.to_str())
    else {
        return Err(invalid("argumentos com codificação inválida"));
    };

    EvidenceReference::parse(version, identifier, sha256)
        .map_err(|error| invalid(error.to_string()))?;
    Ok(
        r#"{"schema_version":1,"format_valid":true,"content_verified":false,"review_verified":false}"#
            .to_owned(),
    )
}

fn run(
    args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
    output: &mut impl Write,
    errors: &mut impl Write,
) -> u8 {
    // Preparar a resposta integral antes de escrever; uma falha de transporte nunca devolve sucesso.
    match response(args, input) {
        Ok(message) => {
            if writeln!(output, "{message}")
                .and_then(|_| output.flush())
                .is_err()
            {
                let _ = writeln!(errors, "não foi possível escrever a resposta");
                return 1;
            }
            0
        }
        Err(CliError::Invalid(message)) => {
            let _ = writeln!(errors, "{message}");
            2
        }
        Err(CliError::Read) => {
            let _ = writeln!(errors, "não foi possível ler a entrada");
            1
        }
    }
}

fn main() -> ExitCode {
    ExitCode::from(run(
        env::args_os().skip(1),
        &mut io::stdin().lock(),
        &mut io::stdout().lock(),
        &mut io::stderr().lock(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

    fn args(values: &[&str]) -> impl Iterator<Item = OsString> {
        values
            .iter()
            .map(OsString::from)
            .collect::<Vec<_>>()
            .into_iter()
    }

    struct FailingReader;

    impl Read for FailingReader {
        fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
            Err(io::Error::other("fixture de falha de leitura"))
        }
    }

    struct PrefixThenFailure<'a> {
        prefix: &'a [u8],
    }

    impl Read for PrefixThenFailure<'_> {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            if self.prefix.is_empty() {
                return Err(io::Error::other("fixture de falha após leitura parcial"));
            }
            self.prefix.read(buffer)
        }
    }

    struct FailingWriter {
        fail_on_flush: bool,
    }

    impl Write for FailingWriter {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            if self.fail_on_flush {
                Ok(bytes.len())
            } else {
                Err(io::Error::other("fixture de falha de escrita"))
            }
        }

        fn flush(&mut self) -> io::Result<()> {
            Err(io::Error::other("fixture de falha de flush"))
        }
    }

    #[test]
    fn read_failure_never_reports_success() {
        let mut output = Vec::new();
        let mut errors = Vec::new();
        let code = run(
            args(&["check-manifest", "1"]),
            &mut FailingReader,
            &mut output,
            &mut errors,
        );
        assert_eq!(code, 1);
        assert!(output.is_empty());
        assert!(!errors.is_empty());
    }

    #[test]
    fn partial_read_failure_never_reports_success() {
        let manifest = format!("fixture\t{DIGEST}\n");
        let comparison = format!("{manifest}---\n{manifest}");
        for (command, prefix) in [
            ("check-manifest", manifest.as_bytes()),
            ("describe-manifest", manifest.as_bytes()),
            ("compare-manifests", comparison.as_bytes()),
            ("describe-comparison", comparison.as_bytes()),
            ("describe-pair", comparison.as_bytes()),
        ] {
            // Mesmo um prefixo integralmente válido não substitui EOF confirmado.
            let mut output = Vec::new();
            let mut errors = Vec::new();
            let code = run(
                args(&[command, "1"]),
                &mut PrefixThenFailure { prefix },
                &mut output,
                &mut errors,
            );
            assert_eq!(code, 1);
            assert!(output.is_empty());
            assert!(!errors.is_empty());
        }
    }

    #[test]
    fn invalid_arguments_do_not_read_input() {
        for values in [
            vec!["check-manifest", "2"],
            vec!["describe-manifest", "2"],
            vec!["describe-manifest", "1", "extra"],
            vec!["compare-manifests", "1", "extra"],
            vec!["describe-comparison", "1", "extra"],
            vec!["describe-comparison", "2"],
            vec!["describe-pair", "2"],
            vec!["describe-pair", "1", "extra"],
            vec!["check-reference", "1", "id"],
        ] {
            let mut output = Vec::new();
            let code = run(
                args(&values),
                &mut FailingReader,
                &mut output,
                &mut Vec::new(),
            );
            assert_eq!(code, 2);
            assert!(output.is_empty());
        }
    }

    #[test]
    fn output_failure_never_reports_success() {
        for fail_on_flush in [false, true] {
            let mut errors = Vec::new();
            let code = run(
                args(&["check-reference", "1", "fixture", DIGEST]),
                &mut io::empty(),
                &mut FailingWriter { fail_on_flush },
                &mut errors,
            );
            assert_eq!(code, 1);
            assert!(!errors.is_empty());
        }
    }

    #[test]
    fn description_output_failure_never_reports_success() {
        let input = format!("fixture\t{DIGEST}");
        for fail_on_flush in [false, true] {
            let mut errors = Vec::new();
            let code = run(
                args(&["describe-manifest", "1"]),
                &mut input.as_bytes(),
                &mut FailingWriter { fail_on_flush },
                &mut errors,
            );
            assert_eq!(code, 1);
            assert!(!errors.is_empty());
        }
    }

    #[test]
    fn comparison_description_output_failure_never_reports_success() {
        let input = format!("fixture\t{DIGEST}\n---\nfixture\t{DIGEST}");
        for command in ["describe-comparison", "describe-pair"] {
            for fail_on_flush in [false, true] {
                let mut errors = Vec::new();
                let code = run(
                    args(&[command, "1"]),
                    &mut input.as_bytes(),
                    &mut FailingWriter { fail_on_flush },
                    &mut errors,
                );
                assert_eq!(code, 1);
                assert!(!errors.is_empty());
            }
        }
    }

    #[test]
    fn diagnostic_failure_preserves_exit_code() {
        let code = run(
            args(&["check-reference"]),
            &mut io::empty(),
            &mut Vec::new(),
            &mut FailingWriter {
                fail_on_flush: false,
            },
        );
        assert_eq!(code, 2);
    }

    #[test]
    fn bounded_read_leaves_excess_unconsumed() {
        let data = [b'x'; 32];
        let mut input = data.as_slice();
        assert_eq!(read_bounded(&mut input, 8).unwrap().len(), 9);
        assert_eq!(input.len(), 23);
    }
}
