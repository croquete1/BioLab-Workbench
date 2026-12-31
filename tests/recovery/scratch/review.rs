#[path = "review/batch.rs"]
mod batch;
#[path = "review/capture.rs"]
mod capture;
#[path = "review/session.rs"]
mod session;

use super::{ProcessCleanup, QueueError, ScratchError, ScratchQueue, Site, State};
use biolab_core::queue::scratch::{
    echo::{EchoContract, EchoQueue},
    review_reopening, Publication, ScratchReopeningReview,
};
use biolab_core::recovery::AttemptId;
use std::fs;

impl Site {
    fn review(&self) -> ScratchReopeningReview {
        review_reopening(&self.path, &self.root).unwrap()
    }

    fn pair(&self) -> (Vec<u8>, Vec<u8>) {
        (
            self.bytes(),
            fs::read(self.path.with_extension("checkpoint.lock")).unwrap(),
        )
    }

    fn running() -> Self {
        let site = Self::new();
        let mut store = site.create();
        store.submit(&["first", "waiting"]).unwrap();
        store.start(&[(1, b"private")]).unwrap();
        drop(store);
        site
    }
}

#[cfg(windows)]
mod measure {
    use biolab_core::queue::scratch::{allocation::Allocation, MAX_SLOTS};
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/observe_slots.rs"
    ));
}

fn contract() -> EchoContract {
    const DESCRIPTOR: &[u8] = include_bytes!("../../fixtures/adapter-bounded-v1.tsv");
    let contract = EchoContract::parse("1", DESCRIPTOR, DESCRIPTOR).unwrap();
    #[cfg(windows)]
    let contract = contract.with_windows_meter(measure::sample);
    contract
}

fn shared_site() -> (Site, EchoContract, EchoQueue) {
    let site = Site::new();
    fs::create_dir(site.root.join("slots")).unwrap();
    fs::create_dir(site.root.join("delivery")).unwrap();
    let contract = contract();
    let mut store = EchoQueue::create_shared(&site.path, &site.root, &contract).unwrap();
    store.submit(&["first", "second"]).unwrap();
    (site, contract, store)
}

#[test]
fn reopening_checks_the_whole_publication_including_a_nonvisible_record() {
    let _capacity = crate::scratch::capacity();
    let site = Site::running();
    let (state, checkpoint) = site.pair();
    let original = [state.as_slice(), b"===\n", &checkpoint].concat();
    let review = site.review();
    review.require_publication(&original).unwrap();
    // Mesmas contagens. Mudar só uma chave no registo apresentado ao dono.
    let mut other = original.clone();
    let at = other.windows(7).rposition(|key| key == b"waiting").unwrap();
    assert!(at > state.len());
    other[at] = b'W';
    for wrong in [&other[..], &original[..state.len()], &original[1..], &[]] {
        assert!(matches!(
            review.require_publication(wrong),
            Err(QueueError::DocumentChanged)
        ));
    }
    assert_eq!(site.pair(), (state, checkpoint));
    let stale = site.review();
    drop(ScratchQueue::open_reviewed(review).unwrap());
    assert!(stale.require_publication(&original).is_err());
    assert!(site.review().require_publication(&original).is_err());
}

#[test]
fn shared_metadata_loses_its_opening_when_delivery_is_replaced() {
    let _capacity = crate::scratch::capacity();
    for operation in ["submit", "duplicate", "cancel", "start"] {
        let (site, contract, mut store) = shared_site();
        let original = site.pair();
        let delivery = site.root.join("delivery");
        let saved = site.path.with_extension("original");
        fs::rename(&delivery, &saved).unwrap();
        fs::create_dir(&delivery).unwrap();
        let waiting = AttemptId {
            job_id: 1,
            attempt: 0,
        };
        let refused = match operation {
            "submit" => store.submit(&["new"]).is_err(),
            "duplicate" => store.submit(&["first"]).is_err(),
            "cancel" => store.cancel_waiting(&[waiting]).is_err(),
            "start" => store.start(&[1]).is_err(),
            _ => unreachable!(),
        };
        assert!(refused, "{operation}");
        assert_eq!(site.pair(), original, "{operation}");
        assert_eq!(store.jobs().len(), 2);
        assert!(store.jobs().iter().all(|job| job.state == State::Queued));
        assert!(fs::read_dir(&delivery).unwrap().next().is_none());
        assert!(fs::read_dir(&saved).unwrap().next().is_none());
        fs::remove_dir(&delivery).unwrap();
        fs::rename(&saved, &delivery).unwrap();
        assert!(
            matches!(
                store.submit(&["first"]),
                Err(ScratchError::Queue(QueueError::ReopenRequired))
            ),
            "{operation}"
        );
        assert_eq!(site.pair(), original);
        drop(store);
        let mut fresh = EchoQueue::open_reviewed(site.review(), &contract).unwrap();
        assert_eq!(fresh.submit(&["first", "third"]).unwrap(), [1, 3]);
    }
}

#[test]
fn shared_layout_change_stops_a_batch_but_metadata_remains_available_during_delivery() {
    let _capacity = crate::scratch::capacity();
    let (site, contract, mut store) = shared_site();
    let original = site.pair();
    let waiting = [
        AttemptId {
            job_id: 1,
            attempt: 0,
        },
        AttemptId {
            job_id: 2,
            attempt: 0,
        },
    ];
    let busy = site.root.join("delivery").join("preserve");
    fs::write(&busy, b"private").unwrap();
    assert!(store.start(&[1]).is_err());
    assert_eq!(store.submit(&["first"]).unwrap(), [1]);
    let extra = site.root.join("unexpected");
    fs::write(&extra, b"foreign").unwrap();
    assert!(store.cancel_waiting(&waiting).is_err());
    assert_eq!(site.pair(), original);
    assert_eq!(fs::read(&extra).unwrap(), b"foreign");
    fs::remove_file(extra).unwrap();
    assert_eq!(store.submit(&["second"]).unwrap(), [2]);
    assert_eq!(site.pair(), original);
    drop(store);
    let mut fresh = EchoQueue::open_reviewed(site.review(), &contract).unwrap();
    fresh.cancel_waiting(&waiting).unwrap();
    assert!(fresh.jobs().iter().all(|job| job.state == State::Cancelled));
    assert_eq!(fs::read(&busy).unwrap(), b"private");
}

#[test]
fn a_second_owner_can_recover_but_an_older_review_cannot_interrupt_the_new_attempt() {
    let _capacity = crate::scratch::capacity();
    let site = Site::running();
    let old = site.review();
    assert_eq!(old.publication().summary.publication, Publication::Settled);
    assert_eq!(old.publication().summary.running, 1);
    assert_eq!(old.pending().len(), 1);
    assert_eq!(old.pending()[0].state, State::Running);
    assert_eq!(old.pending()[0].attempt, 1);
    let busy = site.review();
    let mut store = ScratchQueue::open_reviewed(site.review()).unwrap();
    assert_eq!(store.jobs()[0].state, State::Interrupted);
    assert_eq!(store.reserved_bytes(), 0);
    assert!(matches!(
        ScratchQueue::open_reviewed(busy),
        Err(ScratchError::Queue(QueueError::Locked))
    ));
    assert!(matches!(
        review_reopening(&site.path, &site.root),
        Err(QueueError::Locked)
    ));
    let decision = store
        .review(AttemptId {
            job_id: 1,
            attempt: 1,
        })
        .unwrap();
    assert!(store
        .retry(&[(&decision, ProcessCleanup::Unconfirmed)])
        .is_err());
    store
        .retry(&[(&decision, ProcessCleanup::ConfirmedEmpty)])
        .unwrap();
    store.start(&[(1, b"second")]).unwrap();
    drop(store);

    let current = site.pair();
    let modified = fs::metadata(&site.root).unwrap().modified().unwrap();
    assert!(matches!(
        ScratchQueue::open_reviewed(old),
        Err(ScratchError::Queue(QueueError::DocumentChanged))
    ));
    assert_eq!(site.pair(), current);
    assert_eq!(
        fs::metadata(&site.root).unwrap().modified().unwrap(),
        modified
    );
    site.empty();
    let fresh = site.review();
    assert_eq!(fresh.pending()[0].attempt, 2);
    assert_eq!(fresh.pending()[0].state, State::Running);
    let result = ScratchQueue::open_reviewed(fresh).unwrap();
    assert_eq!(result.jobs()[0].attempts, 2);
    assert_eq!(result.jobs()[0].state, State::Interrupted);
    assert_eq!(result.jobs()[1].state, State::Queued);
}

#[test]
fn replacing_any_original_with_equal_bytes_requires_a_fresh_local_review() {
    let _capacity = crate::scratch::capacity();
    let site = Site::running();
    let original = site.pair();
    let saved = site.path.with_extension("saved");
    for path in [
        site.path.clone(),
        site.path.with_extension("checkpoint.lock"),
        site.path.with_extension("lock"),
    ] {
        let review = site.review();
        fs::rename(&path, &saved).unwrap();
        fs::copy(&saved, &path).unwrap();
        assert!(ScratchQueue::open_reviewed(review).is_err());
        assert_eq!(site.pair(), original);
        assert_eq!(fs::read(&path).unwrap(), fs::read(&saved).unwrap());
        site.empty();
        fs::remove_file(&path).unwrap();
        fs::rename(&saved, &path).unwrap();
    }
    let review = site.review();
    fs::rename(&site.root, &saved).unwrap();
    fs::create_dir(&site.root).unwrap();
    assert!(ScratchQueue::open_reviewed(review).is_err());
    assert!(saved.exists() && site.root.exists());
    assert_eq!(site.pair(), original);
}

#[test]
fn equal_counts_and_pending_attempts_do_not_cover_a_changed_key_or_slot_listing() {
    let _capacity = crate::scratch::capacity();
    let site = Site::running();
    let review = site.review();
    for file in [
        site.path.clone(),
        site.path.with_extension("checkpoint.lock"),
    ] {
        let before = fs::read_to_string(&file).unwrap();
        let after = before.replace("waiting", "changed");
        assert_ne!(before, after);
        fs::write(file, after).unwrap();
    }
    let new = site.review();
    assert_eq!(review.publication(), new.publication());
    assert_eq!(review.pending(), new.pending());
    let changed = site.pair();
    assert!(matches!(
        ScratchQueue::open_reviewed(review),
        Err(ScratchError::Queue(QueueError::DocumentChanged))
    ));
    let entry = site.root.join("preserve");
    fs::write(&entry, b"private").unwrap();
    let occupied = site.review();
    assert!(ScratchQueue::open_reviewed(new).is_err());
    assert_eq!(fs::read(&entry).unwrap(), b"private");
    fs::remove_file(&entry).unwrap();
    assert!(ScratchQueue::open_reviewed(occupied).is_err());
    assert_eq!(site.pair(), changed);
    site.empty();
    let store = ScratchQueue::open_reviewed(site.review()).unwrap();
    assert_eq!(store.jobs()[0].state, State::Interrupted);
    assert_eq!(store.jobs()[1].key, "changed");
}

#[test]
fn echo_review_keeps_the_profile_and_requires_unchanged_shared_observations() {
    let _capacity = crate::scratch::capacity();
    let contract = contract();
    let plain = Site::running();
    let before = plain.pair();
    assert!(EchoQueue::open_reviewed(plain.review(), &contract).is_err());
    assert_eq!(plain.pair(), before);
    for shared in [false, true] {
        let site = Site::new();
        let mut echo = if shared {
            fs::create_dir(site.root.join("slots")).unwrap();
            fs::create_dir(site.root.join("delivery")).unwrap();
            EchoQueue::create_shared(&site.path, &site.root, &contract).unwrap()
        } else {
            EchoQueue::create(&site.path, &site.root, &contract).unwrap()
        };
        echo.submit(&["first"]).unwrap();
        drop(echo);
        let current = site.pair();
        assert!(ScratchQueue::open_reviewed(site.review()).is_err());
        let stale = site.review();
        assert!(stale.publication().summary.echo);
        assert_eq!(stale.publication().summary.shared, shared);
        let mut echo = EchoQueue::open_reviewed(site.review(), &contract).unwrap();
        assert_eq!(site.pair(), current);
        echo.submit(&["second"]).unwrap();
        drop(echo);
        let changed = site.pair();
        assert!(EchoQueue::open_reviewed(stale, &contract).is_err());
        if shared {
            let idle = site.review();
            let late = site.root.join("delivery").join("preserve");
            fs::write(&late, b"private").unwrap();
            assert!(EchoQueue::open_reviewed(idle, &contract).is_err());
            let occupied = site.review();
            assert_eq!(
                occupied.publication().local.unwrap().delivery_has_entries,
                Some(true)
            );
            let mut queue = EchoQueue::open_reviewed(occupied, &contract).unwrap();
            assert!(queue.start(&[1]).is_err());
            assert_eq!(fs::read(&late).unwrap(), b"private");
        }
        assert_eq!(site.pair(), changed);
    }
}
