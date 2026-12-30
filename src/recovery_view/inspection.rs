//! Uma classificação da fila e, em separado, o que foi possível observar na raiz.
use super::{
    comparison::{explanation, fields, positions},
    finish,
    history::{count_link, section},
    observation, start, Source,
};
use crate::queue::history::{InspectedJob, PreviousName, RecoveryInspection};
use crate::workspace::WorkspaceError;
use std::fmt::Write as _;

const TITLE: &str = "Fila e áreas pendentes";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Group {
    Attention,
    Changed,
    Matching,
}

const GROUPS: [(Group, &str, &str, &str); 3] = [
    (Group::Attention, "conferir", "Áreas a conferir", "Verifique estas tarefas primeiro. Um nome antigo pode identificar uma pasta diferente."),
    (Group::Changed, "alteradas", "Outras alterações na fila", "Estas tarefas mudaram sem outro alerta na leitura das áreas."),
    (Group::Matching, "coincidentes", "Metadados coincidentes", "Estas tarefas mantêm a associação e o estado. A leitura dos metadados não comprova a posse ou a integridade dos ficheiros."),
];

fn group(job: &InspectedJob) -> Group {
    if job.needs_attention() {
        Group::Attention
    } else if !job.record.fields.is_empty() {
        Group::Changed
    } else {
        Group::Matching
    }
}

fn row(out: &mut String, job: &InspectedJob) {
    let class = if job.needs_attention() { "flag" } else { "" };
    write!(
        out,
        r#"<li class="{class}"><div><b>Tarefa {}</b>"#,
        job.record.job_id
    )
    .expect("texto em memória");
    if !job.record.fields.is_empty() {
        out.push_str("<span>");
        fields(out, &job.record);
        out.push_str("</span>");
    }
    out.push_str(r#"</div><div class="events">"#);
    positions(out, &job.record);
    out.push_str("</div><strong>");
    if let Some(area) = job.area {
        out.push_str(observation(area));
        if job.previous_name.is_some() {
            out.push_str("<br>");
        }
    }
    match job.previous_name {
        Some(PreviousName::Unassigned) => out.push_str("Nome anterior sem associação"),
        Some(PreviousName::Reassigned(id)) => write!(
            out,
            "Nome anterior atribuído à tarefa {} · tentativa {}",
            id.job_id, id.attempt
        )
        .expect("texto em memória"),
        None if job.area.is_none() => out.push_str("Sem associação atual"),
        None => (),
    }
    out.push_str("</strong></li>");
}

/// Cada tarefa aparece uma vez. Uma divergência de área ganha prioridade
/// mesmo que o registo da tarefa tenha mudado na mesma observação.
pub fn inspection_html(
    report: &RecoveryInspection,
    source: Source,
) -> Result<String, WorkspaceError> {
    let queue = &report.comparison;
    let local = report.local;
    let mut out = start(source, TITLE);
    write!(out, r#"</div><div class="history"><h1>{TITLE}</h1>
<p class="lead">{}</p>
<p class="status">Alterações na fila <b>{}</b> · Áreas pendentes <b>{}</b> · Tarefas na fila <b>{}</b></p>"#,
        explanation(queue.kind), queue.changes.len(), queue.after_areas, queue.after_jobs)
        .expect("texto em memória");
    let groups = GROUPS.map(|(kind, id, label, note)| {
        let count = report.jobs.iter().filter(|row| group(row) == kind).count();
        (kind, id, label, note, count)
    });
    out.push_str(r#"<nav aria-label="Ir para um grupo de tarefas">"#);
    for (_, id, title, _, count) in groups {
        count_link(&mut out, id, title, count);
    }
    out.push_str("</nav>");
    let warning = report.jobs.iter().any(InspectedJob::needs_attention)
        || local.other_unassigned > 0
        || local.unclassified_entries > 0;
    let class = if warning { "notice warning" } else { "notice" };
    write!(out, r#"<p class="{class}">Áreas divergentes ou inconclusivas <b>{}</b> · Nomes anteriores sem associação <b>{}</b> · Nomes reatribuídos <b>{}</b></p>
<p class="status">Outros candidatos sem associação <b>{}</b> · Entradas fora da convenção <b>{}</b></p>"#,
        local.attention, local.former_names_seen, report.reassigned_names,
        local.other_unassigned, local.unclassified_entries).expect("texto em memória");
    for (kind, id, label, note, count) in groups {
        if count == 0 {
            continue;
        }
        section(&mut out, id, label, count);
        write!(out, r#"<p>{note}</p><ul role="list">"#).expect("texto em memória");
        for job in report.jobs.iter().filter(|job| group(job) == kind) {
            row(&mut out, job);
        }
        out.push_str("</ul></section>");
    }
    out.push_str(r#"</div></main><footer><p class="notice">A comparação descreve os registos da fila. A inspeção das áreas refere-se apenas à leitura atual. Preserve as áreas e as capturas. Este relatório não comprova a saída dos processos nem autoriza a repetição de decisões ou a eliminação de ficheiros.</p>"#);
    finish(out)
}
