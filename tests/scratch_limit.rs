//! O teto completo requer uma instalação sem dívida de outros cenários.
//! Todas as filas abaixo partilham a mesma instalação e o mesmo saldo.
#![cfg(any(windows, all(target_os = "linux", target_arch = "x86_64")))]
mod scratch {
    use biolab_core::queue::scratch::{
        Finish, ScratchError, ScratchQueue, MAX_RESERVED_BYTES, MAX_SLOTS,
    };
    use biolab_core::queue::{ProcessCleanup, State};
    use biolab_core::workspace::{TaskWorkspace, WorkspaceError};
    use std::{fs, path::PathBuf};
    const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;
    include!("fixtures/scratch_site.rs");

    #[test]
    fn the_aggregate_ceiling_precedes_start_and_capacity_returns_after_cancellation() {
        let site = Site::new();
        let mut store = site.create();
        let names = (0..=MAX_SLOTS)
            .map(|id| format!("k-{id}"))
            .collect::<Vec<_>>();
        let ids = store
            .submit(&names.iter().map(String::as_str).collect::<Vec<_>>())
            .unwrap();
        let requests = ids
            .iter()
            .map(|&id| (id, b"fixture".as_slice()))
            .collect::<Vec<_>>();
        let before = site.bytes();
        assert!(matches!(
            store.start(&requests),
            Err(ScratchError::Storage(WorkspaceError::QuotaExceeded))
        ));
        assert_eq!(site.bytes(), before);
        let refs = store.start(&requests[..MAX_SLOTS]).unwrap();
        assert_eq!(store.reserved_bytes(), MAX_RESERVED_BYTES);
        let waiting = site.bytes();
        let other = Site::new();
        let mut second = other.create();
        second.submit(&["first", "second"]).unwrap();
        let unchanged = other.bytes();
        let pair = [(1, b"".as_slice()), (2, b"".as_slice())];
        assert!(second.start(&pair[..1]).is_err());
        assert_eq!(other.bytes(), unchanged);
        other.idle();
        assert!(store.start(&requests[MAX_SLOTS..]).is_err());
        assert_eq!(site.bytes(), waiting);
        store.finish(&refs[0], Finish::Cancelled, EMPTY).unwrap();
        assert!(second.start(&pair).is_err());
        assert_eq!(other.bytes(), unchanged);
        other.idle();
        let third_site = Site::new();
        let mut third = third_site.create();
        third.submit(&["other"]).unwrap();
        let gate = std::sync::Barrier::new(2);
        let (left, right) = std::thread::scope(|scope| {
            let first = scope.spawn(|| {
                gate.wait();
                second.start(&pair[..1])
            });
            gate.wait();
            let other = third.start(&pair[..1]);
            (first.join().unwrap(), other)
        });
        let (winner, active) = match (left, right) {
            (Ok(items), Err(ScratchError::Storage(WorkspaceError::QuotaExceeded))) => {
                (&mut second, items)
            }
            (Err(ScratchError::Storage(WorkspaceError::QuotaExceeded)), Ok(items)) => {
                (&mut third, items)
            }
            _ => panic!("a última parcela exige um único vencedor"),
        };
        assert_eq!(
            store.reserved_bytes() + winner.reserved_bytes(),
            MAX_RESERVED_BYTES
        );
        assert!(store.start(&requests[MAX_SLOTS..]).is_err());
        winner.finish(&active[0], Finish::Cancelled, EMPTY).unwrap();
        store.start(&requests[MAX_SLOTS..]).unwrap();
        assert_eq!(store.reserved_bytes(), MAX_RESERVED_BYTES);
        drop(store);
        site.empty();
        let reopened = site.open();
        assert_eq!(
            reopened
                .jobs()
                .iter()
                .filter(|j| j.state == State::Interrupted)
                .count(),
            MAX_SLOTS
        );
    }
}
