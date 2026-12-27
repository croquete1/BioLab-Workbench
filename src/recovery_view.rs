//! Relatório autónomo. Só recebe fotografias validadas e nunca interpola
//! caminhos livres, chaves, identificadores de adaptadores ou conteúdo das áreas.
mod comparison;
mod history;
mod inspection;
pub mod terminal;
pub use comparison::comparison_html;
pub use history::history_html;
pub use inspection::inspection_html;

use crate::queue::{
    AreaReview, AreaStatus, ChangeReview, RecoveryReport, ReopeningSummary, State, TrackedSnapshot,
};
use crate::workspace::WorkspaceError;
use std::fmt::Write as _;
use std::path::Path;

pub const MAX_HTML_BYTES: usize = 8 * 1024 * 1024;
const STYLE: &str = include_str!("recovery_view/style.css");
const HEAD: &str = r#"<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-Iy0WdONJJ2HODE1jixFehJwNjFxnwpyDpPRQz7AHzWM='">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>"#;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Source {
    Local,
    Synthetic,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Group {
    Selected,
    Attention,
    Unassigned,
    Matching,
}

const GROUPS: [Group; 4] = [
    Group::Selected,
    Group::Attention,
    Group::Unassigned,
    Group::Matching,
];

impl Group {
    fn of(area: &AreaReview, review: Option<&ChangeReview>) -> Self {
        if area
            .attempt
            .as_ref()
            .is_some_and(|job| review.is_some_and(|r| r.includes(job.job_id)))
        {
            return Self::Selected;
        }
        match area.status {
            AreaStatus::MetadataMatchUnverified => Self::Matching,
            AreaStatus::Unassigned => Self::Unassigned,
            _ => Self::Attention,
        }
    }

    fn id(self) -> &'static str {
        match self {
            Self::Selected => "alteracoes",
            Self::Attention => "divergencias",
            Self::Unassigned => "sem-associacao",
            Self::Matching => "coincidencias",
        }
    }

    fn label(self) -> &'static str {
        match self {
            Self::Selected => "Alterações propostas",
            Self::Attention => "Áreas a conferir",
            Self::Unassigned => "Sem associação",
            Self::Matching => "Metadados coincidentes",
        }
    }

    fn note(self) -> &'static str {
        match self {
            Self::Selected => "Confira cada tentativa e a passagem de estado proposta. As áreas permanecem registadas, mesmo quando a pasta não foi localizada.",
            Self::Attention => "Confira a raiz e os registos originais. A ausência de uma pasta não comprova a sua remoção.",
            Self::Unassigned => "Estes nomes seguem o formato esperado, mas não constam da fila. Podem pertencer a outro trabalho.",
            Self::Matching => "A pasta e o marcador têm os metadados esperados. O conteúdo, a posse e o estado dos processos continuam por verificar.",
        }
    }
}

fn observation(status: AreaStatus) -> &'static str {
    match status {
        AreaStatus::MetadataMatchUnverified => "Posse por verificar",
        AreaStatus::AreaNotSeen => "Pasta não localizada",
        AreaStatus::MetadataChanged => "Metadados alterados",
        AreaStatus::MarkerMissing => "Marcador em falta",
        AreaStatus::UnsafeOrChanged => "Entrada insegura ou alterada",
        AreaStatus::Unobservable => "Leitura inconclusiva",
        AreaStatus::Unassigned => "Sem associação",
    }
}

fn state(state: State) -> &'static str {
    match state {
        State::Queued => "Em espera",
        State::Running => "Em curso",
        State::Succeeded => "Concluída",
        State::Failed => "Falhada",
        State::Cancelled => "Cancelada",
        State::Interrupted => "Interrompida",
    }
}

/// A conferência de todas as áreas termina antes de produzir o primeiro byte.
pub fn html(
    snapshot: &TrackedSnapshot,
    root: &Path,
    source: Source,
) -> Result<String, WorkspaceError> {
    let report = snapshot.inspect_areas(root)?;
    render(&report, snapshot.reopening(), source, None)
}

/// O documento não contém uma ordem para aplicar as alterações.
pub fn change_html(review: &ChangeReview, source: Source) -> Result<String, WorkspaceError> {
    render(review.report(), None, source, Some(review))
}

fn start(source: Source, title: &'static str) -> String {
    let mut out = String::from(HEAD);
    out.push_str(title);
    out.push_str(" · BioLab Workbench</title><style>");
    out.push_str(STYLE.trim().replace("\r\n", "\n").as_str());
    out.push_str(r#"</style></head><body>
<header><div class="bar"><span class="brand">BioLab Workbench</span><small>Só de leitura</small></div></header>
<main id="inicio" tabindex="-1">
<div class="meta"><span class="eyebrow">Diagnóstico local</span>"#);
    if source == Source::Synthetic {
        out.push_str(r#"<span class="source">Demonstração sintética</span>"#);
    }
    out
}

fn render(
    report: &RecoveryReport,
    reopening: Option<ReopeningSummary>,
    source: Source,
    review: Option<&ChangeReview>,
) -> Result<String, WorkspaceError> {
    let mut out = start(source, "Recuperação da fila");
    let title = match review.map(ChangeReview::destination) {
        Some(State::Cancelled) => "Rever cancelamentos",
        Some(State::Interrupted) => "Rever interrupções",
        _ => "Recuperação da fila",
    };
    write!(out, "</div><h1>{title}</h1>").expect("formatação de texto");
    overview(&mut out, report, reopening, review.is_some());
    let groups = GROUPS
        .into_iter()
        .filter(|&group| group != Group::Selected || review.is_some())
        .map(|group| {
            let count = report
                .areas
                .iter()
                .filter(|a| Group::of(a, review) == group)
                .count();
            (group, count)
        })
        .collect::<Vec<_>>();
    if review.is_some() {
        out.push_str(r#"<nav class="plan" aria-label="Ir para um grupo de áreas">"#);
    } else {
        out.push_str(r#"<nav aria-label="Ir para um grupo de áreas">"#);
    }
    for &(group, count) in &groups {
        let label = group.label();
        if count == 0 {
            write!(
                out,
                r#"<div class="empty"><b>0</b><span>{label}</span></div>"#
            )
        } else {
            let class = if group == Group::Attention {
                "alert"
            } else {
                ""
            };
            write!(
                out,
                r##"<a class="{class}" href="#{}"><b>{count}</b><span>{label}</span></a>"##,
                group.id()
            )
        }
        .expect("formatação de texto");
    }
    out.push_str(r#"</nav><p class="notice"><b>Preserve as áreas.</b> Esta leitura não autoriza retomar tarefas, eliminar ficheiros ou executar processos.</p>"#);
    if report.areas.is_empty() {
        out.push_str(r#"<p class="status">Não há áreas registadas nem candidatos identificados nesta leitura.</p>"#);
    }
    for (group, count) in groups {
        if count != 0 {
            section(&mut out, report, group, count, review);
        }
    }
    out.push_str("</main><footer>");
    if report.unclassified_entries != 0 {
        write!(
            out,
            "<p>Nomes omitidos por estarem fora do formato esperado <b>· {}</b></p>",
            report.unclassified_entries
        )
        .expect("formatação de texto");
    }
    finish(out)
}

fn finish(mut out: String) -> Result<String, WorkspaceError> {
    out.push_str("<p>Fotografia local sem atualização automática. A origem e a ordem das capturas não foram autenticadas. Conserve este relatório em privado.</p></footer></body></html>");
    if out.len() + 1 > MAX_HTML_BYTES {
        return Err(WorkspaceError::QuotaExceeded);
    }
    Ok(out)
}

fn overview(
    out: &mut String,
    report: &RecoveryReport,
    reopening: Option<ReopeningSummary>,
    preview: bool,
) {
    write!(out,r#"<p class="lead">Tarefas na fila <b>{}</b> · Em curso <b>{}</b> · Interrompidas <b>{}</b> · Com estado final e área pendente <b>{}</b></p>"#,
        report.job_count,report.running,report.interrupted,report.pending_terminal).expect("formatação de texto");
    if preview {
        out.push_str(r#"<p class="status">Pré-visualização sem gravação. As tentativas selecionadas aparecem apenas no primeiro grupo. Os restantes grupos ficam sem alterações.</p>"#);
    } else if let Some(summary) = reopening {
        out.push_str(r#"<p class="status">As fotografias coincidem com a reabertura prevista. "#);
        match summary.running_to_interrupted {
            0 => out.push_str("Nenhuma tarefa mudou de estado."),
            1 => out.push_str("Uma tarefa passou a interrompida."),
            n => write!(out, "<b>{n}</b> tarefas passaram a interrompidas.")
                .expect("formatação de texto"),
        }
        out.push_str("</p>");
    } else {
        out.push_str(
            r#"<p class="status">Uma fotografia da fila. A reabertura não foi comparada.</p>"#,
        );
    }
}

fn section(
    out: &mut String,
    report: &RecoveryReport,
    group: Group,
    count: usize,
    review: Option<&ChangeReview>,
) {
    let id = group.id();
    let label = group.label();
    write!(out,r##"<section id="{id}" aria-labelledby="titulo-{id}" tabindex="-1">
<div class="heading"><h2 id="titulo-{id}">{label} <span>{count}</span></h2><a href="#inicio">Voltar ao resumo</a></div>
<p>{}</p><ul role="list">"##,group.note()).expect("formatação de texto");
    for area in report
        .areas
        .iter()
        .filter(|a| Group::of(a, review) == group)
    {
        // Os nomes só podem chegar da gramática ASCII do inventário e do TSV.
        // São inseridos exclusivamente no texto de code, nunca num atributo.
        if let Some(info) = &area.attempt {
            let class = if !matches!(area.status, AreaStatus::MetadataMatchUnverified) {
                "alert"
            } else {
                ""
            };
            write!(
                out,
                "<li><div><b>Tarefa {}</b><span>{}",
                info.job_id,
                state(info.state)
            )
            .expect("formatação de texto");
            if let Some(change) = review.filter(|_| group == Group::Selected) {
                write!(out, " → {}", state(change.destination())).expect("formatação de texto");
            }
            write!(
                out,
                r#" · Tentativa {}</span></div><strong class="{}">{}</strong><code>{}</code></li>"#,
                info.attempt,
                class,
                observation(area.status),
                area.name
            )
            .expect("formatação de texto");
        } else {
            write!(out, r#"<li class="free"><code>{}</code></li>"#, area.name)
                .expect("formatação de texto");
        }
    }
    out.push_str("</ul></section>");
}
