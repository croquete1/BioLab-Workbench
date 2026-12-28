//! Diferença observável de uma única publicação. Não permite inferir quem
//! a pediu, se o processo chegou a arrancar ou por que motivo terminou.
use crate::queue::{scratch::MAX_SLOTS, Job, State};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AttemptChange {
    pub job_id: u64,
    pub before: u32,
    pub after: u32,
}

#[derive(Debug, PartialEq, Eq)]
pub enum PublicationChange {
    /// Intervalo inclusivo de tarefas novas em espera, sem tentativas.
    /// As chaves idempotentes já presentes não constam do intervalo.
    Append { first_job_id: u64, last_job_id: u64 },
    /// Uma só transição. Os contadores podem diferir entre tarefas.
    Transition {
        from: State,
        to: State,
        jobs: Vec<AttemptChange>,
    },
}

// Os dois documentos já passaram pela validação de IDs contíguos.
pub(super) fn describe(before: &[Job], after: &[Job]) -> Option<PublicationChange> {
    if after.len() > before.len() {
        let appended = &after[before.len()..];
        if !after.starts_with(before)
            || appended
                .iter()
                .any(|j| j.state != State::Queued || j.attempts != 0)
        {
            return None;
        }
        return Some(PublicationChange::Append {
            first_job_id: appended.first()?.id,
            last_job_id: appended.last()?.id,
        });
    }
    if before.len() != after.len() {
        return None;
    }
    let mut kind = None;
    let mut jobs = Vec::new();
    let mut waiting_skipped = false;
    for (old, new) in before.iter().zip(after) {
        if old == new {
            waiting_skipped |= old.state == State::Queued;
            continue;
        }
        let step = (old.state, new.state);
        if jobs.len() == MAX_SLOTS
            || kind.is_some_and(|first| first != step)
            || old.id != new.id
            || old.key != new.key
            || old.adapter_id != new.adapter_id
            || old.validate_transition(new.state).is_err()
            || new.attempts != old.attempts + u32::from(new.state == State::Running)
            || (new.state == State::Running && waiting_skipped)
        {
            return None;
        }
        kind = Some(step);
        jobs.push(AttemptChange {
            job_id: old.id,
            before: old.attempts,
            after: new.attempts,
        });
    }
    let (from, to) = kind?;
    // O fim explícito abrange uma tentativa. A reabertura interrompe todas.
    if from == State::Running
        && jobs.len() != 1
        && (to != State::Interrupted || after.iter().any(|j| j.state == State::Running))
    {
        return None;
    }
    Some(PublicationChange::Transition { from, to, jobs })
}
