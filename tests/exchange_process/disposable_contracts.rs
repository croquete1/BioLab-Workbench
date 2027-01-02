use biolab_core::queue::{ProcessCleanup, State};

const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;

#[path = "contracts/disposable.rs"]
pub(crate) mod disposable;
#[path = "../../examples/support/fixture_log.rs"]
mod envelope;

mod limits {
    use crate::{finish_before, fixture_command, ChildGuard, Invocation};
    use biolab_core::{
        adapter::AdapterDescriptor, exchange::Request, exchange_io::write_request,
        workspace::TaskWorkspace,
    };
    use std::{fs, time::Duration};
    include!("contracts/probe.rs");
}
