//! Relatório sem identificadores de armazenamento, chaves ou nomes das áreas.
use super::{finish, observation, start, state, Source};
use crate::queue::history::{AreaObservation, AttemptHistory, RecoveryHistory, StepSummary};
use crate::queue::{AreaStatus, State};
use crate::workspace::WorkspaceError;
use std::fmt::Write as _;

const TITLE: &str = "Histórico de recuperação";

fn flagged(row: &AttemptHistory) -> bool {
    match row.observation {
        Some(AreaObservation::FormerNameSeen) => true,
        Some(AreaObservation::Pending(status)) => status != AreaStatus::MetadataMatchUnverified,
        _ => false,
    }
}

pub(super) fn count_link(out: &mut String, id: &str, label: &str, count: usize) {
    if count == 0 {
        write!(
            out,
            r#"<div class="empty"><b>0</b><span>{label}</span></div>"#
        )
    } else {
        write!(
            out,
            r##"<a href="#{id}"><b>{count}</b><span>{label}</span></a>"##
        )
    }
    .expect("texto em memória");
}

pub(super) fn section(out: &mut String, id: &str, title: &str, count: usize) {
    write!(
        out,
        r##"<section id="{id}" aria-labelledby="titulo-{id}" tabindex="-1">
<div class="heading"><h2 id="titulo-{id}">{title} <span>{count}</span></h2>
<a href="#inicio">Voltar ao resumo</a></div>"##
    )
    .expect("texto em memória");
}

fn steps(out: &mut String, summaries: &[StepSummary]) {
    if summaries.is_empty() {
        return;
    }
    section(out, "passos", "Passos conferidos", summaries.len());
    out.push_str(r#"<p>Cada passo compara a fila completa com a alteração indicada.</p><ol>"#);
    for (i, step) in summaries.iter().enumerate() {
        let (action, outcome) = if step.interrupted > 0 {
            (
                "Interrupção",
                if step.interrupted == 1 {
                    "<b>1</b> tarefa interrompida".to_owned()
                } else {
                    format!("<b>{}</b> tarefas interrompidas", step.interrupted)
                },
            )
        } else if step.cancelled > 0 {
            (
                "Cancelamento",
                if step.cancelled == 1 {
                    "<b>1</b> tarefa cancelada".to_owned()
                } else {
                    format!("<b>{}</b> tarefas canceladas", step.cancelled)
                },
            )
        } else {
            (
                "Reconciliação",
                format!(
                    "De volta à fila <b>{}</b> · Tarefas terminadas sem área pendente <b>{}</b>",
                    step.requeued, step.terminal_released
                ),
            )
        };
        write!(out, r#"<li><div><span class="index">{}</span><b>{action}</b></div><div>{outcome}</div><span>Áreas pendentes <b>{}</b></span></li>"#,
            i + 1, step.remaining_areas).expect("texto em memória");
    }
    out.push_str("</ol></section>");
}

fn attempt(out: &mut String, row: &AttemptHistory) {
    let class = if flagged(row) { "flag" } else { "" };
    let note = match row.observation {
        None => "Sem observação local",
        Some(AreaObservation::Pending(status)) => observation(status),
        Some(AreaObservation::FormerNameSeen) => "Nome antigo presente",
        Some(AreaObservation::FormerNameNotSeen) => "Nome antigo não observado",
    };
    write!(out, r#"<li class="{class}"><div><b>Tarefa {}</b><span>Tentativa {} · {}</span></div><div class="events">{}"#,
        row.job_id, row.attempt, state(row.current), state(row.initial)).expect("texto em memória");
    let last = row.released_at.map(|n| {
        (
            n,
            if row.current == State::Queued {
                "Em espera"
            } else {
                "Associação retirada"
            },
        )
    });
    for (step, label) in [
        row.interrupted_at.map(|n| (n, "Interrompida")),
        row.cancelled_at.map(|n| (n, "Cancelada")),
        last,
    ]
    .into_iter()
    .flatten()
    {
        write!(out, " → {label} <small>(passo {step})</small>").expect("texto em memória");
    }
    write!(out, "</div><strong>{note}</strong></li>").expect("texto em memória");
}

fn group(out: &mut String, history: &RecoveryHistory, pending: bool) {
    let (id, label, note) = if pending {
        (
            "pendentes",
            "Áreas pendentes",
            "A associação continua na fila, mesmo quando a tarefa já terminou. Preserve as saídas.",
        )
    } else {
        ("retiradas", "Associações retiradas",
         "A fila deixou de referir estas áreas. A ausência do nome não prova a eliminação dos ficheiros.")
    };
    let selected = || {
        history
            .attempts()
            .iter()
            .filter(|row| row.released_at.is_none() == pending)
    };
    let count = selected().count();
    if count == 0 {
        return;
    }
    let alerts = selected().filter(|row| flagged(row)).count();
    section(out, id, label, count);
    write!(out, "<p>{note}</p>").expect("texto em memória");
    if alerts != 0 && alerts < count {
        write!(out, r#"<input type="checkbox" class="only" id="filtro-{id}" aria-controls="lista-{id}"><label for="filtro-{id}">Mostrar só os casos a conferir ({alerts})</label>"#)
            .expect("texto em memória");
    }
    write!(out, r#"<ul id="lista-{id}" role="list">"#).expect("texto em memória");
    for row in selected() {
        attempt(out, row);
    }
    out.push_str("</ul></section>");
}

/// Sem leitura adicional da fila. A inspeção opcional fica ligada à mesma
/// fotografia usada em todas as contagens e linhas.
pub fn history_html(history: &RecoveryHistory, source: Source) -> Result<String, WorkspaceError> {
    let mut out = start(source, TITLE);
    write!(
        out,
        r#"</div><div class="history"><h1>{TITLE}</h1>
<p class="lead">Tarefas na fila <b>{}</b> · Áreas na primeira fotografia <b>{}</b></p>"#,
        history.job_count(),
        history.attempts().len()
    )
    .expect("texto em memória");
    if history.steps().is_empty() {
        out.push_str(r#"<p class="status">Apenas a fotografia inicial. Ainda não há alterações para conferir.</p>"#);
    }
    if history.local().is_some() {
        out.push_str(r#"<p class="status">A última fotografia coincide com a fila lida durante a inspeção local.</p>"#);
    } else {
        out.push_str(r#"<p class="status">Só foram lidas as fotografias. A fila atual e as pastas não foram consultadas.</p>"#);
    }
    out.push_str(r#"<nav aria-label="Ir para uma secção do histórico">"#);
    for (id, label, count) in [
        ("passos", "Passos conferidos", history.steps().len()),
        ("pendentes", "Áreas pendentes", history.pending()),
        (
            "retiradas",
            "Associações retiradas",
            history.attempts().len() - history.pending(),
        ),
    ] {
        count_link(&mut out, id, label, count);
    }
    out.push_str("</nav>");
    if let Some(local) = history.local() {
        if local.attention + local.former_names_seen > 0 {
            write!(out, r#"<p class="notice warning"><b>Confira os registos originais.</b> Áreas com divergências ou leitura inconclusiva <b>{}</b> · Nomes antigos presentes <b>{}</b>. O nome não identifica o proprietário.</p>"#,
                  local.attention, local.former_names_seen).expect("texto em memória");
        }
        write!(out, r#"<p class="status">Metadados coincidentes <b>{}</b> · Outros candidatos sem associação <b>{}</b> · Entradas fora da convenção <b>{}</b></p>"#,
               local.matching, local.other_unassigned, local.unclassified_entries).expect("texto em memória");
    }
    steps(&mut out, history.steps());
    group(&mut out, history, true);
    group(&mut out, history, false);
    out.push_str("</div></main><footer><p class=\"notice\">A conferência não comprova a posse das áreas ou a saída de processos. Não autoriza retomar tarefas, executar processos ou apagar ficheiros.</p>");
    finish(out)
}
