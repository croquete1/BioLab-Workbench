//! Uma prova de saída pertence à fila que acompanhou o processo. Conservar
//! o documento observado impede a reutilização da sua identidade no disco.
use super::{Job, QueueError, ScratchError, State};
use crate::queue::scratch::ScratchReopeningReview;
use crate::queue::storage::RunningPublication;
use crate::queue::Queue;
use std::path::Path;

#[cfg(test)]
mod tests;

pub(super) enum Progress {
    Bound(Box<[Job]>),
    Ready(Box<RunningPublication>),
}

impl Progress {
    pub(super) fn check_bound(&self, publication: &RunningPublication) -> Result<(), ScratchError> {
        let Self::Bound(initial) = self else {
            return Err(ScratchError::Selection);
        };
        check_jobs(initial, &publication.jobs()?)
    }

    pub(super) fn ready(&mut self, publication: RunningPublication) -> Result<(), ScratchError> {
        self.check_bound(&publication)?;
        *self = Self::Ready(Box::new(publication));
        Ok(())
    }

    pub(super) fn publication(&self) -> Result<&RunningPublication, ScratchError> {
        match self {
            Self::Ready(previous) => Ok(previous),
            Self::Bound(_) => Err(ScratchError::Selection),
        }
    }

    pub(super) fn check_review(
        &self,
        path: &Path,
        review: &ScratchReopeningReview,
        jobs: &[Job],
    ) -> Result<(), ScratchError> {
        match self {
            Self::Bound(initial) => check_jobs(initial, jobs),
            Self::Ready(previous) => {
                if review.same_document(previous) {
                    previous.check(path, review)?;
                    return Ok(());
                }
                let original = previous.jobs()?;
                if original == jobs {
                    // A fila só substitui o documento para publicar uma alteração.
                    return Err(QueueError::DocumentChanged.into());
                }
                check_jobs(&original, jobs)
            }
        }
    }

    pub(super) fn check_reopened(&self, queue: &Queue) -> Result<(), ScratchError> {
        let previous = self.publication()?;
        // A passagem de running a interrupted exige substituição da fila.
        if previous.matches(queue.storage_origin()?) {
            return Err(QueueError::DocumentChanged.into());
        }
        check_jobs(&previous.jobs()?, queue.jobs())
    }
}

// As duas imagens já passaram pelo parser v2, incluindo a ordem e o limite
// de tentativas. Podem decorrer várias publicações legítimas entre elas.
fn check_jobs(before: &[Job], after: &[Job]) -> Result<(), ScratchError> {
    let retained = before.iter().zip(after).all(|(a, b)| {
        a.id == b.id && a.adapter_id == b.adapter_id && a.key == b.key && follows(a, b)
    });
    let last = before.last().map_or(0, |job| job.id);
    let appended = after.iter().skip(before.len()).enumerate().all(|(i, job)| {
        job.id == last + 1 + i as u64
            && !(job.state == State::Queued && job.attempt_limit_reached())
    });
    if after.len() < before.len() || !retained || !appended {
        return Err(QueueError::DocumentChanged.into());
    }
    Ok(())
}

fn follows(a: &Job, b: &Job) -> bool {
    if b.attempts == a.attempts && b.state == a.state {
        return true;
    }
    if b.attempts < a.attempts || a.state.is_terminal() {
        return false;
    }
    // Filas legadas podem conter uma espera esgotada. Continua legível,
    // mas o motor atual nunca pode criar outra.
    if b.state == State::Queued && b.attempt_limit_reached() {
        return false;
    }
    if b.attempts > a.attempts {
        return !a.attempt_limit_reached();
    }
    // Um novo arranque teria de incrementar o contador. A interrupção e
    // a retoma podem ocorrer sem incrementá-lo.
    (b.state != State::Running && a.validate_transition(b.state).is_ok())
        || (a.state == State::Running && b.state == State::Queued)
}
