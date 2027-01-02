//! Uma entrega normal ou cancelada é observada no filho original. Os
//! descritores do trabalhador ficam no supervisor, fora da fila Rust.
#[path = "after_loss.rs"]
mod after_loss;
#[path = "reconcile.rs"]
mod reconcile;
#[path = "stops.rs"]
mod stops;
use super::super::{EchoAttempt, State};
use super::{
    create, data, fixture_command, measure, open, prepare, receive, ChildGuard, EchoQueue, Store,
    EMPTY, SLOT_BYTES,
};
use biolab_core::queue::fixture::{Completion, FixtureReceipt, Reply};
use biolab_core::queue::scratch::echo::{
    DeliveryChoice, DeliveryResult, EchoDelivery, WatchChannel,
};
use biolab_core::queue::scratch::ScratchError;
use biolab_core::queue::{ProcessCleanup, RecoveryError};
use std::io::Write;
use std::process::{ChildStdin, Stdio};
use std::time::{Duration, Instant};

fn launch(store: &Store) -> ChildGuard {
    ChildGuard(Some(
        fixture_command("echo_probe.py", "deliver")
            .current_dir(data(store).join("delivery"))
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ))
}

struct Active<'a> {
    delivery: EchoDelivery<'a>,
    signal: WatchChannel,
    input: ChildStdin,
}

fn issue<'a>(
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
    owner: &'a mut ChildGuard,
) -> Active<'a> {
    let child = owner.0.as_mut().unwrap();
    let (request, mut delivery, signal) = queue.issue_delivery(attempt, child).unwrap();
    assert!(queue.issue(attempt).is_err());
    let frame = queue.delivery_message(&request).unwrap();
    let mut input = queue
        .take_delivery_input(attempt, &mut delivery, &signal, &frame)
        .unwrap();
    assert!(queue
        .take_delivery_input(attempt, &mut delivery, &signal, &frame)
        .is_err());
    input.write_all(&frame).unwrap();
    input.flush().unwrap();
    Active {
        delivery,
        signal,
        input,
    }
}

fn begin<'a>(
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
    owner: &'a mut ChildGuard,
) -> Active<'a> {
    issue(queue, attempt, owner).ready()
}

impl<'a> Active<'a> {
    fn ready(mut self) -> Self {
        self.signal = receive("entrega confinada", move || self.signal.read_ready());
        self
    }

    fn choose(
        &mut self,
        queue: &mut EchoQueue,
        attempt: &EchoAttempt,
        choice: DeliveryChoice,
    ) -> [u8; 5] {
        let control = queue
            .decide_delivery(attempt, &mut self.delivery, &mut self.signal, choice)
            .unwrap();
        assert!(self.delivery.exit_status().unwrap().is_none());
        assert!(queue
            .decide_delivery(attempt, &mut self.delivery, &mut self.signal, choice)
            .is_err());
        control
    }

    fn send(self, command: &[u8]) -> (EchoDelivery<'a>, DeliveryResult) {
        self.send_then(command, || {})
    }

    fn send_then(
        self,
        command: &[u8],
        after_signal: impl FnOnce(),
    ) -> (EchoDelivery<'a>, DeliveryResult) {
        let Self {
            mut delivery,
            signal,
            mut input,
        } = self;
        input.write_all(command).unwrap();
        drop(input);
        after_signal();
        let result = receive("resposta e fim da entrega", move || signal.read_delivery());
        let deadline = Instant::now() + Duration::from_secs(5);
        while delivery.exit_status().unwrap().is_none() {
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(5));
        }
        (delivery, result)
    }
}

pub(super) fn succeed(
    store: &Store,
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
) -> FixtureReceipt {
    deliver(store, queue, attempt, DeliveryChoice::Continue)
}

pub(super) fn deliver(
    store: &Store,
    queue: &mut EchoQueue,
    attempt: &mut EchoAttempt,
    choice: DeliveryChoice,
) -> FixtureReceipt {
    let mut owner = launch(store);
    let mut active = begin(queue, attempt, &mut owner);
    let control = active.choose(queue, attempt, choice);
    let (delivery, result) = active.send(&control);
    queue
        .complete_delivery(attempt, EMPTY, delivery, result)
        .unwrap()
}

fn outside(store: &Store, mode: &str) -> ChildGuard {
    ChildGuard(Some(
        fixture_command("echo_witness_loss.py", mode)
            .current_dir(data(store).join("delivery"))
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    ))
}

fn await_exit(
    mut poll: impl FnMut() -> Option<std::process::ExitStatus>,
) -> std::process::ExitStatus {
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        if let Some(exit) = poll() {
            return exit;
        }
        assert!(Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(5));
    }
}

fn unavailable_receipt(mode: &str) {
    use biolab_core::queue::scratch::{echo::SHARED_QUEUE_SLOTS, MAX_SLOTS};
    use std::io::ErrorKind;

    let store = prepare(true);
    let mut queue = create(&store);
    let ids = (1..=SHARED_QUEUE_SLOTS as u64).collect::<Vec<_>>();
    let mut attempts = queue.start(&ids).unwrap();
    let before = store.pair();
    let mut observer = outside(&store, mode);
    let (status, error) = if mode == "before" {
        let Active {
            mut delivery,
            signal,
            input,
        } = issue(&mut queue, &mut attempts[0], &mut observer);
        // A escrita mantém-se aberta. Nem a prontidão nem a decisão
        // chegaram à fila antes da perda da testemunha.
        let error = receive("perda antes do prefixo", move || {
            Ok(signal.read_ready().err().map(|error| error.kind()))
        });
        // Sem prontidão, a API de entrega tem de recusar a observação.
        // Confirmar o fim do processo de teste só pelo filho original.
        assert!(delivery.exit_status().is_err());
        drop(delivery);
        let status = await_exit(|| observer.0.as_mut().unwrap().try_wait().unwrap());
        drop(input);
        (status, error)
    } else {
        let mut active = begin(&mut queue, &mut attempts[0], &mut observer);
        measure(&store, SHARED_QUEUE_SLOTS, 1);
        let command = active.choose(&mut queue, &attempts[0], DeliveryChoice::Continue);
        let Active {
            mut delivery,
            signal,
            mut input,
        } = active;
        input.write_all(&command).unwrap();
        drop(input);
        let error = receive("perda da prova nativa", move || {
            Ok(signal.read_delivery().err().map(|error| error.kind()))
        });
        (await_exit(|| delivery.exit_status().unwrap()), error)
    };
    // O observador de teste só sai com zero após conferir todos os
    // processos originais, o fim da árvore e a disponibilidade da pasta.
    assert!(
        status.success(),
        "observação externa falhou em {mode}: {status:?}"
    );
    assert_eq!(error, Some(ErrorKind::UnexpectedEof));
    assert!(!attempts[0].awaiting_tree());
    assert!(queue.reconcile_delivery(&mut attempts[0], EMPTY).is_err());
    assert!(queue
        .complete(&mut attempts[0], EMPTY, Completion::Interrupted(status))
        .is_err());
    assert!(queue.issue(&mut attempts[1]).is_err());
    assert!(queue.start(&[MAX_SLOTS as u64]).is_err());
    assert_eq!(store.pair(), before);
    measure(&store, SHARED_QUEUE_SLOTS, 0);
    drop(queue);
    measure(&store, 0, 0);
    let mut queue = open(&store);
    let reviewed = queue.review(attempts[0].id()).unwrap();
    assert!(queue.retry(&[(&reviewed, EMPTY)]).is_err());
    assert!(queue.jobs()[..SHARED_QUEUE_SLOTS]
        .iter()
        .all(|job| job.state == State::Interrupted && job.attempts == 1));
    let waiting = &queue.jobs()[SHARED_QUEUE_SLOTS];
    assert_eq!((waiting.state, waiting.attempts), (State::Queued, 0));
}

#[test]
fn losing_the_armed_witness_before_the_first_byte_leaves_no_descendants_or_confirmation() {
    let _capacity = crate::contracts::disposable::schedule::full();
    unavailable_receipt("before");
}

#[test]
fn abrupt_witness_loss_at_capacity_reaps_the_entire_tree_without_confirming_delivery() {
    let _capacity = crate::contracts::disposable::schedule::full();
    unavailable_receipt("lose");
}

#[test]
fn a_full_echo_with_a_zero_exit_and_no_native_receipt_cannot_free_the_attempt() {
    let _capacity = crate::contracts::disposable::schedule::full();
    unavailable_receipt("omit");
}

#[test]
fn an_unaccounted_entry_during_the_prefix_stops_delivery_and_preserves_every_reservation() {
    let _capacity = crate::contracts::disposable::capacity();
    use biolab_core::workspace::TaskWorkspace;

    let store = prepare(false);
    let mut queue = create(&store);
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let before = store.pair();
    let mut owner = launch(&store);
    let mut active = begin(&mut queue, &mut attempts[0], &mut owner);
    let foreign = TaskWorkspace::create(&data(&store).join("delivery"), "preserve").unwrap();
    assert!(queue
        .decide_delivery(
            &attempts[0],
            &mut active.delivery,
            &mut active.signal,
            DeliveryChoice::Continue,
        )
        .is_err());
    // EOF sem autorização para o resto do pedido. A testemunha tem de
    // terminar o supervisor e recolher a árvore, sem publicar o recibo.
    drop(active);
    let child = owner.0.as_mut().unwrap();
    let deadline = Instant::now() + Duration::from_secs(20);
    while child.try_wait().unwrap().is_none() {
        assert!(Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(5));
    }
    assert_eq!(child.wait().unwrap().code(), Some(24));
    assert!(foreign.path().is_dir());
    foreign.finish().unwrap();
    assert!(queue.issue(&mut attempts[1]).is_err());
    assert_eq!(queue.reserved_bytes(), 2 * SLOT_BYTES);
    assert_eq!(store.pair(), before);
    measure(&store, 2, 0);
    drop(queue);
    measure(&store, 0, 0);
    let reopened = open(&store);
    assert!(reopened.jobs()[..2]
        .iter()
        .all(|job| job.state == State::Interrupted));
}

#[test]
fn cancel_during_native_input_then_use_the_same_reservation_for_the_next_worker() {
    let _capacity = crate::contracts::disposable::capacity();
    let store = prepare(false);
    let mut queue = create(&store);
    let mut attempts = queue.start(&[1, 2]).unwrap();
    let mut owner = launch(&store);
    let mut active = begin(&mut queue, &mut attempts[0], &mut owner);
    assert!(queue
        .decide_delivery(
            &attempts[1],
            &mut active.delivery,
            &mut active.signal,
            DeliveryChoice::Cancel
        )
        .is_err());
    let control = active.choose(&mut queue, &attempts[0], DeliveryChoice::Cancel);
    assert_eq!(&control, b"C\0\0\0\x01");
    measure(&store, 2, 1);
    let before = store.pair();
    assert!(queue.issue(&mut attempts[1]).is_err());
    let (mut delivery, result) = active.send(&control);
    let exit = delivery.exit_status().unwrap().unwrap();
    assert_eq!(exit.code(), Some(25));
    assert!(queue
        .complete(&mut attempts[0], EMPTY, Completion::Cancelled(exit))
        .is_err());
    assert_eq!(store.pair(), before);
    measure(&store, 2, 0);
    let receipt = queue
        .complete_delivery(&mut attempts[0], EMPTY, delivery, result)
        .unwrap();
    assert_eq!(receipt.state, State::Cancelled);
    assert_eq!(receipt.reply, Reply::NotExpected);
    assert_eq!(receipt.captured_bytes, None);
    assert_eq!(queue.reserved_bytes(), SLOT_BYTES);
    let next = succeed(&store, &mut queue, &mut attempts[1]);
    assert_eq!(next.state, State::Succeeded);
    assert_eq!(next.request_id, 1001);
    assert_eq!(next.captured_bytes, Some(SLOT_BYTES as u64));
    drop(queue);
    measure(&store, 0, 0);
    let queue = open(&store);
    assert_eq!(queue.jobs()[0].state, State::Cancelled);
    assert_eq!(queue.jobs()[1].state, State::Succeeded);
}

#[test]
fn a_reversed_decision_or_a_lost_cleanup_never_publishes_success_or_cancellation() {
    let _capacity = crate::contracts::disposable::capacity();
    for choice in [
        Some(DeliveryChoice::Continue),
        Some(DeliveryChoice::Cancel),
        None,
    ] {
        let store = prepare(false);
        let mut queue = create(&store);
        let mut attempt = queue.start(&[1]).unwrap().pop().unwrap();
        let before = store.pair();
        let mut owner = launch(&store);
        let mut active = begin(&mut queue, &mut attempt, &mut owner);
        let mut command = active.choose(
            &mut queue,
            &attempt,
            choice.unwrap_or(DeliveryChoice::Continue),
        );
        let tree = match choice {
            Some(_) => {
                command[0] = if command[0] == b'C' { b'G' } else { b'C' };
                EMPTY
            }
            None => ProcessCleanup::Unconfirmed,
        };
        let (delivery, result) = active.send(&command);
        assert!(queue
            .complete_delivery(&mut attempt, tree, delivery, result)
            .is_err());
        assert_eq!(store.pair(), before);
        assert!(queue.issue(&mut attempt).is_err());
        drop(queue);
        measure(&store, 0, 0);
        let mut queue = open(&store);
        let review = queue.review(attempt.id()).unwrap();
        assert!(queue.retry(&[(&review, EMPTY)]).is_err());
        queue.abandon(&[&review]).unwrap();
    }
}

// Os dois filhos esperam pela decisão com o prefixo entregue. Nunca gastar
// o orçamento do segundo à espera da saída e da limpeza do primeiro.
fn arm_both<'a>(
    (a, x, first): (&mut EchoQueue, &mut EchoAttempt, &'a mut ChildGuard),
    (b, y, second): (&mut EchoQueue, &mut EchoAttempt, &'a mut ChildGuard),
) -> ([Active<'a>; 2], Instant) {
    assert_eq!(x.id(), y.id());
    assert_eq!(a.descriptor(), b.descriptor());
    let deadline = Instant::now() + Duration::from_secs(a.descriptor().requirements.timeout_s);
    let left = issue(a, x, first);
    let right = issue(b, y, second);
    ([left.ready(), right.ready()], deadline)
}

fn continue_together<'a>(
    (a, x, first): (&mut EchoQueue, &mut EchoAttempt, &'a mut ChildGuard),
    (b, y, second): (&mut EchoQueue, &mut EchoAttempt, &'a mut ChildGuard),
) -> ([(EchoDelivery<'a>, DeliveryResult); 2], Instant) {
    let ([mut left, mut right], deadline) = arm_both((a, x, first), (b, y, second));
    let one = left.choose(a, x, DeliveryChoice::Continue);
    let two = right.choose(b, y, DeliveryChoice::Continue);
    assert_eq!(one, two);
    assert!(left.delivery.exit_status().unwrap().is_none());
    assert!(right.delivery.exit_status().unwrap().is_none());
    let mut replies = std::thread::scope(|scope| {
        let pending = scope.spawn(|| left.send(&one));
        let other = right.send(&two);
        [pending.join().unwrap(), other]
    });
    for (delivery, _) in &mut replies {
        assert!(delivery.exit_status().unwrap().unwrap().success());
    }
    (replies, deadline)
}

fn require_wrong_channel<T>(result: Result<T, ScratchError>, deadline: Instant) {
    assert!(matches!(
        result,
        Err(ScratchError::Observation(RecoveryError::CleanupUnconfirmed))
    ));
    // A falta de tempo também recusaria a confirmação de uma entrega válida.
    assert!(Instant::now() < deadline);
}

#[test]
fn identical_replies_and_identical_request_numbers_do_not_make_channels_interchangeable() {
    let _capacity = crate::contracts::disposable::capacity();
    let first = prepare(false);
    let second = prepare(false);
    let mut a = create(&first);
    let mut b = create(&second);
    let mut x = a.start(&[1]).unwrap().pop().unwrap();
    let mut y = b.start(&[1]).unwrap().pop().unwrap();
    let mut owner_x = launch(&first);
    let mut owner_y = launch(&second);
    let ([(left, first_result), (right, second_result)], deadline) = continue_together(
        (&mut a, &mut x, &mut owner_x),
        (&mut b, &mut y, &mut owner_y),
    );
    require_wrong_channel(
        a.complete_delivery(&mut x, EMPTY, left, second_result),
        deadline,
    );
    require_wrong_channel(
        b.complete_delivery(&mut y, EMPTY, right, first_result),
        deadline,
    );
    assert_eq!(a.jobs()[0].state, State::Running);
    assert_eq!(b.jobs()[0].state, State::Running);
    drop((a, b));
    measure(&first, 0, 0);
    measure(&second, 0, 0);
}
