//! Modelo de referência em ordem de gravação. Enumera também os estados
//! fora de ordem e as publicações parciais dentro de uma mesma fase.
use super::{
    Job, Projection, Publication, RecoveryAction, RecoveryItem, RecoveryMatch, ScratchSummary,
    State,
};
use crate::recovery::AttemptId;
use RecoveryItem::{Abandon, CancelWaiting, Hold, RetryWatched};
use State::{Cancelled, Interrupted, Queued, Running};

type Rows = [State; 4];
const INITIAL: Rows = [Running, Running, Interrupted, Queued];

fn active(job_id: u64) -> AttemptId {
    AttemptId { job_id, attempt: 1 }
}

fn jobs(states: Rows) -> Vec<Job> {
    states
        .into_iter()
        .enumerate()
        .map(|(index, state)| Job {
            id: index as u64 + 1,
            key: format!("item-{index}"),
            adapter_id: "fixture-adapter".to_owned(),
            attempts: u32::from(index != 3),
            state,
        })
        .collect()
}

fn sequence(
    selection: &[RecoveryItem],
    publication: Publication,
) -> Vec<(Rows, bool, RecoveryMatch)> {
    use RecoveryMatch::*;
    let initial = if publication == Publication::Settled {
        Unchanged
    } else {
        SettledOnly
    };
    let mut rows = [Interrupted, Interrupted, Interrupted, Queued];
    let mut result = vec![(INITIAL, false, initial), (rows, true, InterruptedOnly)];
    for phase in [AfterAbandon, AfterCancelWaiting, Applied] {
        let start = rows;
        for &choice in selection {
            let slot = &mut rows[choice.id().job_id as usize - 1];
            match (phase, choice) {
                (AfterAbandon, Abandon(_)) | (AfterCancelWaiting, CancelWaiting(_)) => {
                    *slot = Cancelled
                }
                (Applied, RetryWatched(_)) => *slot = Queued,
                _ => {}
            }
        }
        if rows != start {
            result.push((rows, true, phase));
        }
    }
    result.last_mut().unwrap().2 = Applied;
    result
}

fn verify(selection: &[RecoveryItem], publication: Publication) -> usize {
    let order = sequence(selection, publication);
    let source = jobs(INITIAL);
    let before = ScratchSummary::from_jobs(2, true, true, publication, &source);
    let choices = [Running, Interrupted, Cancelled, Queued];
    let mut checked = 0;
    for first in choices {
        for second in choices {
            for third in [Interrupted, Cancelled, Queued] {
                for fourth in [Queued, Cancelled] {
                    let rows = [first, second, third, fourth];
                    let observed = jobs(rows);
                    for replaced in [false, true] {
                        let expected = order
                            .iter()
                            .find(|(state, changed, _)| *state == rows && *changed == replaced);
                        let projected = Projection::new(
                            source.clone(),
                            RecoveryAction::Resolve(selection),
                            before,
                        )
                        .unwrap();
                        let result = projected.classify(before, &observed, replaced);
                        assert_eq!(
                            result,
                            expected.map(|row| row.2),
                            "{selection:?} {publication:?} {rows:?} {replaced}"
                        );
                        checked += 1;
                    }
                }
            }
        }
    }
    checked
}

#[test]
fn forward_model_accepts_only_complete_publication_prefixes_for_every_mixed_decision() {
    let mut checked = 0;
    let running = |id| {
        [
            Hold(active(id)),
            Abandon(active(id)),
            RetryWatched(active(id)),
        ]
    };
    for first in running(1) {
        for second in running(2) {
            for third in [
                None,
                Some(Abandon(active(3))),
                Some(RetryWatched(active(3))),
            ] {
                for fourth in [
                    None,
                    Some(CancelWaiting(AttemptId {
                        job_id: 4,
                        attempt: 0,
                    })),
                ] {
                    let items = [fourth, Some(second), third, Some(first)]
                        .into_iter()
                        .flatten()
                        .collect::<Vec<_>>();
                    for publication in [
                        Publication::Settled,
                        Publication::Before,
                        Publication::After,
                    ] {
                        checked += verify(&items, publication);
                    }
                }
            }
        }
    }
    assert_eq!(checked, 31_104);
}
