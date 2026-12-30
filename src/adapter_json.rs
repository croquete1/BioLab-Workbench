//! O chamador só fornece descritores já validados pelo núcleo.
use super::AdapterDescriptor;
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
