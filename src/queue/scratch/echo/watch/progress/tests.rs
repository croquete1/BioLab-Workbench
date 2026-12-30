use super::{check_jobs, follows, Job, State};
use crate::queue::MAX_ATTEMPTS;
use std::collections::HashSet;
use State::*;

const STATES: [State; 6] = [Queued, Running, Succeeded, Failed, Cancelled, Interrupted];

fn job(state: State, attempts: u32) -> Job {
    Job {
        id: 8,
        key: "first".to_owned(),
        adapter_id: "fixture-echo".to_owned(),
        state,
        attempts,
    }
}

// Modelo independente da comparação. Percorrer uma transição do motor
// de cada vez, incluindo cancelamento, ciclos de retoma e o último arranque.
fn reachable(first: &Job) -> HashSet<(u32, &'static str)> {
    let mut pending = vec![first.clone()];
    let mut seen = HashSet::new();
    while let Some(current) = pending.pop() {
        if !seen.insert((current.attempts, current.state.as_str())) {
            continue;
        }
        for state in STATES {
            if current.validate_transition(state).is_ok() {
                let attempts = current.attempts + u32::from(state == Running);
                pending.push(job(state, attempts));
            }
        }
    }
    seen
}

#[test]
fn continuity_matches_the_queue_graph_up_to_the_last_attempt() {
    for attempts in [0, 1, MAX_ATTEMPTS - 1, MAX_ATTEMPTS] {
        for state in STATES {
            if attempts == 0 && !matches!(state, Queued | Cancelled) {
                continue;
            }
            let first = job(state, attempts);
            let possible = reachable(&first);
            for count in 0..=MAX_ATTEMPTS {
                for next in STATES {
                    let last = job(next, count);
                    assert_eq!(
                        follows(&first, &last),
                        possible.contains(&(count, next.as_str())),
                        "{first:?} -> {last:?}"
                    );
                }
            }
        }
    }
}

#[test]
fn a_new_tail_must_follow_the_existing_ids_and_cannot_create_exhausted_waiting_jobs() {
    let mut jobs = [job(Queued, MAX_ATTEMPTS), job(Queued, 0)];
    jobs[1].key = "next".to_owned();
    jobs[1].id = 9;
    let initial = jobs[..1].to_owned();
    check_jobs(&initial, &jobs).unwrap();
    jobs[1].id = 10;
    assert!(check_jobs(&initial, &jobs).is_err());
    jobs[1].id = 9;
    jobs[1].attempts = MAX_ATTEMPTS;
    assert!(check_jobs(&initial, &jobs).is_err());
    jobs[1].state = Cancelled;
    check_jobs(&initial, &jobs).unwrap();
    assert!(check_jobs(&jobs, &initial).is_err());
}
