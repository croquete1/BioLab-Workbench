//! Relatório sem comandos, chaves ou caminhos. Os rótulos provêm de
//! variantes fechadas e os identificadores interpolados são numéricos.
use super::{
    finish,
    history::{count_link, section},
    start, state, Source,
};
use crate::queue::{
    history::{ComparisonKind, HistoryChange, HistoryComparison, JobPosition},
    ChangedField,
};
use crate::workspace::WorkspaceError;
use std::fmt::Write as _;

const TITLE: &str = "O que mudou na fila";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Group {
    State,
    Removed,
    Other,
}

const GROUPS: [(Group, &str, &str); 3] = [
    (Group::State, "estados", "Estado alterado"),
    (Group::Removed, "associacoes", "Só mudou a associação"),
    (Group::Other, "outras", "Outras diferenças"),
];

fn group(change: &HistoryChange) -> Group {
    use ChangedField::*;
    match change.fields.as_slice() {
        [State] | [State, AreaMissing] => Group::State,
        [AreaMissing] => Group::Removed,
        _ => Group::Other,
    }
}

pub(super) fn explanation(kind: ComparisonKind) -> &'static str {
    use ComparisonKind::*;
    match kind {
        Unchanged => "A identidade do documento e todos os registos coincidem.",
        SameContentsNewIdentity => "Os registos coincidem, mas a identidade do documento mudou. Confira a origem do ficheiro.",
        SameIdentityNewContents => "O conteúdo mudou e o identificador do ficheiro é o mesmo. Confira as duas fontes antes de continuar.",
        CompatibleInterruption => "As diferenças são compatíveis com a interrupção de todas as tarefas em curso.",
        CompatibleCancellation => "As diferenças são compatíveis com um cancelamento de tarefas interrompidas.",
        CompatibleReconciliation => "As diferenças são compatíveis com uma reconciliação de áreas.",
        OtherChanges => "Um único passo de recuperação não explica todas as diferenças. Preserve os dois documentos para revisão.",
    }
}

fn label(field: ChangedField) -> &'static str {
    use ChangedField::*;
    match field {
        Missing => "Tarefa ausente",
        Added => "Tarefa nova",
        Key => "Chave",
        Adapter => "Adaptador",
        State => "Estado",
        Attempt => "Tentativa",
        AreaAdded => "Associação nova",
        AreaMissing => "Associação retirada",
        AreaName => "Nome da área",
        Directory => "Diretório",
        Marker => "Marcador",
        MarkerBytes => "Tamanho do marcador",
    }
}

fn position(out: &mut String, item: Option<JobPosition>) {
    if let Some(position) = item {
        out.push_str(state(position.state));
        if position.attempt > 0 {
            write!(out, " · tentativa {}", position.attempt).expect("texto em memória");
        }
    } else {
        out.push_str("Sem registo");
    }
}

fn row(out: &mut String, change: &HistoryChange) {
    write!(
        out,
        r#"<li><div><b>Tarefa {}</b></div><div class="events">"#,
        change.job_id
    )
    .expect("texto em memória");
    positions(out, change);
    out.push_str("</div><strong>");
    fields(out, change);
    out.push_str("</strong></li>");
}

pub(super) fn positions(out: &mut String, change: &HistoryChange) {
    position(out, change.before);
    if change.before != change.after {
        out.push_str(" → ");
        position(out, change.after);
    } else if !change.fields.is_empty() {
        out.push_str(" · sem mudança de estado");
    }
}

pub(super) fn fields(out: &mut String, change: &HistoryChange) {
    for (i, field) in change.fields.iter().enumerate() {
        if i != 0 {
            out.push_str(" · ");
        }
        out.push_str(label(*field));
    }
}

/// Diferenciar uma comparação com a fila aberta de duas fotografias guardadas.
pub fn comparison_html(diff: &HistoryComparison, source: Source) -> Result<String, WorkspaceError> {
    let mut out = start(source, TITLE);
    let subtitle = if diff.compared_with_current {
        "Última fotografia guardada → fila lida nesta comparação"
    } else {
        "Última fotografia do primeiro histórico → última fotografia do segundo"
    };
    write!(
        out,
        r#"</div><div class="history"><h1>{TITLE}</h1>
<p class="lead">{subtitle}</p>
<p class="status">Tarefas <b>{} → {}</b> · Áreas pendentes <b>{} → {}</b></p>"#,
        diff.before_jobs, diff.after_jobs, diff.before_areas, diff.after_areas
    )
    .expect("texto em memória");
    let groups = GROUPS.map(|(kind, id, title)| {
        let count = diff.changes.iter().filter(|row| group(row) == kind).count();
        (kind, id, title, count)
    });
    out.push_str(r#"<nav aria-label="Ir para um grupo de diferenças">"#);
    for (_, id, title, count) in groups {
        count_link(&mut out, id, title, count);
    }
    out.push_str("</nav>");
    let alert = matches!(
        diff.kind,
        ComparisonKind::OtherChanges
            | ComparisonKind::SameIdentityNewContents
            | ComparisonKind::SameContentsNewIdentity
    );
    let class = if alert { "notice warning" } else { "notice" };
    write!(out,r#"<p class="{class}"><b>{}</b> A comparação não identifica a causa nem quem fez a alteração.</p>"#,explanation(diff.kind)).expect("texto em memória");
    for (kind, id, title, count) in groups {
        if count == 0 {
            continue;
        }
        section(&mut out, id, title, count);
        out.push_str(r#"<ul role="list">"#);
        for change in diff.changes.iter().filter(|row| group(row) == kind) {
            row(&mut out, change);
        }
        out.push_str("</ul></section>");
    }
    out.push_str(r#"</div></main><footer><p class="notice">Só foram comparadas as fotografias finais. Preserve as áreas. Este relatório não comprova a saída de processos, a eliminação de ficheiros ou a autorização para repetir decisões.</p>"#);
    finish(out)
}
