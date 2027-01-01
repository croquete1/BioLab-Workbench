//! Instalação própria para ensaios com publicações persistentes e perda do dono.
use biolab_core::exchange::MAX_FRAME_BYTES;
use std::io::Read;
use std::path::Path;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::thread;
use std::time::{Duration, Instant};

include!("exchange_process/process.rs");

#[path = "exchange_process/disposable_contracts.rs"]
mod contracts;
