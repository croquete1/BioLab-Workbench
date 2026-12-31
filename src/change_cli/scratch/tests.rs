mod batch;
mod capture;

use super::*;
use biolab_core::queue::scratch::{inspect_local, ScratchQueue};
use biolab_core::workspace::TaskWorkspace;
use std::fs;
use std::io;

struct Site {
    _owner: TaskWorkspace,
    path: PathBuf,
    root: PathBuf,
}

impl Site {
    fn new(count: usize) -> Self {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-terminal").unwrap();
        let path = owner.path().join("queue");
        let root = owner.path().join("private");
        fs::create_dir(&root).unwrap();
        let mut store = ScratchQueue::create(&path, &root).unwrap();
        let keys = (1..=count + 1)
            .map(|id| format!("secret-{id}"))
            .collect::<Vec<_>>();
        let ids = store
            .submit(&keys.iter().map(String::as_str).collect::<Vec<_>>())
            .unwrap();
        let batch = ids[..count]
            .iter()
            .map(|&id| (id, b"private".as_slice()))
            .collect::<Vec<_>>();
        // A paginação ocupa as 32 parcelas. Só a preparação do estado
        // interrompido partilha capacidade com os outros testes da CLI.
        static PREPARE: std::sync::Mutex<()> = std::sync::Mutex::new(());
        {
            let _guard = PREPARE
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            store.start(&batch).unwrap();
            drop(store);
        }
        Self {
            _owner: owner,
            path,
            root,
        }
    }

    fn args(&self, decision: &[&str]) -> std::vec::IntoIter<OsString> {
        let mut values = vec![
            OsString::from("1"),
            self.path.clone().into_os_string(),
            self.root.clone().into_os_string(),
        ];
        values.extend(decision.iter().map(OsString::from));
        values.into_iter()
    }

    fn run(&self, decision: &[&str], mut reply: &[u8]) -> (u8, String) {
        let mut output = Vec::new();
        let mut errors = Vec::new();
        let code = record(
            self.args(decision),
            true,
            &mut reply,
            &mut output,
            &mut errors,
        );
        let text = String::from_utf8(output).unwrap();
        assert!(!text.contains("secret-") && !text.contains("private"));
        assert!(!text.contains(self.path.to_str().unwrap()));
        assert_eq!(errors.is_empty(), code == 0);
        (code, text)
    }

    fn pair(&self) -> Vec<u8> {
        let mut bytes = fs::read(&self.path).unwrap();
        bytes.extend_from_slice(b"===\n");
        bytes.extend(fs::read(self.path.with_extension("checkpoint.lock")).unwrap());
        bytes
    }
}

#[test]
fn confirming_the_visible_image_is_separate_from_cancelling_attempts() {
    for settle_only in [true, false] {
        let site = Site::new(1);
        let record = site.path.with_extension("checkpoint.lock");
        let prior = fs::read_to_string(&record).unwrap();
        let _prior = fs::File::open(&site.path).unwrap();
        drop(ScratchQueue::open(&site.path, &site.root).unwrap());
        let current = fs::read_to_string(&record).unwrap();
        let (_, new_frame) = current.split_once('\n').unwrap();
        fs::write(&record, format!("{prior}{new_frame}")).unwrap();
        let pending = site.pair();
        let action = ["abandon", "1/1"];
        for reply in [
            "CANCELAR 1\n",
            "CONSERVAR ANTERIOR\n",
            "CONSERVAR NOVA\nq\n",
            "CONSERVAR NOVA\n",
        ] {
            assert_eq!(site.run(&action, reply.as_bytes()).0, 4);
            assert_eq!(site.pair(), pending);
        }
        if settle_only {
            assert_eq!(site.run(&["settle"], b"CONSERVAR NOVA\n").0, 0);
            assert_eq!(fs::read_to_string(&record).unwrap(), current);
            assert!(check(site.args(&action), &mut pending.as_slice())
                .unwrap()
                .contains(r#""decision_match":"settled_only""#));
        } else {
            let (code, text) = site.run(&action, b"CONSERVAR NOVA\nCANCELAR 1\n");
            assert_eq!(code, 0);
            assert!(text.contains("1/1  Em curso → 1/1  Interrompida"));
            assert!(check(site.args(&action), &mut pending.as_slice())
                .unwrap()
                .contains(r#""decision_match":"applied""#));
        }
    }
}

#[test]
fn operator_reviews_every_page_and_can_abandon_a_subset_after_interruption() {
    let site = Site::new(MAX_SLOTS);
    let initial = site.pair();
    let interrupt = ["interrupt"];
    for answer in [
        "q\n",
        "INTERROMPER 32\n",
        "\nINTERROMPER 32",
        "\nINTERROMPER 31\n",
        "\nq\n",
        "\nINTERROMPER 32 \n",
    ] {
        assert_eq!(site.run(&interrupt, answer.as_bytes()).0, 4);
        assert_eq!(initial, site.pair());
    }
    let (status, text) = site.run(&interrupt, b"\r\nINTERROMPER 32\r\n");
    assert_eq!(status, 0);
    assert!(text.contains("32/1") && text.contains("Novas interrupções 32"));
    assert_eq!(site.run(&["abandon", "32/1", "1/1"], b"CANCELAR 2\n").0, 0);
    assert_eq!(site.run(&["cancel-waiting", "33/0"], b"CANCELAR 1\n").0, 0);
    let after = inspect_local(&site.path, &site.root).unwrap().summary;
    assert_eq!(
        (
            after.running,
            after.interrupted,
            after.cancelled,
            after.total_attempts
        ),
        (0, 30, 3, 32)
    );
}

#[test]
fn dropping_the_terminal_before_or_after_confirmation_preserves_the_correct_receipt_status() {
    struct Console(usize);
    impl Write for Console {
        fn write(&mut self, data: &[u8]) -> io::Result<usize> {
            Ok(data.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            self.0 -= 1;
            if self.0 == 0 {
                Err(io::Error::other("terminal"))
            } else {
                Ok(())
            }
        }
    }
    let site = Site::new(1);
    let initial = site.pair();
    let selection = ["abandon", "1/1"];
    for (count, expected) in [(1, 1), (2, AFTER_WRITE)] {
        let result = record(
            site.args(&selection),
            true,
            &mut b"CANCELAR 1\n".as_slice(),
            &mut Console(count),
            &mut Vec::new(),
        );
        assert_eq!(result, expected);
        let compared = check(site.args(&selection), &mut initial.as_slice()).unwrap();
        if count == 1 {
            assert_eq!(initial, site.pair());
            assert!(compared.contains(r#""decision_match":"unchanged""#));
        } else {
            assert!(compared.contains(r#""decision_match":"applied""#));
            assert_eq!(site.run(&selection, b"CANCELAR 1\n").0, 2);
        }
    }
}

#[test]
fn two_writes_are_visible_and_losing_the_race_does_not_repeat_the_change() {
    let site = Site::new(2);
    let selection = ["abandon", "2/1", "1/1"];
    let pair = site.pair();
    let (code, text) = site.run(&selection, b"q\n");
    assert_eq!(code, 4);
    assert!(text.contains("1/1  Em curso → Interrompida → Cancelada"));
    assert!(text.contains("2/1  Em curso → Interrompida → Cancelada"));
    assert_eq!(pair, site.pair());
    assert_eq!(site.run(&["interrupt"], b"INTERROMPER 2\n").0, 0);
    assert!(check(site.args(&selection), &mut pair.as_slice())
        .unwrap()
        .contains(r#""decision_match":"interrupted_only""#));
    assert_eq!(site.run(&selection, b"CANCELAR 2\n").0, 0);
    assert_eq!(site.run(&selection, b"CANCELAR 2\n").0, 2);
}
