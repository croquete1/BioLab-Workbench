//! Instalação de teste própria para o saldo persistente da recuperação.
use biolab_core::queue::{ProcessCleanup, Queue, QueueError, State};
use biolab_core::workspace::{TaskWorkspace, WorkspaceError};
const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;
#[cfg(any(windows, all(target_os = "linux", target_arch = "x86_64")))]
#[path = "recovery/scratch.rs"]
mod scratch;
