//! Perfil sintético para um único volume. Uma das 32 extensões pertence ao
//! supervisor de confiança e nunca pode ser reutilizada pela fila. A pasta
//! privada do supervisor tem o seu próprio bloqueio entre processos.
use super::{AttemptId, EchoContract, EchoQueue, Kind, Opening, ScratchError, MAX_SLOTS};
use crate::queue::{
    scratch::{
        allocation::{self, Allocation},
        check_directory,
        lease::Lease,
    },
    storage::storage_parent,
    QueueError,
};
use crate::workspace::{directory_id, inventory::FileId, WorkspaceError};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Arc;

pub const SHARED_QUEUE_SLOTS: usize = MAX_SLOTS - 1;

pub(in crate::queue::scratch) struct Shared {
    pub(super) directories: Arc<SharedDirectories>,
    issued: Option<AttemptId>,
}

/// A publicação e o dono usam a mesma observação imutável. A emissão
/// de um pedido continua privada do dono e não faz parte dessa observação.
#[derive(PartialEq, Eq)]
pub(in crate::queue) struct SharedDirectories {
    directory: PathBuf,
    parent: FileId,
    pub(in crate::queue) slots: FileId,
    pub(in crate::queue) delivery: FileId,
}

fn check_layout(root: &Path) -> Result<(), ScratchError> {
    let mut slots = false;
    let mut delivery = false;
    for entry in fs::read_dir(root).map_err(WorkspaceError::Io)? {
        match entry.map_err(WorkspaceError::Io)?.file_name().to_str() {
            Some("slots") if !slots => slots = true,
            Some("delivery") if !delivery => delivery = true,
            _ => return Err(ScratchError::UnexpectedEntry),
        }
    }
    if !slots || !delivery {
        return Err(ScratchError::UnexpectedEntry);
    }
    Ok(())
}

/// A identidade da pasta acompanha a exclusão, inclusive quando a nova
/// abertura precisa da reserva antes de poder interromper as tarefas.
pub(in crate::queue) struct DeliveryLease {
    directories: Arc<SharedDirectories>,
    _lease: Lease,
}

impl DeliveryLease {
    pub(in crate::queue) fn verify(&self) -> Result<(), ScratchError> {
        self.directories.check_locked_delivery()
    }

    pub(super) fn check_owner(&self, owner: &Shared) -> Result<(), ScratchError> {
        if owner.directories != self.directories {
            return Err(ScratchError::Selection);
        }
        self.verify()
    }
}

impl SharedDirectories {
    pub(in crate::queue) fn retain(
        &self,
    ) -> Result<[crate::workspace::ObjectReference; 3], WorkspaceError> {
        use crate::workspace::ObjectReference;
        Ok([
            ObjectReference::directory(&self.directory, self.parent)?,
            ObjectReference::directory(&self.directory.join("slots"), self.slots)?,
            ObjectReference::directory(&self.directory.join("delivery"), self.delivery)?,
        ])
    }

    fn inspect(path: &Path, root: &Path) -> Result<Self, ScratchError> {
        let directory = std::path::absolute(root).map_err(WorkspaceError::Io)?;
        let parent = directory_id(&directory)?;
        check_layout(&directory)?;
        let slots = directory_id(&directory.join("slots"))?;
        let delivery = directory_id(&directory.join("delivery"))?;
        if parent.0 != slots.0
            || parent.0 != delivery.0
            || slots == delivery
            || slots == parent
            || delivery == parent
        {
            return Err(WorkspaceError::InvalidRoot.into());
        }
        let state = std::path::absolute(path).map_err(WorkspaceError::Io)?;
        storage_parent(&state, parent)?;
        Ok(Self {
            directory,
            parent,
            slots,
            delivery,
        })
    }

    pub(in crate::queue) fn verify(&self) -> Result<(), ScratchError> {
        if directory_id(&self.directory)? != self.parent
            || directory_id(&self.directory.join("slots"))? != self.slots
            || directory_id(&self.directory.join("delivery"))? != self.delivery
        {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        check_layout(&self.directory)
    }

    pub(super) fn check_locked_delivery(&self) -> Result<(), ScratchError> {
        self.verify()?;
        check_directory(&self.directory.join("delivery"), true, std::iter::empty())
    }

    pub(in crate::queue) fn idle(
        self: &Arc<Self>,
        mut on_layout_error: impl FnMut(&ScratchError),
    ) -> Result<DeliveryLease, ScratchError> {
        let delivery = self.directory.join("delivery");
        self.verify().inspect_err(&mut on_layout_error)?;
        check_directory(&delivery, false, std::iter::empty())?;
        let lease = Lease::acquire(&delivery)?;
        self.verify().inspect_err(on_layout_error)?;
        check_directory(&delivery, true, std::iter::empty())?;
        Ok(DeliveryLease {
            directories: Arc::clone(self),
            _lease: lease,
        })
    }
}

impl Shared {
    fn inspect(path: &Path, root: &Path) -> Result<Self, ScratchError> {
        Ok(Self {
            directories: Arc::new(SharedDirectories::inspect(path, root)?),
            issued: None,
        })
    }

    pub(in crate::queue::scratch) fn verify(&self) -> Result<(), ScratchError> {
        self.directories.verify()
    }

    fn idle(
        &self,
        on_layout_error: impl FnMut(&ScratchError),
    ) -> Result<DeliveryLease, ScratchError> {
        self.directories.idle(on_layout_error)
    }

    pub(super) fn issue(&mut self, id: AttemptId) -> Result<(), ScratchError> {
        if self.issued.is_some() {
            return Err(ScratchError::Selection);
        }
        self.issued = Some(id);
        Ok(())
    }

    pub(super) fn issued_to(&self, id: AttemptId) -> bool {
        self.issued == Some(id)
    }

    pub(super) fn retire(&mut self, id: AttemptId) {
        if self.issued_to(id) {
            self.issued = None;
        }
    }
}

/// Só a localização observada. Não abrir a fila nem criar uma reserva.
pub(in crate::queue) fn shared_directories(
    path: &Path,
    root: &Path,
) -> Result<Arc<SharedDirectories>, QueueError> {
    SharedDirectories::inspect(path, root)
        .map(Arc::new)
        .map_err(|_| QueueError::BindingMismatch)
}

pub(super) fn kind(pin: &str, profile: Option<&Shared>) -> Kind {
    match profile {
        None => Kind::Echo(pin.to_owned()),
        Some(shared) => Kind::SharedEcho(pin.to_owned(), Arc::clone(&shared.directories)),
    }
}

impl EchoQueue {
    /// O chamador prepara duas pastas privadas vazias, slots e delivery,
    /// no mesmo volume. Os metadados da fila ficam fora dessa raiz.
    pub fn create_shared(
        path: &Path,
        root: &Path,
        contract: &EchoContract,
    ) -> Result<Self, ScratchError> {
        Self::acquire_shared(path, root, contract, Opening::Create)
    }

    /// Uma entrega ativa não impede rever a perda do dono. Impede reservar,
    /// emitir, confirmar ou repetir trabalho enquanto mantém o bloqueio.
    pub fn open_shared(
        path: &Path,
        root: &Path,
        contract: &EchoContract,
    ) -> Result<Self, ScratchError> {
        Self::acquire_shared(path, root, contract, Opening::Existing)
    }

    pub(super) fn acquire_shared(
        path: &Path,
        root: &Path,
        contract: &EchoContract,
        opening: Opening<'_>,
    ) -> Result<Self, ScratchError> {
        let shared = Shared::inspect(path, root)?;
        let _idle = if matches!(opening, Opening::Create) {
            Some(shared.idle(|_| {})?)
        } else {
            None
        };
        let slots = shared.directories.directory.join("slots");
        let expected = shared.directories.slots;
        let queue = Self::acquire(path, &slots, contract, opening, Some(shared))?;
        if queue.store.queue.tracking().map(|t| t.root) != Some(expected) {
            return Err(QueueError::BindingMismatch.into());
        }
        Ok(queue)
    }

    /// O trabalhador recebeu um prefixo. Voltar a medir antes de conceder
    /// o resto, enquanto a pasta de entrega ainda pertence ao supervisor.
    pub(super) fn check_shared_capacity(
        &mut self,
        delivery: Allocation,
    ) -> Result<(), ScratchError> {
        let shared = self.shared.as_ref().ok_or(ScratchError::Selection)?;
        let directories = &shared.directories;
        self.store.check_capacity(&Default::default())?;
        // Uma falha ou pânico durante a medição invalida esta abertura.
        self.store.queue.reopen_required = true;
        let ids = self
            .store
            .slots
            .values()
            .map(|slot| slot.identity())
            .collect::<Result<Vec<_>, _>>()?;
        allocation::joint(
            &ids,
            delivery,
            directories.parent,
            [directories.slots, directories.delivery],
        )?;
        #[cfg(windows)]
        {
            let meter = self
                .store
                .meter
                .ok_or(ScratchError::AllocationUnconfirmed)?;
            let report = meter(&directories.directory.join("delivery"))
                .map_err(|_| ScratchError::AllocationUnconfirmed)?;
            if report.as_slice() != [delivery] {
                return Err(ScratchError::AllocationUnconfirmed);
            }
        }
        #[cfg(not(windows))]
        directories.check_locked_delivery()?;
        #[cfg(windows)]
        directories.verify()?;
        self.store.queue.reopen_required = false;
        self.store.check()
    }

    pub(super) fn idle(&mut self) -> Result<Option<DeliveryLease>, ScratchError> {
        self.shared
            .as_ref()
            .map(|shared| shared.idle(|error| self.store.note_layout_error(error)))
            .transpose()
    }
}

#[cfg(test)]
fn test_site() -> (
    crate::workspace::TaskWorkspace,
    PathBuf,
    PathBuf,
    EchoContract,
) {
    let owner =
        crate::workspace::TaskWorkspace::create(&std::env::temp_dir(), "shared-proof").unwrap();
    let root = owner.path().join("shared");
    let path = owner.path().join("queue");
    fs::create_dir(&root).unwrap();
    fs::create_dir(root.join("slots")).unwrap();
    fs::create_dir(root.join("delivery")).unwrap();
    let contract = EchoContract::parse("1", super::PINNED, super::PINNED).unwrap();
    (owner, root, path, contract)
}

#[cfg(test)]
fn replace_delivery(path: &Path) -> std::io::Result<()> {
    let delivery = path.with_file_name("shared").join("delivery");
    fs::rename(&delivery, path.with_file_name("saved"))?;
    fs::create_dir(delivery)
}

#[test]
fn a_changed_shared_binding_before_prepare_cannot_be_used_even_after_restoration() {
    let (_owner, root, path, contract) = test_site();
    let mut echo = EchoQueue::create_shared(&path, &root, &contract).unwrap();
    echo.submit(&["first", "second"]).unwrap();
    let visible = fs::read(&path).unwrap();
    let record = path.with_extension("checkpoint.lock");
    let original = fs::read(&record).unwrap();
    let waiting = AttemptId {
        job_id: 1,
        attempt: 0,
    };

    // Intercalar a troca entre as duas etapas reais de cancel_waiting.
    echo.store.check().unwrap();
    replace_delivery(&path).unwrap();
    let outcome = echo
        .store
        .cancel_selected(std::iter::once(waiting), super::State::Queued);
    assert!(matches!(
        outcome,
        Err(ScratchError::Queue(QueueError::BindingMismatch))
    ));
    assert_eq!(fs::read(&record).unwrap(), original);
    assert_eq!(fs::read(&path).unwrap(), visible);
    fs::remove_dir(root.join("delivery")).unwrap();
    fs::rename(path.with_file_name("saved"), root.join("delivery")).unwrap();
    assert!(matches!(
        echo.cancel_waiting(&[waiting]),
        Err(ScratchError::Queue(QueueError::ReopenRequired))
    ));
    assert_eq!(fs::read(&record).unwrap(), original);
    assert_eq!(fs::read(&path).unwrap(), visible);
    drop(echo);
    let mut fresh = EchoQueue::open_shared(&path, &root, &contract).unwrap();
    fresh.cancel_waiting(&[waiting]).unwrap();
    assert_eq!(fresh.jobs()[0].state, super::State::Cancelled);
    assert_eq!(fresh.jobs()[1].state, super::State::Queued);
}

#[test]
fn changed_delivery_during_sync_preserves_both_images_until_a_fresh_reopening() {
    use crate::queue::scratch::{review_local_publication, review_reopening, Publication};
    let (_owner, root, path, contract) = test_site();
    let delivery = root.join("delivery");
    let mut store = EchoQueue::create_shared(&path, &root, &contract).unwrap();
    store.submit(&["first", "second"]).unwrap();
    store.store.queue.sync_directory = replace_delivery;
    let waiting = AttemptId {
        job_id: 1,
        attempt: 0,
    };
    assert!(matches!(
        store.cancel_waiting(&[waiting]),
        Err(ScratchError::Queue(QueueError::DurabilityUncertain(_)))
    ));
    let visible = fs::read(&path).unwrap();
    let witness = path.with_extension("checkpoint.lock");
    let pending = fs::read(&witness).unwrap();
    assert!(store.submit(&["third"]).is_err());
    drop(store);
    assert!(review_reopening(&path, &root).is_err());
    assert!(EchoQueue::open_shared(&path, &root, &contract).is_err());
    assert_eq!(fs::read(&witness).unwrap(), pending);
    assert_eq!(fs::read(&path).unwrap(), visible);
    fs::remove_dir(&delivery).unwrap();
    fs::rename(path.with_file_name("saved"), &delivery).unwrap();
    let review = review_reopening(&path, &root).unwrap();
    let summary = review.publication().summary;
    assert_eq!(summary.publication, Publication::After);
    assert_eq!((summary.cancelled, summary.queued), (1, 1));
    let mut fresh = EchoQueue::open_reviewed(review, &contract).unwrap();
    assert!(fresh.cancel_waiting(&[waiting]).is_err());
    drop(fresh);
    assert_eq!(fs::read(&path).unwrap(), visible);
    assert_ne!(fs::read(&witness).unwrap(), pending);
    let summary = review_local_publication(&path, &root).unwrap().summary;
    assert_eq!(summary.publication, Publication::Settled);
    assert_eq!((summary.cancelled, summary.queued), (1, 1));
}

#[test]
fn reopening_rechecks_the_shared_delivery_directory_after_claiming_slots() {
    use crate::queue::{scratch::ScratchDirectory, Queue};
    let (owner, root, path, contract) = test_site();
    let slots = root.join("slots");
    let delivery = root.join("delivery");
    drop(EchoQueue::create_shared(&path, &root, &contract).unwrap());
    let shared = Shared::inspect(&path, &root).unwrap();
    let mut directory = ScratchDirectory::new(&slots).unwrap();
    directory.shared = Some(&shared);
    let expected = kind(&contract.descriptor.artifact_sha256, Some(&shared));
    let visible = fs::read(&path).unwrap();
    let witness = fs::read(path.with_extension("checkpoint.lock")).unwrap();
    let saved = owner.path().join("saved");
    let changed = Queue::reopen_scratch(&path, &directory, expected, || {
        let lease = directory.claim()?;
        replace_delivery(&path).unwrap();
        Ok(lease)
    });
    assert!(matches!(
        changed,
        Err(ScratchError::Storage(WorkspaceError::IdentityChanged))
    ));
    assert!(fs::read_dir(&slots).unwrap().next().is_none());
    assert!(saved.exists() && delivery.exists());
    assert_eq!(fs::read(&path).unwrap(), visible);
    assert_eq!(
        fs::read(path.with_extension("checkpoint.lock")).unwrap(),
        witness
    );
}
