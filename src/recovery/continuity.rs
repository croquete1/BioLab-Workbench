//! Uma tentativa observada limita as seguintes enquanto o registo sobrevive.
//! O vínculo é criado antes de entregar a guarda e nunca a partir do TSV.
use super::{CustodiedAttempt, ReleasedAttempt, RemovalSite};
use crate::queue::State;
use std::sync::{Arc, OnceLock};

enum Publication {
    Terminal {
        state: State,
        finished: OnceLock<Arc<RemovalSite>>,
    },
    Retried(Arc<RemovalSite>),
}

/// O plano, a guarda e o recibo partilham a mesma conclusão irreversível.
/// Não retém o payload, os handles ou a própria guarda de escrita.
#[derive(Clone, Default)]
pub(crate) struct AttemptContinuity(Arc<OnceLock<Publication>>);

impl AttemptContinuity {
    pub(crate) fn matches(&self, current: State, has_binding: bool) -> bool {
        match self.0.get() {
            Some(Publication::Terminal { state, finished }) => {
                let area_matches = match finished.get() {
                    Some(site) => site.still_absent() && !has_binding,
                    None => has_binding,
                };
                current == *state && area_matches
            }
            // É legítimo cancelar uma tarefa em espera antes da tentativa
            // seguinte, mas nunca restaurar a associação anterior.
            Some(Publication::Retried(site)) => {
                site.still_absent()
                    && !has_binding
                    && matches!(current, State::Queued | State::Cancelled)
            }
            // Nem uma pasta ausente nem um recibo ainda por publicar bastam.
            None => has_binding && current != State::Queued,
        }
    }

    fn terminal(&self, state: State, removal: Option<Arc<RemovalSite>>) {
        if !state.is_terminal() {
            return;
        }
        let publication = self.0.get_or_init(|| Publication::Terminal {
            state,
            finished: OnceLock::new(),
        });
        if let (Publication::Terminal { finished, .. }, Some(site)) = (publication, removal) {
            finished.get_or_init(|| site);
        }
    }
}

impl CustodiedAttempt {
    pub(crate) fn retain_continuity(&mut self) -> AttemptContinuity {
        self.guard
            .continuity
            .get_or_insert_with(Default::default)
            .clone()
    }

    pub(crate) fn note_terminal(&self, state: State) {
        if let Some(record) = &self.guard.continuity {
            record.terminal(state, None);
        }
    }

    pub(super) fn note_finish(&self, state: State, site: Arc<RemovalSite>) {
        if let Some(record) = &self.guard.continuity {
            record.terminal(state, Some(site));
        }
    }
}

impl ReleasedAttempt {
    /// Só chamar depois da substituição que retirou a associação da fila.
    pub(super) fn note_retry(&self) {
        if let Some(record) = &self.continuity {
            record
                .0
                .get_or_init(|| Publication::Retried(Arc::clone(&self.site)));
        }
    }
}
