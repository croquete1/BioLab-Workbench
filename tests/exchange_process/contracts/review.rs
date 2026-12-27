//! Mensagens recolhidas de um processo fixo. Só as provas podem consultar a
//! pasta exterior. A verificação de produção recebe bytes e guardas tipadas.
use super::{observe, run, spec, FixtureAttempt, Queue, Site, State, DESCRIPTOR};
use biolab_core::exchange::{encode_response, Request, Response, Status};
use biolab_core::exchange_log::{LogError, LogReadError};
use biolab_core::queue::{
    fixture::{check_recorded_log, record_fixture_batch, FixtureLog, LogReviewError},
    TrackedSnapshot,
};
use std::fs;

#[path = "../../../examples/support/fixture_log.rs"]
mod envelope;
use envelope::pack;

struct Recorded {
    site: Site,
    queue: Queue,
    attempts: Vec<FixtureAttempt>,
    pairs: Vec<(Request, Vec<u8>)>,
}

impl Recorded {
    fn new() -> Self {
        let (site, mut queue, mut contracts) = Site::new();
        let specs = [
            spec("private-a", b"secret\xff"),
            spec("private-b", b"denied"),
            spec("private-c", b"late"),
        ];
        let ids = contracts.submit(&mut queue, &specs).unwrap();
        let mut attempts = contracts.start(&mut queue, &site.areas, &ids).unwrap();
        let mut pairs = Vec::new();
        let mut events = Vec::new();
        for (attempt, mode) in
            attempts
                .iter_mut()
                .zip(["attempt-echo", "attempt-reject", "attempt-exit-nonzero"])
        {
            let request = attempt.request(&queue).unwrap().clone();
            let result = run(attempt, &queue, mode);
            events.push(observe(&queue, attempt, &result));
            pairs.push((request, result.stdout));
        }
        record_fixture_batch(&mut queue, events).unwrap();
        Self {
            site,
            queue,
            attempts,
            pairs,
        }
    }

    fn originals(&self) -> Vec<&FixtureAttempt> {
        self.attempts.iter().collect()
    }
}

#[test]
fn confirms_real_pairs_in_any_order_and_preserves_a_failed_exit_after_an_echo() {
    let mut f = Recorded::new();
    f.pairs.reverse();
    let log = pack(DESCRIPTOR, &f.pairs);
    let before = f.site.bytes();
    let original = check_recorded_log(&f.queue, &f.originals(), "1", &mut log.as_slice()).unwrap();
    let report = FixtureLog::from_file(&f.site.path, "1", &mut log.as_slice()).unwrap();
    assert_eq!(report.exchange, original);
    assert_eq!(report.exchange.summary.ok, 2);
    assert_eq!(report.exchange.summary.rejected, 1);
    let rows = report
        .attempts
        .iter()
        .map(|row| (row.id.job_id, row.request_id, row.state))
        .collect::<Vec<_>>();
    assert_eq!(
        rows,
        [
            (3, 2001, State::Failed),
            (2, 1001, State::Failed),
            (1, 1, State::Succeeded)
        ]
    );
    assert!(report.attempts.iter().all(|row| row.area_registered));
    assert_eq!(f.site.bytes(), before);
    drop(f.queue);
    let mut queue = Queue::open_tracked(&f.site.path).unwrap();
    check_recorded_log(
        &queue,
        &f.attempts.iter().collect::<Vec<_>>(),
        "1",
        &mut log.as_slice(),
    )
    .unwrap();
    f.site.clean(&mut queue, f.attempts);
    let after = FixtureLog::from_file(&f.site.path, "1", &mut log.as_slice()).unwrap();
    assert!(after.attempts.iter().all(|row| !row.area_registered));
    assert_eq!(after.exchange, original);
}

#[test]
fn metadata_cannot_attest_to_opaque_bytes_the_descriptor_or_the_original_reply() {
    let mut f = Recorded::new();
    let before = f.site.bytes();
    let snapshot = TrackedSnapshot::parse(&before).unwrap();
    let mut changed = f.pairs.clone();
    changed[0].0.payload[0] = b'X';
    changed[0].1 = encode_response(
        &changed[0].0,
        &Response {
            request_id: 1,
            status: Status::Ok,
            payload: changed[0].0.payload.clone(),
        },
    );
    let mut rejected = f.pairs.clone();
    rejected[1].0.payload[3] = 0xff;
    let mut reply = f.pairs.clone();
    reply[2].1 = encode_response(
        &f.pairs[2].0,
        &Response {
            request_id: 2001,
            status: Status::Rejected,
            payload: vec![],
        },
    );
    let descriptor = String::from_utf8(DESCRIPTOR.to_vec())
        .unwrap()
        .replace("cpu_threads\t", "cpu_threads\t2");
    for log in [
        pack(DESCRIPTOR, &changed),
        pack(DESCRIPTOR, &rejected),
        pack(DESCRIPTOR, &reply),
        pack(descriptor.as_bytes(), &f.pairs),
    ] {
        snapshot
            .check_fixture_log("1", &mut log.as_slice())
            .unwrap();
        assert!(matches!(
            check_recorded_log(&f.queue, &f.originals(), "1", &mut log.as_slice()),
            Err(LogReviewError::DifferentOriginal(_))
        ));
    }
    assert_eq!(f.site.bytes(), before);
    f.site.clean(&mut f.queue, f.attempts);
}

#[test]
fn missing_repeated_or_foreign_guards_and_invalid_tails_have_no_partial_report() {
    let mut f = Recorded::new();
    let originals = f.originals();
    let before = f.site.bytes();
    let (_other_site, other, _) = Site::new();
    let bytes = pack(DESCRIPTOR, &f.pairs);
    for selected in [&originals[..2], &[], &[originals[0], originals[0]]] {
        assert!(check_recorded_log(&f.queue, selected, "1", &mut bytes.as_slice()).is_err());
    }
    let short = pack(DESCRIPTOR, &f.pairs[..2]);
    assert!(check_recorded_log(&f.queue, &originals, "1", &mut short.as_slice()).is_err());
    assert!(matches!(
        check_recorded_log(&other, &originals, "1", &mut bytes.as_slice()),
        Err(LogReviewError::Custody(_))
    ));
    let mut bad = bytes.clone();
    bad.push(0);
    assert!(matches!(
        check_recorded_log(&f.queue, &originals, "1", &mut bad.as_slice()),
        Err(LogReviewError::Input(LogReadError::Contract(
            LogError::TrailingBytes
        )))
    ));
    assert_eq!(f.site.bytes(), before);
    f.site.clean(&mut f.queue, f.attempts);
}

#[test]
fn matching_transcript_never_overrides_an_altered_output() {
    let f = Recorded::new();
    let before = f.site.bytes();
    let log = pack(DESCRIPTOR, &f.pairs);
    let echo = &f.site.echoes()[0];
    fs::write(echo, b"changed").unwrap();
    assert!(matches!(
        check_recorded_log(&f.queue, &f.originals(), "1", &mut log.as_slice()),
        Err(LogReviewError::Custody(_))
    ));
    assert_eq!(f.site.bytes(), before);
    assert_eq!(fs::read(echo).unwrap(), b"changed");
}
