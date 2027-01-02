//! Instalação de teste própria para o saldo persistente da recuperação.
#[path = "recovery/common.rs"]
mod common;
use common::{plan, EMPTY, QUOTA};
#[path = "recovery/tracked.rs"]
mod tracked;
