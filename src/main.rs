//! CLI local: valida metadados e distingue erros de entrada de falhas de I/O.
#![forbid(unsafe_code)]

mod change_cli;
mod exchange_json;
use exchange_json::{
    append_adapter_json, exchange_description_json, exchange_summary_json, fixture_log_json,
};
mod history_options;
mod recovery_cli;

use biolab_core::adapter::{
    parse_catalog, parse_descriptor, validate_descriptor, MAX_CATALOG_BYTES, MAX_DESCRIPTOR_BYTES,
};
use biolab_core::comparison::{
    compare_document, describe_document, describe_pair, ComparisonDetails, MAX_COMPARISON_BYTES,
};
use biolab_core::manifest::{count_manifest, parse_manifest, MAX_MANIFEST_BYTES};
use biolab_core::{
    exchange_log, queue, validate_reference, workspace, EvidenceReference, SCHEMA_VERSION,
};
use std::env;
use std::ffi::OsString;
use std::fmt::Write as _;
use std::io::{self, IsTerminal, Read, Write};
use std::process::ExitCode;

const USAGE: &str = concat!(
    "Utilização: biolab-core check-reference <versão> <identificador> <sha256>\n",
    "       biolab-core check-manifest <versão> (TSV em stdin)\n",
    "       biolab-core describe-manifest <versão> (TSV em stdin)\n",
    "       biolab-core compare-manifests <versão> (dois TSV separados por --- em stdin)\n",
    "       biolab-core describe-comparison <versão> (mesmo transporte de comparação)\n",
    "       biolab-core describe-pair <versão> (mesmo transporte de comparação)\n",
    "       biolab-core check-adapter <versão> (descritor TSV em stdin)\n",
    "       biolab-core describe-adapter <versão> (descritor TSV em stdin)\n",
    "       biolab-core describe-adapter-catalog <versão> (descritores TSV separados por --- em stdin)\n",
    "       biolab-core describe-scratch-queue <versão> (fila transitória em stdin)\n",
    "       biolab-core check-scratch-publication <versão> (fila e registo separados por === em stdin)\n",
    "       biolab-core review-scratch-publication <versão> (fila e registo separados por === em stdin)\n",
    "       biolab-core inspect-scratch-publication <versão> <fila> <raiz>\n",
    "       biolab-core inspect-scratch <versão> <fila> <raiz> [--waiting] [posição]\n",
    "       biolab-core check-scratch-recovery <versão> <fila> <raiz> (fila e registo anteriores separados por === em stdin)\n",
    "       biolab-core preview-scratch-recovery <versão> <fila> <raiz> [--save-before NOVO.tsv] <decisão> (JSON)\n",
    "       biolab-core recover-scratch <versão> <fila> <raiz> [--save-before NOVO.tsv] <decisão> (terminal interativo)\n",
    "       biolab-core review-scratch-decision <versão> <fila> <raiz> [--input ANTERIOR.tsv] <decisão> (por omissão, fila e registo anteriores separados por === em stdin)\n",
    "       <decisão> aceita settle | interrupt | abandon <id/tentativa>... | cancel-waiting <id/versão>...\n",
    "       ou resolve <ação/id/versão>... com hold, abandon ou cancel-waiting\n",
    "       só review-scratch-decision admite retry-watched/id/tentativa em resolve (sem escrita)\n",
    "       para continuar, use resolve-after <par-anterior> <ação/id/versão>... na pré-visualização e no terminal\n",
    "       biolab-core describe-queue <versão> (ficheiro da fila em stdin)\n",
    "       biolab-core inspect-queue <versão> <fila> [posição]\n",
    "       biolab-core check-local-queue-recovery <versão> <fila> (TSV anterior em stdin)\n",
    "       biolab-core check-queue-recovery <versão> (dois TSV separados por --- em stdin)\n",
    "       biolab-core describe-workspaces <versão> <raiz-local> (inventário só de leitura)\n",
    "       biolab-core describe-tracked-queue <versão> (fila com áreas em stdin)\n",
    "       biolab-core review-tracked-bindings <versão> [posição] (fila com áreas em stdin)\n",
    "       biolab-core inspect-tracked-bindings <versão> <fila> <raiz> [posição]\n",
    "       biolab-core check-tracked-recovery <versão> (duas filas separadas por === em stdin)\n",
    "       biolab-core check-tracked-cancellation <versão> <id/tentativa>... (duas filas separadas por === em stdin)\n",
    "       biolab-core capture-recovery-history <versão> [ficheiros] <fila> <raiz> begin | interrupt | cancel <id/tentativa>... | reconcile <retry/id/tentativa|finish/id/tentativa>...\n",
    "                    (após begin, histórico anterior em stdin. Saída privada com chaves e identidades locais)\n",
    "       biolab-core review-recovery-chain <versão> --input <histórico> --since <referência> [posição]\n",
    "       biolab-core check-recovery-hold <versão> --input <histórico> --since <referência> <fila> <raiz> interrupt | cancel <id/tentativa>...\n",
    "       biolab-core check-tracked-history <versão> [ficheiros] (histórico em stdin)\n",
    "       biolab-core describe-recovery-history <versão> [ficheiros] (--archive | <fila> <raiz>) [posição] (histórico em stdin)\n",
    "       biolab-core review-recovery-history <versão> [ficheiros] [<fila> <raiz>] (histórico em stdin, HTML em stdout)\n",
    "       biolab-core compare-recovery-history <versão> [ficheiros] (--against <histórico> | [--inspect] <fila> <raiz>) [posição | --html]\n",
    "       biolab-core describe-recovery-diff <versão> [posição] (as mesmas duas filas em stdin)\n",
    "       biolab-core describe-recovery <versão> <raiz-local> [posição] (fila com áreas em stdin)\n",
    "       biolab-core review-recovery <versão> <raiz-local> [--pair] (relatório HTML em stdout)\n",
    "       biolab-core preview-recovery <versão> <fila> <raiz-local> interrupt | cancel <id/tentativa>... (HTML)\n",
    "       biolab-core record-recovery <versão> [ficheiros] <fila> <raiz-local> interrupt | cancel <id/tentativa>... (terminal interativo)\n",
    "       [ficheiros] aceita --input ANTERIOR.tsv e --output NOVO.tsv, NOVO.json ou NOVO.html conforme o comando.\n",
    "       biolab-core check-exchange-log <versão> (lote binário sintético em stdin)\n",
    "       biolab-core describe-exchange-log <versão> (descritor e pares do lote em stdin)\n",
    "       biolab-core check-echo-log <versão> <fila> <raiz> (lote binário sintético em stdin)\n",
    "       biolab-core check-fixture-log <versão> <fila> (lote binário sintético em stdin)",
);

#[derive(Debug)]
enum CliError {
    Invalid(String),
    Divergent(String),
    Published(String),
    Read,
}

#[derive(Debug)]
enum CliReply {
    Content(String),
    Saved(&'static str),
}

impl CliReply {
    fn message(&self) -> &str {
        match self {
            Self::Content(value) => value,
            Self::Saved(receipt) => receipt,
        }
    }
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

fn append_digest(output: &mut String, digest: Option<&str>) {
    match digest {
        Some(value) => {
            output.push('"');
            output.push_str(value);
            output.push('"');
        }
        None => output.push_str("null"),
    }
}

fn append_comparison_json(output: &mut String, report: &ComparisonDetails) {
    // O buffer final recebe os campos diretamente; não criar strings por
    // entrada nem emitir bytes antes de validar integralmente os manifestos.
    let counts = report.counts;
    write!(
        output,
        "{{\"schema_version\":1,\"format_valid\":true,\"added\":{},\"removed\":{},\"changed\":{},\"unchanged\":{},\"entries\":[",
        counts.added, counts.removed, counts.changed, counts.unchanged
    )
    .expect("formatar numa String não falha");
    for (index, entry) in report.entries.iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        write!(
            output,
            r#"{{"identifier":"{}","state":"{}","previous_sha256":"#,
            entry.identifier,
            entry.state.as_str()
        )
        .expect("formatar numa String não falha");
        append_digest(output, entry.previous_sha256.as_deref());
        output.push_str(",\"current_sha256\":");
        append_digest(output, entry.current_sha256.as_deref());
        output.push('}');
    }
    output.push_str("],\"content_verified\":false,\"review_verified\":false}");
}

fn append_manifest_json(output: &mut String, references: &[EvidenceReference]) {
    // O parser garante ASCII canónico, sem caracteres a escapar. Preservar
    // a ordem original e escrever diretamente no buffer do chamador.
    write!(
        output,
        "{{\"schema_version\":1,\"format_valid\":true,\"reference_count\":{},\"references\":[",
        references.len()
    )
    .expect("formatar numa String não falha");
    for (index, reference) in references.iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        write!(
            output,
            r#"{{"identifier":"{}","sha256":"{}"}}"#,
            reference.identifier(),
            reference.sha256()
        )
        .expect("formatar numa String não falha");
    }
    output.push_str("],\"content_verified\":false,\"review_verified\":false}");
}

fn exchange_error(error: exchange_log::LogReadError) -> CliError {
    match error {
        exchange_log::LogReadError::Contract(error) => invalid(error.to_string()),
        exchange_log::LogReadError::Read(_) => CliError::Read,
    }
}

fn fixture_error(error: queue::fixture::LogReviewError) -> CliError {
    use queue::{fixture::LogReviewError, history::HistoryError};
    match error {
        LogReviewError::Input(input) => exchange_error(input),
        LogReviewError::Snapshot(HistoryError::FileUnavailable) => CliError::Read,
        LogReviewError::Snapshot(HistoryError::InvalidSnapshot(_)) => {
            invalid("fotografia da fila inválida")
        }
        _ => CliError::Divergent(error.to_string()),
    }
}

fn append_queue_json(output: &mut String, jobs: &[queue::Job]) {
    // Chaves e adaptadores são identificadores canónicos validados (ASCII, sem escapes).
    // Uma descrição não executa nem autoriza nada, e não confirma que a fila está em uso.
    let states = [
        queue::State::Queued,
        queue::State::Running,
        queue::State::Succeeded,
        queue::State::Failed,
        queue::State::Cancelled,
        queue::State::Interrupted,
    ];
    let mut counts = [0_usize; 6];
    output.push_str(r#"{"schema_version":1,"format_valid":true,"jobs":["#);
    for (index, job) in jobs.iter().enumerate() {
        // Contar durante a emissão; a correspondência é exaustiva.
        let slot = match job.state {
            queue::State::Queued => 0,
            queue::State::Running => 1,
            queue::State::Succeeded => 2,
            queue::State::Failed => 3,
            queue::State::Cancelled => 4,
            queue::State::Interrupted => 5,
        };
        counts[slot] += 1;
        if index > 0 {
            output.push(',');
        }
        write!(
            output,
            r#"{{"id":{},"key":"{}","adapter_id":"{}","state":"{}","attempts":{}}}"#,
            job.id,
            job.key,
            job.adapter_id,
            job.state.as_str(),
            job.attempts
        )
        .expect("formatar numa String não falha");
    }
    output.push_str(r#"],"counts":{"#);
    for (index, (state, count)) in states.iter().zip(counts).enumerate() {
        if index > 0 {
            output.push(',');
        }
        write!(output, r#""{}":{}"#, state.as_str(), count)
            .expect("formatar numa String não falha");
    }
    output.push_str(r#"},"execution_authorized":false,"review_verified":false}"#);
}

fn append_workspace_inventory_json(output: &mut String, inventory: &workspace::WorkspaceInventory) {
    write!(
        output,
        r#"{{"schema_version":1,"scope":"possible_workspace_inventory","candidate_count":{},"omitted_candidates":{},"unclassified_entries":{},"candidates":["#,
        inventory.candidate_count,
        inventory.omitted_candidates,
        inventory.unclassified_entries,
    )
    .expect("formatar numa String não falha");
    for (index, candidate) in inventory.candidates.iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        // O inventário só contém nomes ASCII validados pela convenção do projeto.
        write!(
            output,
            r#"{{"name":"{}","owner_marker":"{}"}}"#,
            candidate.name,
            candidate.marker.as_str(),
        )
        .expect("formatar numa String não falha");
    }
    output.push_str(
        r#"],"snapshot_verified":false,"ownership_verified":false,"processes_confirmed_empty":false,"recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}"#,
    );
}

fn response(
    mut args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
) -> Result<CliReply, CliError> {
    let command = args.next().ok_or_else(|| invalid(USAGE))?;
    let content = |message| Ok(CliReply::Content(message));
    if command == "--help" && args.next().is_none() {
        return content(USAGE.to_owned());
    }

    if command == "preview-recovery" {
        return change_cli::preview(args).map(CliReply::Content);
    }
    if command == "preview-scratch-recovery" {
        return change_cli::scratch::preview(args).map(CliReply::Content);
    }
    if command == "review-scratch-decision" {
        return change_cli::scratch::check(args, input).map(CliReply::Content);
    }
    if command == "check-tracked-cancellation" {
        return change_cli::check(args, input).map(CliReply::Content);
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
            let mut output = String::new();
            output.push_str("{\"schema_version\":1,\"references\":");
            append_manifest_json(&mut output, &pair.current);
            output.push_str(",\"comparison\":");
            append_comparison_json(&mut output, &pair.comparison);
            output.push('}');
            return content(output);
        }

        if command == "describe-comparison" {
            let bytes = read_bounded(input, MAX_COMPARISON_BYTES)?;
            let report =
                describe_document(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            let mut output = String::new();
            append_comparison_json(&mut output, &report);
            return content(output);
        }

        if command == "compare-manifests" {
            let bytes = read_bounded(input, MAX_COMPARISON_BYTES)?;
            let result =
                compare_document(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            return content(format!(
                "{{\"schema_version\":1,\"format_valid\":true,\"added\":{},\"removed\":{},\"changed\":{},\"unchanged\":{},\"content_verified\":false,\"review_verified\":false}}",
                result.added, result.removed, result.changed, result.unchanged
            ));
        }

        let bytes = read_bounded(input, MAX_MANIFEST_BYTES)?;
        if command == "describe-manifest" {
            let references =
                parse_manifest(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            let mut output = String::new();
            append_manifest_json(&mut output, &references);
            return content(output);
        }
        let count = count_manifest(version, &bytes).map_err(|error| invalid(error.to_string()))?;
        return content(format!(
            "{{\"schema_version\":1,\"format_valid\":true,\"reference_count\":{},\"content_verified\":false,\"review_verified\":false}}",
            count
        ));
    }

    if command == "check-adapter" || command == "describe-adapter" {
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
        let bytes = read_bounded(input, MAX_DESCRIPTOR_BYTES)?;
        if command == "check-adapter" {
            validate_descriptor(version, &bytes).map_err(|error| invalid(error.to_string()))?;
            return content(r#"{"schema_version":1,"format_valid":true,"artifact_verified":false,"resources_reserved":false,"execution_authorized":false,"review_verified":false}"#.to_owned());
        }
        let descriptor =
            parse_descriptor(version, &bytes).map_err(|error| invalid(error.to_string()))?;
        let mut output = String::new();
        append_adapter_json(&mut output, &descriptor);
        return content(output);
    }

    if command == "describe-adapter-catalog" {
        let version = args.next().ok_or_else(|| invalid(USAGE))?;
        if args.next().is_some() {
            return Err(invalid(USAGE));
        }
        let version = version
            .to_str()
            .ok_or_else(|| invalid("argumentos com codificação inválida"))?;
        if version != SCHEMA_VERSION {
            return Err(invalid("versão de contrato não suportada"));
        }
        let bytes = read_bounded(input, MAX_CATALOG_BYTES)?;
        let entries = parse_catalog(version, &bytes).map_err(|error| invalid(error.to_string()))?;
        let mut output = String::new();
        write!(
            output,
            r#"{{"schema_version":1,"format_valid":true,"descriptor_count":{},"descriptors":["#,
            entries.len()
        )
        .expect("formatar numa String não falha");
        for (index, descriptor) in entries.iter().enumerate() {
            if index != 0 {
                output.push(',');
            }
            append_adapter_json(&mut output, descriptor);
        }
        output.push_str(
            r#"],"artifact_verified":false,"resources_reserved":false,"execution_authorized":false,"review_verified":false}"#,
        );
        return content(output);
    }

    if command == "check-echo-log" {
        use queue::scratch::echo::{EchoOutcomes, EchoReviewError};
        let (Some(version), Some(path), Some(root), None) =
            (args.next(), args.next(), args.next(), args.next())
        else {
            return Err(invalid(USAGE));
        };
        if version != SCHEMA_VERSION || path.is_empty() || root.is_empty() {
            return Err(invalid(USAGE));
        }
        let report = EchoOutcomes::check_saved(path.as_ref(), root.as_ref(), SCHEMA_VERSION, input)
            .map_err(|error| match error {
                EchoReviewError::Log(error) => fixture_error(error),
                EchoReviewError::Queue(queue::QueueError::Io(_)) => CliError::Read,
                _ => CliError::Divergent(error.to_string()),
            })?;
        return content(report.to_json());
    }

    if command == "check-fixture-log" {
        let (Some(version), Some(path), None) = (args.next(), args.next(), args.next()) else {
            return Err(invalid(USAGE));
        };
        if version != SCHEMA_VERSION || path.is_empty() {
            return Err(invalid(USAGE));
        }
        let log = queue::fixture::FixtureLog::from_file(
            std::path::Path::new(&path),
            SCHEMA_VERSION,
            input,
        )
        .map_err(fixture_error)?;
        return content(fixture_log_json(log, false));
    }

    if command == "check-exchange-log" || command == "describe-exchange-log" {
        let version = args.next().ok_or_else(|| invalid(USAGE))?;
        if args.next().is_some() {
            return Err(invalid(USAGE));
        }
        let version = version
            .to_str()
            .ok_or_else(|| invalid("argumentos com codificação inválida"))?;
        if version != SCHEMA_VERSION {
            return Err(invalid("versão de contrato não suportada"));
        }
        return if command == "describe-exchange-log" {
            let log = exchange_log::describe_log_reader(version, input).map_err(exchange_error)?;
            content(exchange_description_json(log))
        } else {
            let summary = exchange_log::check_log_reader(version, input).map_err(exchange_error)?;
            content(exchange_summary_json(summary))
        };
    }

    if command != "check-reference" {
        return recovery_cli::response(
            command.to_str().ok_or_else(|| invalid(USAGE))?,
            args,
            input,
        );
    }

    // Aceitar apenas os três campos previstos, sem interpretar caminhos ou comandos.
    let (Some(version), Some(identifier), Some(sha256), None) =
        (args.next(), args.next(), args.next(), args.next())
    else {
        return Err(invalid(USAGE));
    };
    let (Some(version), Some(identifier), Some(sha256)) =
        (version.to_str(), identifier.to_str(), sha256.to_str())
    else {
        return Err(invalid("argumentos com codificação inválida"));
    };

    validate_reference(version, identifier, sha256).map_err(|error| invalid(error.to_string()))?;
    content(
        r#"{"schema_version":1,"format_valid":true,"content_verified":false,"review_verified":false}"#
            .to_owned(),
    )
}

// Um diagnóstico só foi entregue se a escrita e o flush terminarem.
fn write_diagnostic(errors: &mut impl Write, message: &str) -> io::Result<()> {
    writeln!(errors, "{message}")?;
    errors.flush()
}

fn run(
    args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
    output: &mut impl Write,
    errors: &mut impl Write,
) -> u8 {
    // Preparar a resposta integral antes de escrever; uma falha de transporte nunca devolve sucesso.
    match response(args, input) {
        Ok(reply) => {
            if writeln!(output, "{}", reply.message())
                .and_then(|_| output.flush())
                .is_err()
            {
                if matches!(reply, CliReply::Saved(_)) {
                    let _ = write_diagnostic(
                        errors,
                        "ficheiro guardado. Falha na entrega da confirmação",
                    );
                    return 5;
                }
                let _ = write_diagnostic(errors, "não foi possível escrever a resposta");
                return 1;
            }
            0
        }
        Err(CliError::Invalid(message)) => {
            if write_diagnostic(errors, &message).is_err() {
                1
            } else {
                2
            }
        }
        Err(CliError::Divergent(message)) => {
            if write_diagnostic(errors, &message).is_err() {
                1
            } else {
                3
            }
        }
        Err(CliError::Published(message)) => {
            let _ = write_diagnostic(errors, &message);
            5
        }
        Err(CliError::Read) => {
            let _ = write_diagnostic(errors, "não foi possível ler a entrada");
            1
        }
    }
}

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1).peekable();
    if let Some(mode) = args.next_if(|a| a == "init-quota-ledger" || a == "--quota-ledger") {
        let create = mode == "init-quota-ledger";
        let Some(path) = args.next() else {
            return ExitCode::from(2);
        };
        if (create && args.peek().is_some()) || (!create && args.peek().is_none()) {
            return ExitCode::from(2);
        }
        let path = std::path::Path::new(&path);
        let result = if create {
            queue::init_quota_ledger(path)
        } else {
            queue::use_quota_ledger(path)
        };
        if result.is_err() {
            let _ = write_diagnostic(
                &mut io::stderr().lock(),
                "registo de quota indisponível, inválido ou ocupado",
            );
            return ExitCode::FAILURE;
        }
        if create {
            return ExitCode::SUCCESS;
        }
    }
    if let Some(command) = args.next_if(|arg| arg == "record-recovery" || arg == "recover-scratch")
    {
        let terminal = io::stdin().is_terminal() && io::stdout().is_terminal();
        let record = if command == "recover-scratch" {
            change_cli::scratch::record
        } else {
            change_cli::record
        };
        return ExitCode::from(record(
            args,
            terminal,
            &mut io::stdin().lock(),
            &mut io::stdout().lock(),
            &mut io::stderr().lock(),
        ));
    }
    ExitCode::from(run(
        args,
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

    pub(super) struct FailingReader;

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
            vec!["check-adapter", "2"],
            vec!["check-adapter"],
            vec!["describe-adapter", "1", "extra"],
            vec!["describe-adapter", "2"],
            vec!["describe-scratch-queue"],
            vec!["describe-scratch-queue", "2"],
            vec!["describe-scratch-queue", "1", "extra"],
            vec!["check-scratch-publication"],
            vec!["check-scratch-publication", "2"],
            vec!["check-scratch-publication", "1", "extra"],
            vec!["review-scratch-publication"],
            vec!["review-scratch-publication", "2"],
            vec!["review-scratch-publication", "1", "extra"],
            vec!["inspect-scratch-publication", "1", "fila"],
            vec!["inspect-scratch-publication", "1", "", "raiz"],
            vec!["inspect-scratch-publication", "2", "fila", "raiz"],
            vec!["inspect-scratch-publication", "1", "fila", "raiz", "extra"],
            vec!["inspect-scratch", "1", "fila"],
            vec!["inspect-scratch", "1", "", "raiz"],
            vec!["inspect-scratch", "1", "fila", "raiz", "01"],
            vec!["inspect-scratch", "1", "fila", "raiz", "0", "extra"],
            vec!["check-scratch-recovery", "2", "fila", "raiz"],
            vec!["check-scratch-recovery", "1", "fila", ""],
            vec!["check-scratch-recovery", "1", "fila", "raiz", "extra"],
            vec!["describe-queue"],
            vec!["describe-queue", "2"],
            vec!["describe-queue", "1", "extra"],
            vec!["inspect-queue", "1"],
            vec!["inspect-queue", "1", ""],
            vec!["inspect-queue", "1", "fila", "01"],
            vec!["inspect-queue", "1", "fila", "0", "extra"],
            vec!["check-local-queue-recovery", "2", "fila"],
            vec!["check-local-queue-recovery", "1", ""],
            vec!["check-local-queue-recovery", "1", "fila", "extra"],
            vec!["check-queue-recovery"],
            vec!["check-queue-recovery", "2"],
            vec!["check-queue-recovery", "1", "extra"],
            vec!["describe-recovery", "1"],
            vec!["describe-recovery", "1", ".", "01"],
            vec!["describe-recovery", "1", ".", "-1"],
            vec!["describe-recovery", "1", ".", "0", "extra"],
            vec!["review-recovery", "1"],
            vec!["review-recovery", "1", "", "--pair"],
            vec!["review-recovery", "2", "."],
            vec!["review-recovery", "1", ".", "0"],
            vec!["review-recovery", "1", ".", "--pair", "extra"],
            vec!["describe-tracked-queue", "1", "extra"],
            vec!["review-tracked-bindings", "1", "01"],
            vec!["review-tracked-bindings", "2"],
            vec!["review-tracked-bindings", "1", "0", "extra"],
            vec!["inspect-tracked-bindings", "1", "fila"],
            vec!["inspect-tracked-bindings", "1", "fila", ""],
            vec!["inspect-tracked-bindings", "1", "fila", "raiz", "01"],
            vec![
                "inspect-tracked-bindings",
                "1",
                "fila",
                "raiz",
                "0",
                "extra",
            ],
            vec!["check-tracked-recovery", "2"],
            vec!["describe-recovery-diff", "1", "01"],
            vec!["describe-recovery-diff", "1", "256", "extra"],
            vec!["describe-recovery-diff", "1", "20001"],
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

    #[cfg(any(unix, windows))]
    #[test]
    fn queue_invalid_encoding_diagnostic_matches_other_commands() {
        #[cfg(unix)]
        let invalid_version = {
            use std::os::unix::ffi::OsStringExt;
            OsString::from_vec(vec![0xff])
        };
        #[cfg(windows)]
        let invalid_version = {
            use std::os::windows::ffi::OsStringExt;
            OsString::from_wide(&[0xd800])
        };
        for command in [
            "describe-queue",
            "describe-scratch-queue",
            "check-scratch-publication",
            "review-scratch-publication",
            "check-queue-recovery",
            "describe-tracked-queue",
            "review-tracked-bindings",
            "check-tracked-recovery",
            "describe-recovery-diff",
            "check-manifest",
            "check-adapter",
        ] {
            let values = [OsString::from(command), invalid_version.clone()];
            let mut output = Vec::new();
            let mut errors = Vec::new();
            assert_eq!(
                run(
                    values.into_iter(),
                    &mut FailingReader,
                    &mut output,
                    &mut errors
                ),
                2
            );
            assert!(output.is_empty());
            assert_eq!(errors, "argumentos com codificação inválida\n".as_bytes());
        }
    }

    #[test]
    fn lost_receipt_reports_publication_after_history_and_report_saves() {
        use biolab_core::queue::history::{read_history_file, Capture};
        use biolab_core::queue::Queue;
        use biolab_core::workspace::TaskWorkspace;
        use std::fs;
        let home = TaskWorkspace::create(&std::env::temp_dir(), "history-output").unwrap();
        let path = home.path().join("queue");
        let areas = home.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let queue = Queue::create_tracked(&path, &areas).unwrap();
        let expected = Capture::Begin.from_queue(&queue, &areas).unwrap();
        let before = fs::read(&path).unwrap();
        drop(queue);
        for fail_on_flush in [false, true] {
            let capture = home.path().join(format!("history-{fail_on_flush}.tsv"));
            let report = capture.with_extension("json");
            let lost = |options: &[&str]| {
                let mut errors = Vec::new();
                let code = run(
                    args(options),
                    &mut FailingReader,
                    &mut FailingWriter { fail_on_flush },
                    &mut errors,
                );
                assert_eq!(code, 5);
                assert!(String::from_utf8(errors)
                    .unwrap()
                    .contains("ficheiro guardado"));
            };
            lost(&[
                "capture-recovery-history",
                "1",
                "--output",
                capture.to_str().unwrap(),
                path.to_str().unwrap(),
                areas.to_str().unwrap(),
                "begin",
            ]);
            assert_eq!(read_history_file(&capture).unwrap(), expected.as_bytes());
            lost(&[
                "check-tracked-history",
                "1",
                "--input",
                capture.to_str().unwrap(),
                "--output",
                report.to_str().unwrap(),
            ]);
            assert!(fs::read_to_string(&report)
                .unwrap()
                .contains(r#""outcome":"baseline""#));
            assert_eq!(fs::read(&path).unwrap(), before);
        }
        home.finish().unwrap();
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
    fn diagnostic_failure_is_a_transport_failure() {
        for fail_on_flush in [false, true] {
            let mut output = Vec::new();
            let code = run(
                args(&["check-reference"]),
                &mut io::empty(),
                &mut output,
                &mut FailingWriter { fail_on_flush },
            );
            assert_eq!(code, 1);
            assert!(output.is_empty());

            // Uma entrada inválida conserva o código 2 apenas se o diagnóstico for entregue.
            let mut errors = Vec::new();
            assert_eq!(
                run(
                    args(&["check-reference"]),
                    &mut io::empty(),
                    &mut output,
                    &mut errors,
                ),
                2
            );
            assert!(!errors.is_empty());
            assert!(output.is_empty());
        }
    }

    #[test]
    fn reopening_reports_transport_failure_even_when_inputs_are_incompatible() {
        let command = ["check-queue-recovery", "1"];
        let valid = b"biolab-queue\t1\n---\nbiolab-queue\t1\n";
        let mismatch = b"biolab-queue\t1\n---\nbiolab-queue\t1\n1\ta\tx\tqueued\t0\n";
        let mut output = Vec::new();
        assert_eq!(
            run(
                args(&command),
                &mut PrefixThenFailure { prefix: valid },
                &mut output,
                &mut Vec::new(),
            ),
            1
        );
        assert!(output.is_empty());
        for fail_on_flush in [false, true] {
            assert_eq!(
                run(
                    args(&command),
                    &mut &valid[..],
                    &mut FailingWriter { fail_on_flush },
                    &mut Vec::new(),
                ),
                1
            );
            assert_eq!(
                run(
                    args(&command),
                    &mut &mismatch[..],
                    &mut output,
                    &mut FailingWriter { fail_on_flush },
                ),
                1
            );
            assert!(output.is_empty());
        }
    }

    #[test]
    fn queue_transport_failures_never_report_success() {
        let queue = format!("{}\n1\tfixture\tx\tqueued\t0\n", queue::HEADER);
        let mut output = Vec::new();
        let mut errors = Vec::new();
        assert_eq!(
            run(
                args(&["describe-queue", "1"]),
                &mut PrefixThenFailure {
                    prefix: queue.as_bytes(),
                },
                &mut output,
                &mut errors,
            ),
            1
        );
        assert!(output.is_empty());
        assert!(!errors.is_empty());
        for fail_on_flush in [false, true] {
            let mut errors = Vec::new();
            assert_eq!(
                run(
                    args(&["describe-queue", "1"]),
                    &mut queue.as_bytes(),
                    &mut FailingWriter { fail_on_flush },
                    &mut errors,
                ),
                1
            );
            assert!(!errors.is_empty());
        }
    }

    #[test]
    fn exact_json_for_all_change_states() {
        let other = "b".repeat(64);
        let previous = format!("removed\t{DIGEST}\nchanged\t{DIGEST}\nunchanged\t{DIGEST}\n");
        let current = format!("unchanged\t{DIGEST}\nadded\t{other}\nchanged\t{other}\n");
        let input = format!("{previous}---\n{current}");
        let manifest = format!(
            r#"{{"schema_version":1,"format_valid":true,"reference_count":3,"references":[{{"identifier":"unchanged","sha256":"{DIGEST}"}},{{"identifier":"added","sha256":"{other}"}},{{"identifier":"changed","sha256":"{other}"}}],"content_verified":false,"review_verified":false}}"#
        );
        let comparison = format!(
            r#"{{"schema_version":1,"format_valid":true,"added":1,"removed":1,"changed":1,"unchanged":1,"entries":[{{"identifier":"added","state":"added","previous_sha256":null,"current_sha256":"{other}"}},{{"identifier":"changed","state":"changed","previous_sha256":"{DIGEST}","current_sha256":"{other}"}},{{"identifier":"removed","state":"removed","previous_sha256":"{DIGEST}","current_sha256":null}},{{"identifier":"unchanged","state":"unchanged","previous_sha256":"{DIGEST}","current_sha256":"{DIGEST}"}}],"content_verified":false,"review_verified":false}}"#
        );
        let pair =
            format!(r#"{{"schema_version":1,"references":{manifest},"comparison":{comparison}}}"#);
        for (command, source, expected) in [
            ("describe-manifest", current.as_str(), manifest),
            ("describe-comparison", input.as_str(), comparison),
            ("describe-pair", input.as_str(), pair),
        ] {
            let actual = response(args(&[command, "1"]), &mut source.as_bytes()).unwrap();
            assert_eq!(actual.message(), expected);
        }
    }

    #[test]
    fn exact_json_at_maximum_union_preserves_input_order_and_canonical_order() {
        let current_ids: Vec<_> = (0..256).rev().map(|i| format!("new-{i:060}")).collect();
        let previous_ids: Vec<_> = (0..256).map(|i| format!("old-{i:060}")).collect();
        let current: String = current_ids
            .iter()
            .map(|id| format!("{id}\t{DIGEST}\n"))
            .collect();
        let previous: String = previous_ids
            .iter()
            .map(|id| format!("{id}\t{DIGEST}\n"))
            .collect();
        let input = format!("{previous}---\n{current}");
        let reference_rows = current_ids
            .iter()
            .map(|id| format!(r#"{{"identifier":"{id}","sha256":"{DIGEST}"}}"#))
            .collect::<Vec<_>>()
            .join(",");
        let manifest = format!(
            r#"{{"schema_version":1,"format_valid":true,"reference_count":256,"references":[{reference_rows}],"content_verified":false,"review_verified":false}}"#
        );
        // Construir a expectativa independentemente da ordenação do produtor.
        let changes = current_ids
            .iter()
            .rev()
            .map(|id| {
                format!(
                    r#"{{"identifier":"{id}","state":"added","previous_sha256":null,"current_sha256":"{DIGEST}"}}"#
                )
            })
            .chain(previous_ids.iter().map(|id| {
                format!(
                    r#"{{"identifier":"{id}","state":"removed","previous_sha256":"{DIGEST}","current_sha256":null}}"#
                )
            }))
            .collect::<Vec<_>>()
            .join(",");
        let comparison = format!(
            r#"{{"schema_version":1,"format_valid":true,"added":256,"removed":256,"changed":0,"unchanged":0,"entries":[{changes}],"content_verified":false,"review_verified":false}}"#
        );
        let pair =
            format!(r#"{{"schema_version":1,"references":{manifest},"comparison":{comparison}}}"#);
        for (command, source, expected) in [
            ("describe-manifest", current.as_str(), manifest),
            ("describe-comparison", input.as_str(), comparison),
            ("describe-pair", input.as_str(), pair),
        ] {
            let actual = response(args(&[command, "1"]), &mut source.as_bytes()).unwrap();
            assert_eq!(actual.message(), expected);
        }
    }

    #[test]
    fn adapter_transport_failures_never_report_success() {
        let descriptor = include_str!("../tests/fixtures/adapter-descriptor-v1.tsv");
        for command in ["check-adapter", "describe-adapter"] {
            // Um descritor integralmente válido não substitui EOF confirmado.
            let mut output = Vec::new();
            let mut errors = Vec::new();
            let code = run(
                args(&[command, "1"]),
                &mut PrefixThenFailure {
                    prefix: descriptor.as_bytes(),
                },
                &mut output,
                &mut errors,
            );
            assert_eq!(code, 1);
            assert!(output.is_empty());
            assert!(!errors.is_empty());
            for fail_on_flush in [false, true] {
                let mut errors = Vec::new();
                let code = run(
                    args(&[command, "1"]),
                    &mut descriptor.as_bytes(),
                    &mut FailingWriter { fail_on_flush },
                    &mut errors,
                );
                assert_eq!(code, 1);
                assert!(!errors.is_empty());
            }
        }
    }

    #[test]
    fn exchange_log_transport_failures_and_version_precedence() {
        let descriptor = include_bytes!("../tests/fixtures/adapter-descriptor-v1.tsv");
        let request = b"contract\t1\nrequest_id\t1\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\noperation\tfixture-echo\npayload_bytes\t0\n---\n";
        let reply = b"contract\t1\nrequest_id\t1\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\noperation\tfixture-echo\nstatus\tok\npayload_bytes\t0\n---\n";
        let mut input = format!(
            "biolab-exchange-log\t1\ndescriptor_bytes\t{}\npair_count\t1\n",
            descriptor.len()
        )
        .into_bytes();
        input.extend_from_slice(descriptor);
        write!(
            input,
            "request_bytes\t{}\nresponse_bytes\t{}\n",
            request.len(),
            reply.len()
        )
        .unwrap();
        input.extend_from_slice(request);
        input.extend_from_slice(reply);
        assert!(exchange_log::check_log("1", &input).is_ok());

        let mut output = Vec::new();
        let mut errors = Vec::new();
        assert_eq!(
            run(
                args(&["check-exchange-log", "2"]),
                &mut FailingReader,
                &mut output,
                &mut errors
            ),
            2
        );
        assert!(output.is_empty());

        for prefix in [input.as_slice(), &input[..input.len() - 1]] {
            let mut output = Vec::new();
            let mut errors = Vec::new();
            assert_eq!(
                run(
                    args(&["check-exchange-log", "1"]),
                    &mut PrefixThenFailure { prefix },
                    &mut output,
                    &mut errors
                ),
                1
            );
            assert!(output.is_empty());
        }
        for fail_on_flush in [false, true] {
            let mut errors = Vec::new();
            assert_eq!(
                run(
                    args(&["check-exchange-log", "1"]),
                    &mut input.as_slice(),
                    &mut FailingWriter { fail_on_flush },
                    &mut errors
                ),
                1
            );
            assert!(!errors.is_empty());
        }
    }

    #[test]
    fn bounded_read_leaves_excess_unconsumed() {
        let data = [b'x'; 32];
        let mut input = data.as_slice();
        assert_eq!(read_bounded(&mut input, 8).unwrap().len(), 9);
        assert_eq!(input.len(), 23);
    }
}
