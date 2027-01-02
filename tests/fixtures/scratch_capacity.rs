//! Quatro grupos de oito parcelas para os cenários pequenos.
//! Quem usa o teto inteiro adquire os quatro sempre pela mesma ordem.
//! A coordenação local inclui ensaios que delegam as reservas noutro processo.
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Mutex, MutexGuard, PoisonError};

static GROUPS: [Mutex<()>; 4] = [const { Mutex::new(()) }; 4];

fn hold(group: &'static Mutex<()>) -> MutexGuard<'static, ()> {
    group.lock().unwrap_or_else(PoisonError::into_inner)
}

pub(crate) fn capacity() -> MutexGuard<'static, ()> {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    hold(&GROUPS[NEXT.fetch_add(1, Ordering::Relaxed) % GROUPS.len()])
}

pub(crate) fn full() -> [MutexGuard<'static, ()>; 4] {
    std::array::from_fn(|i| hold(&GROUPS[i]))
}
