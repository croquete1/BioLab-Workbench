//! Perfil sintético para um único volume. Uma das 32 extensões pertence ao
//! supervisor de confiança e nunca pode ser reutilizada pela fila. A pasta
//! privada do supervisor tem o seu próprio bloqueio entre processos.
use super::{AttemptId, EchoContract, EchoQueue, Kind, Opening, ScratchError, MAX_SLOTS};
use crate::queue::{
    scratch::{check_directory, lease::Lease},
    storage::storage_parent,
    QueueError,
};
use crate::workspace::{directory_id, inventory::FileId, WorkspaceError};
use std::fs;
use std::path::{Path, PathBuf};

pub const SHARED_QUEUE_SLOTS: usize = MAX_SLOTS - 1;

pub(in crate::queue::scratch) struct Shared {
    directory: PathBuf,
    parent: FileId,
    slots: FileId,
    pub(super) delivery: FileId,
    issued: Option<AttemptId>,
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

impl Shared {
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
            issued: None,
        })
    }

    pub(in crate::queue::scratch) fn verify(&self) -> Result<(), ScratchError> {
        if directory_id(&self.directory)? != self.parent
            || directory_id(&self.directory.join("slots"))? != self.slots
            || directory_id(&self.directory.join("delivery"))? != self.delivery
        {
            return Err(WorkspaceError::IdentityChanged.into());
        }
        check_layout(&self.directory)
    }

    pub(super) fn idle(&self) -> Result<Lease, ScratchError> {
        let delivery = self.directory.join("delivery");
        self.verify()?;
        check_directory(&delivery, false, std::iter::empty())?;
        let lease = Lease::acquire(&delivery)?;
        self.verify()?;
        check_directory(&delivery, true, std::iter::empty())?;
        Ok(lease)
    }

    pub(super) fn issue(&mut self, id: AttemptId) -> Result<(), ScratchError> {
        if self.issued.is_some() {
            return Err(ScratchError::Selection);
        }
        self.issued = Some(id);
        Ok(())
    }

    pub(super) fn retire(&mut self, id: AttemptId) {
        if self.issued == Some(id) {
            self.issued = None;
        }
    }
}

/// Só os identificadores observados. Não abrir a fila nem criar uma reserva.
pub(in crate::queue) fn shared_directories(
    path: &Path,
    root: &Path,
) -> Result<(FileId, FileId), QueueError> {
    let shared = Shared::inspect(path, root).map_err(|_| QueueError::BindingMismatch)?;
    Ok((shared.slots, shared.delivery))
}

pub(super) fn kind(pin: &str, profile: Option<&Shared>) -> Kind {
    match profile {
        None => Kind::Echo(pin.to_owned()),
        Some(shared) => Kind::SharedEcho(pin.to_owned(), shared.delivery.1),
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
            Some(shared.idle()?)
        } else {
            None
        };
        let slots = shared.directory.join("slots");
        let expected = shared.slots;
        let queue = Self::acquire(path, &slots, contract, opening, Some(shared))?;
        if queue.store.queue.tracking().map(|t| t.root) != Some(expected) {
            return Err(QueueError::BindingMismatch.into());
        }
        Ok(queue)
    }

    pub(super) fn idle(&self) -> Result<Option<Lease>, ScratchError> {
        self.shared.as_ref().map(Shared::idle).transpose()
    }
}

#[test]
fn reopening_rechecks_the_shared_delivery_directory_after_claiming_slots() {
    use crate::queue::{scratch::ScratchDirectory, Queue};
    use crate::workspace::TaskWorkspace;
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "late-delivery").unwrap();
    let root = owner.path().join("shared");
    let path = owner.path().join("queue");
    let slots = root.join("slots");
    let delivery = root.join("delivery");
    fs::create_dir(&root).unwrap();
    fs::create_dir(&slots).unwrap();
    fs::create_dir(&delivery).unwrap();
    let contract = EchoContract::parse("1", super::PINNED, super::PINNED).unwrap();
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
        fs::rename(&delivery, &saved).unwrap();
        fs::create_dir(&delivery).unwrap();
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
