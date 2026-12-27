use super::*;
use biolab_core::queue::{Queue, State, TrackedSnapshot};
use biolab_core::recovery_view::terminal::PAGE_SIZE;
use biolab_core::workspace::{OutputPlan, Quota, TaskWorkspace};
use std::fs;
use std::io;

struct Fixture {
    path: PathBuf,
    areas: PathBuf,
    _owner: TaskWorkspace,
}

impl Fixture {
    fn new(count: usize) -> Self {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "decision").unwrap();
        let path = owner.path().join("queue");
        let areas = owner.path().join("areas");
        fs::create_dir(&areas).unwrap();
        let mut queue = Queue::create_tracked(&path, &areas).unwrap();
        let keys = (0..count)
            .map(|id| format!("internal-{id}"))
            .collect::<Vec<_>>();
        let jobs = keys
            .iter()
            .map(|key| (key.as_str(), "private"))
            .collect::<Vec<_>>();
        queue.submit_batch(&jobs).unwrap();
        let quota = Quota {
            max_total_bytes: 0,
            max_files: 0,
            max_entries: 1,
        };
        let requests = queue
            .jobs()
            .iter()
            .map(|job| (job.clone(), OutputPlan::new(&[], quota).unwrap()))
            .collect();
        drop(queue.start_custodied_batch(&areas, requests).unwrap());
        Self {
            path,
            areas,
            _owner: owner,
        }
    }

    fn args(&self, selection: &[&str]) -> std::vec::IntoIter<OsString> {
        let mut args = vec![
            OsString::from("1"),
            self.path.clone().into_os_string(),
            self.areas.clone().into_os_string(),
        ];
        args.extend(selection.iter().map(OsString::from));
        args.into_iter()
    }

    fn bytes(&self) -> Vec<u8> {
        fs::read(&self.path).unwrap()
    }

    fn run(&self, selection: &[&str], mut reply: &[u8]) -> (u8, String) {
        let mut out = Vec::new();
        let mut errors = Vec::new();
        let code = record(
            self.args(selection),
            true,
            &mut reply,
            &mut out,
            &mut errors,
        );
        assert_eq!(code == 0, errors.is_empty());
        (code, String::from_utf8(out).unwrap())
    }
}

#[test]
fn interactive_history_requires_confirmation_and_leaves_prior_files_untouched() {
    use biolab_core::queue::history::{read_history_file, RecoveryHistory};
    let fixture = Fixture::new(2);
    let first = fixture.path.with_extension("before.tsv");
    let last = fixture.path.with_extension("after.tsv");
    let run = |options: &[&str], action: &[&str], terminal, mut answer: &[u8]| {
        let mut args = fixture.args(action).collect::<Vec<_>>();
        args.splice(1..1, options.iter().map(OsString::from));
        let mut out = Vec::new();
        let mut errors = Vec::new();
        let code = record(
            args.into_iter(),
            terminal,
            &mut answer,
            &mut out,
            &mut errors,
        );
        let text = String::from_utf8([out, errors].concat()).unwrap();
        for secret in [
            "internal",
            "private",
            "attempt-",
            first.to_str().unwrap(),
            last.to_str().unwrap(),
        ] {
            assert!(!text.contains(secret));
        }
        (code, text)
    };
    let initial = fixture.bytes();
    let action = ["interrupt"];
    let output = ["--output", first.to_str().unwrap()];
    for (terminal, answer, code) in [(false, b"INTERROMPER 2\n".as_slice(), 2), (true, b"q\n", 4)] {
        assert_eq!(run(&output, &action, terminal, answer).0, code);
        assert_eq!(fixture.bytes(), initial);
        assert!(!first.try_exists().unwrap());
    }
    let (code, message) = run(&output, &action, true, b"INTERROMPER 2\n");
    assert_eq!(code, 0, "{message}");
    assert!(message.contains("captura privada"));
    assert!(message.contains("Sem --input"));
    assert!(message.contains("Histórico guardado e conferido"));
    let interrupted = fixture.bytes();
    let preserved = read_history_file(&first).unwrap();
    let target = ["cancel", "2/1"];
    assert_eq!(run(&output, &target, true, b"CANCELAR 1\n").0, 3);
    assert_eq!(
        run(
            &["--input", first.to_str().unwrap()],
            &target,
            true,
            b"CANCELAR 1\n"
        )
        .0,
        2
    );
    assert_eq!(fixture.bytes(), interrupted);
    let options = [
        "--input",
        first.to_str().unwrap(),
        "--output",
        last.to_str().unwrap(),
    ];
    assert_eq!(run(&options, &target, true, b"CANCELAR 2\n").0, 4);
    assert_eq!(fixture.bytes(), interrupted);
    assert!(!last.try_exists().unwrap());
    assert_eq!(run(&options, &target, true, b"CANCELAR 1\n").0, 0);
    assert_eq!(read_history_file(&first).unwrap(), preserved);
    let history = RecoveryHistory::parse(&read_history_file(&last).unwrap()).unwrap();
    assert_eq!(history.steps().len(), 2);
    assert_eq!(history.attempts()[0].current, State::Interrupted);
    assert_eq!(history.attempts()[1].current, State::Cancelled);
    let mut error = Vec::new();
    assert_eq!(
        report_change_error(
            &mut error,
            ChangeError::PublishedWithoutHistory(
                biolab_core::queue::history::HistoryError::DestinationChanged
            )
        ),
        5
    );
    assert!(String::from_utf8(error).unwrap().contains("sem repetir"));
}

#[test]
fn operator_confirms_interruption_and_cancellation_one_page_at_a_time() {
    let fixture = Fixture::new(PAGE_SIZE + 1);
    let before = fixture.bytes();
    let action = &["interrupt"];
    let (code, first) = fixture.run(action, b"q\nINTERROMPER 21\n");
    assert_eq!(code, 4);
    assert_eq!(first.matches("Em curso → Interrompida").count(), PAGE_SIZE);
    assert!(!first.contains("21/1"));
    assert_eq!(fixture.bytes(), before);
    let (code, shown) = fixture.run(action, b"\r\nINTERROMPER 21\r\n");
    assert_eq!(code, 0);
    assert_eq!(
        shown.matches("Em curso → Interrompida").count(),
        PAGE_SIZE + 1
    );
    assert!(shown.contains("21/1"));
    for secret in ["private", "internal", "attempt-", "_biolab-owner"] {
        assert!(!shown.contains(secret));
    }
    let cancelled = &["cancel", "21/1", "2/1"];
    let after = fixture.bytes();
    assert_eq!(fixture.run(cancelled, b"INTERROMPER 2\n").0, 4);
    assert_eq!(fixture.bytes(), after);
    let (code, shown) = fixture.run(cancelled, b"CANCELAR 2\n");
    assert_eq!(code, 0);
    assert_eq!(shown.matches("Interrompida → Cancelada").count(), 2);
    assert!(shown.contains("21/1"));
    let snapshot = TrackedSnapshot::parse(&fixture.bytes()).unwrap();
    assert_eq!(snapshot.binding_count(), PAGE_SIZE + 1);
    for job in snapshot.jobs() {
        assert_eq!(
            job.state,
            if matches!(job.id, 2 | 21) {
                State::Cancelled
            } else {
                State::Interrupted
            }
        );
    }
}

#[test]
fn partial_ambiguous_or_abandoned_terminal_input_never_writes() {
    let fixture = Fixture::new(1);
    let before = fixture.bytes();
    for line in [
        &b""[..],
        b"q\n",
        b"\n",
        b"INTERROMPER 1",
        b"INTERROMPER 1 \n",
        b"INTERROMPER 2\n",
        b"INTERROMPER 01\n",
        b"INTERROMPER 1\0\n",
        b"CANCELAR 1\n",
        b"\xff\n",
        &[b'a'; 128],
    ] {
        assert_eq!(fixture.run(&["interrupt"], line).0, 4);
        assert_eq!(fixture.bytes(), before);
    }
    let args = fixture.args(&["interrupt"]);
    let mut broken = io::BufReader::new(crate::tests::FailingReader);
    assert_eq!(
        record(args, true, &mut broken, &mut Vec::new(), &mut Vec::new()),
        1
    );
    assert_eq!(fixture.bytes(), before);
}

struct FailingTerminal {
    fail_on_flush: usize,
    flushes: usize,
}

impl Write for FailingTerminal {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        Ok(data.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        self.flushes += 1;
        if self.flushes == self.fail_on_flush {
            return Err(io::Error::other("terminal"));
        }
        Ok(())
    }
}

#[test]
fn failure_to_display_the_proposal_blocks_writes_but_the_receipt_can_fail_after_commit() {
    let fixture = Fixture::new(1);
    let before = fixture.bytes();
    for (fail_on_flush, expected) in [(1, 1), (2, AFTER_WRITE)] {
        let mut output = FailingTerminal {
            fail_on_flush,
            flushes: 0,
        };
        let mut errors = Vec::new();
        let args = fixture.args(&["interrupt"]);
        let code = record(
            args,
            true,
            &mut b"INTERROMPER 1\n".as_slice(),
            &mut output,
            &mut errors,
        );
        assert_eq!(code, expected);
        if fail_on_flush == 1 {
            assert_eq!(fixture.bytes(), before);
        } else {
            assert!(String::from_utf8(errors).unwrap().contains("já gravadas"));
            let snapshot = TrackedSnapshot::parse(&fixture.bytes()).unwrap();
            assert_eq!(snapshot.jobs()[0].state, State::Interrupted);
            assert_eq!(snapshot.binding_count(), 1);
        }
    }
}
