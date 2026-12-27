//! Serialização privada. Só chamar com descritores e mensagens validados
//! pelos parsers do núcleo, ou com a simulação fixa do exemplo.
use biolab_core::{adapter::AdapterDescriptor, exchange_log, queue};
use std::fmt::Write as _;

pub(crate) fn append_adapter_json(output: &mut String, descriptor: &AdapterDescriptor) {
    // Todos os campos derivam dos tipos validados (ASCII canónico, sem escapes).
    // Os indicadores negativos são fixos: a descrição não verifica o artefacto,
    // não reserva recursos nem autoriza execução.
    let requirements = descriptor.requirements;
    write!(
        output,
        r#"{{"schema_version":1,"format_valid":true,"adapter_id":"{}","adapter_version":"{}","backend":"{}","requirements":{{"cpu_threads":{},"memory_mib":{},"vram_mib":{},"disk_mib":{},"timeout_s":{}}},"network":"none","artifact_sha256":"{}","artifact_verified":false,"resources_reserved":false,"execution_authorized":false,"review_verified":false}}"#,
        descriptor.adapter_id,
        descriptor.adapter_version,
        descriptor.backend.as_str(),
        requirements.cpu_threads,
        requirements.memory_mib,
        requirements.vram_mib,
        requirements.disk_mib,
        requirements.timeout_s,
        descriptor.artifact_sha256
    )
    .expect("formatar numa String não falha");
}

pub(crate) fn exchange_summary_json(summary: exchange_log::LogSummary) -> String {
    format!(
        r#"{{"schema_version":1,"format_valid":true,"pair_count":{},"ok":{},"rejected":{},"request_payload_bytes":{},"response_payload_bytes":{},"transport_verified":false,"artifact_verified":false,"execution_authorized":false,"review_verified":false}}"#,
        summary.pairs,
        summary.ok,
        summary.rejected,
        summary.request_payload_bytes,
        summary.response_payload_bytes
    )
}

pub(crate) fn exchange_description_json(log: exchange_log::LogDescription) -> String {
    let mut output = String::from(r#"{"schema_version":1,"descriptor":"#);
    append_adapter_json(&mut output, &log.descriptor);
    output.push_str(r#","summary":"#);
    output.push_str(&exchange_summary_json(log.summary));
    output.push_str(r#","pairs":["#);
    for (index, pair) in log.pairs.iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        write!(
            output,
            r#"{{"request_id":{},"operation":"{}","status":"{}","request_payload_bytes":{},"response_payload_bytes":{}}}"#,
            pair.request_id, pair.operation, pair.status.as_str(),
            pair.request_payload_bytes, pair.response_payload_bytes
        ).expect("formatar numa String não falha");
    }
    output.push_str("]}");
    output
}

pub(crate) fn fixture_log_json(log: queue::fixture::FixtureLog, simulated: bool) -> String {
    let origin = if simulated {
        "local_simulation"
    } else {
        "saved_log"
    };
    let mut output = format!(
        r#"{{"schema_version":1,"scope":"declared_fixture_attempts","source":"{origin}","exchange":"#
    );
    output.push_str(&exchange_description_json(log.exchange));
    output.push_str(r#","attempts":["#);
    for (index, row) in log.attempts.iter().enumerate() {
        if index != 0 {
            output.push(',');
        }
        write!(
            output,
            r#"{{"request_id":{},"job_id":{},"attempt":{},"state":"{}","area_registered":{}}}"#,
            row.request_id,
            row.id.job_id,
            row.id.attempt,
            row.state.as_str(),
            row.area_registered
        )
        .expect("formatar numa String não falha");
    }
    output.push_str(r#"],"original_verified":false,"native_exit_verified":false,"ownership_verified":false,"cleanup_authorized":false,"execution_authorized":false}"#);
    output
}
