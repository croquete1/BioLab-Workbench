//! Invocação local com limites de leitura e de espera do ensaio.
use crate::{finish_fixture, local_command, ChildGuard, Invocation};
use std::io::Write;
use std::path::Path;
use std::process::Command;

pub(super) fn run(command: &mut Command, payload: &[u8]) -> Invocation {
    let mut child = ChildGuard(Some(command.spawn().unwrap()));
    let mut input = child.0.as_mut().unwrap().stdin.take().unwrap();
    let data = payload.to_vec();
    let writing = std::thread::spawn(move || input.write_all(&data));
    let result = finish_fixture(child);
    let written = writing.join().unwrap();
    if result.status.success() {
        written.unwrap();
    }
    assert!(!result.stdout_over_limit);
    result
}

pub(super) fn core() -> Command {
    local_command(Path::new(env!("CARGO_BIN_EXE_biolab-core")))
}
