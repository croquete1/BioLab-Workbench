use super::{RecoveryAction, RecoveryPlan, Site};
use biolab_core::queue::scratch::ScratchQueue;
use biolab_core::queue::State;

const CASES: &[&str] = &["resolve", "cancel-waiting/3/0", "abandon/2/1", "hold/1/1"];

#[test]
fn all_batch_confirmations_precede_the_first_write_and_each_names_the_affected_versions() {
    let site = Site::new(2);
    let before = site.pair();
    for reply in [
        &b"q\n"[..],
        b"INTERROMPER 2\nq\n",
        b"INTERROMPER 2\nDESISTIR 1\nq\n",
        b"INTERROMPER 2\nDESISTIR 1\nCANCELAR 1\n",
        b"INTERROMPER 2\nDESISTIR 1\n",
    ] {
        assert_ne!(site.run(CASES, reply).0, 0);
        assert_eq!(site.pair(), before);
    }
    let (code, screen) = site.run(CASES, b"INTERROMPER 2\nDESISTIR 1\nCANCELAR EM ESPERA 1\n");
    assert_eq!(code, 0);
    assert!(screen.contains("1/1  Em curso → Interrompida"));
    assert!(screen.contains("2/1  Interrompida → Cancelada"));
    assert!(screen.contains("3/0  Em espera → Cancelada"));
    assert!(!screen.contains("1/1  Interrompida → Cancelada"));
    let queue = ScratchQueue::open(&site.path, &site.root).unwrap();
    assert!(queue.jobs().iter().map(|j| (j.state, j.attempts)).eq([
        (State::Interrupted, 1),
        (State::Cancelled, 1),
        (State::Cancelled, 0)
    ]));
}

#[test]
fn interrupted_and_waiting_cancellations_are_confirmed_independently_on_an_idle_queue() {
    let site = Site::new(2);
    RecoveryPlan::prepare(&site.path, &site.root, RecoveryAction::Interrupt)
        .unwrap()
        .record()
        .unwrap();
    let before = site.pair();
    let cases = ["resolve", "abandon/1/1", "cancel-waiting/3/0"];
    assert_eq!(site.run(&cases, b"DESISTIR 1\nq\n").0, 4);
    assert_eq!(site.pair(), before);
    let (code, screen) = site.run(&cases, b"DESISTIR 1\nCANCELAR EM ESPERA 1\n");
    assert_eq!(code, 0);
    assert!(!screen.contains("INTERROMPER"));
    let queue = ScratchQueue::open(&site.path, &site.root).unwrap();
    assert_eq!(queue.jobs()[1].state, State::Interrupted);
    assert_eq!(queue.jobs()[1].attempts, 1);
}
