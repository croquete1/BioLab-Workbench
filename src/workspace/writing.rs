//! Escrita exclusiva do produtor cooperante. A raiz e os seus antecessores
//! exigem proteção externa contra mutações concorrentes e montagens internas.

use super::removal::{Entry, Inventory};
use super::{
    add_bytes, create_private_dir, directory_id, is_real_dir, Output, OutputPlan, TaskWorkspace,
    WorkspaceError,
};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

/// Esta prova só circula em memória. A ausência isolada de um caminho nunca
/// demonstra remoção. A raiz deve continuar a ser a da criação da tentativa.
pub(crate) struct RemovalSite {
    path: PathBuf,
    parent_id: (u64, u64),
    revoked: AtomicBool,
}

impl RemovalSite {
    fn verify_parent(&self) -> Result<(), WorkspaceError> {
        let parent = self.path.parent().ok_or(WorkspaceError::InvalidRoot)?;
        if self.revoked.load(Ordering::Acquire) || directory_id(parent)? != self.parent_id {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(())
    }

    pub(crate) fn still_absent(&self) -> bool {
        if self.verify_parent().is_ok()
            && matches!(fs::symlink_metadata(&self.path), Err(e) if e.kind() == io::ErrorKind::NotFound)
        {
            return true;
        }
        // A revogação atinge todas as confirmações desta mesma remoção.
        self.revoked.store(true, Ordering::Release);
        false
    }
}

#[derive(PartialEq, Eq)]
enum Phase {
    Active,
    WriteUnconfirmed,
    Finished,
    Discarded,
    Released,
}

pub(crate) struct Custody {
    site: Arc<RemovalSite>,
    inventory: Inventory,
    phase: Phase,
}

impl Custody {
    pub(crate) fn root_id(&self) -> super::inventory::FileId {
        self.site.parent_id
    }

    pub(crate) fn new(work: &TaskWorkspace, plan: &OutputPlan) -> Result<Self, WorkspaceError> {
        work.verify_location()?;
        let site = Arc::new(RemovalSite {
            path: work.path.clone(),
            parent_id: directory_id(&work.root)?,
            revoked: AtomicBool::new(false),
        });
        let inventory = Inventory::capture(work, plan)?;
        if !inventory.entries.is_empty() {
            return Err(WorkspaceError::ForbiddenEntry);
        }
        Ok(Self {
            site,
            inventory,
            phase: Phase::Active,
        })
    }

    fn verify(&self, work: &TaskWorkspace, plan: &OutputPlan) -> Result<Inventory, WorkspaceError> {
        self.site.verify_parent()?;
        if self.site.path != work.path || work.removed()? {
            return Err(WorkspaceError::IdentityChanged);
        }
        let current = Inventory::capture(work, plan)?;
        if self.inventory != current {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(current)
    }

    pub(crate) fn begin<'a>(
        &'a mut self,
        work: &'a TaskWorkspace,
        plan: &'a OutputPlan,
        relative: &str,
        declared: u64,
    ) -> Result<PendingWrite<'a>, WorkspaceError> {
        if self.phase != Phase::Active {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        self.inventory.check_budget(plan, relative, declared)?;
        self.verify(work, plan)?;

        // Armar antes de qualquer mutação. Abandonar o escritor, mesmo por
        // pânico, não permite recomeçar ou emitir uma prova de retoma.
        self.phase = Phase::WriteUnconfirmed;
        self.inventory.create_parents(work, relative)?;
        let path = work.path.join(relative);
        let file = create_exclusive(&path)?;
        let entry = Entry {
            id: handle_id(&file)?,
            bytes: Some(0),
        };
        entry.verify(&path)?;
        self.inventory.entries.insert(relative.to_owned(), entry);
        self.verify(work, plan)?;
        Ok(PendingWrite {
            custody: self,
            work,
            plan,
            relative: relative.to_owned(),
            file,
            declared,
        })
    }

    pub(crate) fn can_recover(&self) -> Result<(), WorkspaceError> {
        match self.phase {
            Phase::Active | Phase::Released => Ok(()),
            Phase::WriteUnconfirmed => Err(WorkspaceError::WriteUnconfirmed),
            Phase::Finished | Phase::Discarded => Err(WorkspaceError::IdentityChanged),
        }
    }

    /// No percurso por caminho, as saídas só são conhecidas no fim.
    /// Manter a verificação do marcador inicial e a mesma prova de remoção.
    pub(crate) fn release_external(
        &self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<Arc<RemovalSite>, WorkspaceError> {
        self.site.verify_parent()?;
        self.inventory.verify_root(work)?;
        work.finish_observed(plan)?;
        if !self.site.still_absent() {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(Arc::clone(&self.site))
    }

    fn remove(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        let inventory = self.verify(work, plan)?;
        self.phase = Phase::Finished;
        work.remove_inventory(inventory)?;
        if !self.site.still_absent() {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(())
    }

    pub(crate) fn finish(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        self.remove(work, plan)?;
        self.phase = Phase::Discarded;
        Ok(())
    }

    pub(crate) fn check_discard(
        &self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        match self.phase {
            Phase::Active | Phase::WriteUnconfirmed => self.verify(work, plan).map(drop),
            Phase::Discarded | Phase::Released => self.verify_released(work),
            Phase::Finished => Err(WorkspaceError::IdentityChanged),
        }
    }

    /// Conservar a prova local em caso de falha de publicação da fila. Uma
    /// remoção parcial fica em Finished e nunca aceita um novo inventário.
    pub(crate) fn discard(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<Arc<RemovalSite>, WorkspaceError> {
        match self.phase {
            Phase::Active | Phase::WriteUnconfirmed => self.finish(work, plan)?,
            Phase::Discarded | Phase::Released => self.verify_released(work)?,
            Phase::Finished => return Err(WorkspaceError::IdentityChanged),
        }
        Ok(Arc::clone(&self.site))
    }

    fn verify_released(&self, work: &TaskWorkspace) -> Result<(), WorkspaceError> {
        if !work.removed()? || !self.site.still_absent() {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(())
    }

    pub(crate) fn check_release(
        &self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        self.can_recover()?;
        if self.phase == Phase::Active {
            self.verify(work, plan).map(drop)
        } else {
            self.verify_released(work)
        }
    }

    pub(crate) fn release(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<Arc<RemovalSite>, WorkspaceError> {
        self.can_recover()?;
        if self.phase == Phase::Active {
            self.remove(work, plan)?;
            self.phase = Phase::Released;
        } else {
            self.verify_released(work)?;
        }
        Ok(Arc::clone(&self.site))
    }
}

/// Uma reserva de cada vez por tentativa. Cada operação consome o escritor
/// anterior. Só a conclusão integral volta a permitir uma nova reserva.
pub(crate) struct PendingWrite<'a> {
    custody: &'a mut Custody,
    work: &'a TaskWorkspace,
    plan: &'a OutputPlan,
    relative: String,
    file: File,
    declared: u64,
}

impl PendingWrite<'_> {
    fn observed(&self) -> Result<Entry, WorkspaceError> {
        self.custody.verify(self.work, self.plan)?;
        let entry = self
            .custody
            .inventory
            .entries
            .get(&self.relative)
            .copied()
            .ok_or(WorkspaceError::IdentityChanged)?;
        if entry.id != handle_id(&self.file)? || entry.bytes != Some(self.file.metadata()?.len()) {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(entry)
    }

    pub(crate) fn append(self, bytes: &[u8]) -> Result<Self, WorkspaceError> {
        self.append_with(bytes, |file, data| file.write_all(data))
    }

    fn append_with(
        mut self,
        bytes: &[u8],
        write: fn(&mut File, &[u8]) -> io::Result<()>,
    ) -> Result<Self, WorkspaceError> {
        let additional = u64::try_from(bytes.len()).map_err(|_| WorkspaceError::QuotaExceeded)?;
        let mut entry = self.observed()?;
        let before = entry.bytes.ok_or(WorkspaceError::IdentityChanged)?;
        let expected = add_bytes(before, additional, self.declared)?;
        let result = write(&mut self.file, bytes);
        let actual = self.file.metadata()?.len();
        if !(before..=expected).contains(&actual) || handle_id(&self.file)? != entry.id {
            return Err(WorkspaceError::IdentityChanged);
        }
        // Mesmo em falha curta, guardar o prefixo efetivo para descarte.
        entry.bytes = Some(actual);
        entry.verify(&self.work.path.join(&self.relative))?;
        self.custody
            .inventory
            .entries
            .insert(self.relative.clone(), entry);
        self.observed()?;
        result?;
        if actual != expected {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        Ok(self)
    }

    pub(crate) fn complete(self) -> Result<Output, WorkspaceError> {
        self.complete_with(File::sync_all)
    }

    fn complete_with(self, sync: fn(&File) -> io::Result<()>) -> Result<Output, WorkspaceError> {
        if self.observed()?.bytes != Some(self.declared) {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        sync(&self.file)?;
        drop(self.file);
        self.custody.verify(self.work, self.plan)?;
        self.custody.phase = Phase::Active;
        Ok(Output {
            relative: self.relative,
            bytes: self.declared,
        })
    }
}

impl Inventory {
    fn check_budget(
        &self,
        plan: &OutputPlan,
        relative: &str,
        bytes: u64,
    ) -> Result<(), WorkspaceError> {
        if relative.len() > super::MAX_OUTPUT_PATH_BYTES || !plan.allows(relative) {
            return Err(WorkspaceError::InvalidOutputPath);
        }
        if self.entries.contains_key(relative) {
            return Err(WorkspaceError::OutputExists);
        }
        let files = self.entries.values().filter_map(|entry| entry.bytes);
        if files.clone().count() >= plan.quota.max_files {
            return Err(WorkspaceError::TooManyFiles);
        }
        // Contar uma única vez o marcador, o novo ficheiro e cada pai em falta.
        let missing = parents(relative)
            .filter(|name| !self.entries.contains_key(*name))
            .count();
        if self.entries.len() + missing + 2 > plan.quota.max_entries {
            return Err(WorkspaceError::TooManyEntries);
        }
        let limit = plan.quota.max_total_bytes;
        let mut total = add_bytes(0, bytes, limit)?;
        for size in files {
            total = add_bytes(total, size, limit)?;
        }
        Ok(())
    }

    fn create_parents(
        &mut self,
        work: &TaskWorkspace,
        relative: &str,
    ) -> Result<(), WorkspaceError> {
        for parent in parents(relative) {
            if self.entries.contains_key(parent) {
                continue;
            }
            self.verify_parents(work, parent)?;
            let path = work.path.join(parent);
            create_private_dir(&path)?;
            let metadata = fs::symlink_metadata(&path)?;
            if !is_real_dir(&metadata) || !work.same_device(&metadata) {
                return Err(WorkspaceError::ForbiddenEntry);
            }
            self.record(parent, &path, &metadata)?;
        }
        self.verify_parents(work, relative)
    }
}

fn parents(relative: &str) -> impl Iterator<Item = &str> {
    relative.match_indices('/').map(|(i, _)| &relative[..i])
}

pub(crate) fn create_exclusive(path: &Path) -> io::Result<File> {
    let mut options = OpenOptions::new();
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        const FILE_SHARE_READ: u32 = 1;
        options.share_mode(FILE_SHARE_READ);
    }
    options.write(true).create_new(true).open(path)
}

#[cfg(unix)]
pub(crate) fn handle_id(file: &File) -> Result<(u64, u64), WorkspaceError> {
    use std::os::unix::fs::MetadataExt;
    let metadata = file.metadata()?;
    if !metadata.is_file() || metadata.nlink() != 1 {
        return Err(WorkspaceError::ForbiddenEntry);
    }
    Ok((metadata.dev(), metadata.ino()))
}

#[cfg(windows)]
pub(crate) fn handle_id(file: &File) -> Result<(u64, u64), WorkspaceError> {
    let info = winapi_util::file::information(file)?;
    if super::windows_handle::is_reparse(&info) || info.number_of_links() != 1 {
        return Err(WorkspaceError::ForbiddenEntry);
    }
    Ok((info.volume_serial_number(), info.file_index()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::workspace::{Quota, OWNER_MARKER};

    fn new_area() -> (TaskWorkspace, TaskWorkspace, OutputPlan, Custody) {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "short-write").unwrap();
        let mut work = TaskWorkspace::create(root.path(), "child").unwrap();
        let plan = OutputPlan::new(
            &["d/out", "next"],
            Quota {
                max_files: 2,
                max_total_bytes: 8,
                max_entries: 4,
            },
        )
        .unwrap();
        let custody = Custody::new(&work, &plan).unwrap();
        work.defer_cleanup();
        (root, work, plan, custody)
    }

    #[test]
    fn short_write_or_sync_failure_only_allows_checked_discard() {
        type Writer = fn(&mut File, &[u8]) -> io::Result<()>;
        let cases: [(Writer, &[u8]); 3] = [
            (
                |f, _| {
                    f.write_all(b"a")?;
                    Err(io::Error::other("partial"))
                },
                b"a",
            ),
            (|_, _| Ok(()), b""),
            (
                |f, data| {
                    f.write_all(data)?;
                    Err(io::Error::other("sync"))
                },
                b"abc",
            ),
        ];
        for (writer, expected) in cases {
            let (_root, mut work, plan, mut custody) = new_area();
            let path = work.path().to_owned();
            assert!(custody
                .begin(&work, &plan, "d/out", 3)
                .unwrap()
                .append_with(b"abc", writer)
                .is_err());
            assert_eq!(fs::read(path.join("d/out")).unwrap(), expected);
            assert!(matches!(
                custody.begin(&work, &plan, "next", 1),
                Err(WorkspaceError::WriteUnconfirmed)
            ));
            assert!(custody.release(&mut work, &plan).is_err());
            assert!(path.join(OWNER_MARKER).is_file());
            custody.finish(&mut work, &plan).unwrap();
            assert!(!path.try_exists().unwrap());
            assert!(custody.release(&mut work, &plan).is_err());
        }
    }

    #[test]
    fn failed_sync_after_last_chunk_cannot_complete_or_recover() {
        let (_root, mut work, plan, mut custody) = new_area();
        let writer = custody.begin(&work, &plan, "d/out", 3).unwrap();
        let writer = writer.append(b"a").unwrap().append(b"bc").unwrap();
        assert!(writer
            .complete_with(|_| Err(io::Error::other("sync")))
            .is_err());
        assert_eq!(fs::read(work.path.join("d/out")).unwrap(), b"abc");
        assert!(custody.release(&mut work, &plan).is_err());
        custody.finish(&mut work, &plan).unwrap();
        assert!(!work.path.try_exists().unwrap());
    }

    #[test]
    fn unwind_during_output_never_adopts_an_unrecorded_file() {
        let (_root, mut work, plan, mut custody) = new_area();
        let path = work.path().to_owned();
        let unwind = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let _ = custody
                .begin(&work, &plan, "d/out", 3)
                .unwrap()
                .append_with(b"abc", |f, _| {
                    f.write_all(b"a")?;
                    panic!("falha sintética")
                });
        }));
        assert!(unwind.is_err());
        assert!(custody.begin(&work, &plan, "next", 1).is_err());
        assert!(custody.release(&mut work, &plan).is_err());
        assert!(custody.finish(&mut work, &plan).is_err());
        drop(work);
        assert!(path.join(OWNER_MARKER).is_file());
        assert_eq!(fs::read(path.join("d/out")).unwrap(), b"a");
    }

    #[test]
    fn interrupted_write_cannot_discard_a_same_length_replacement() {
        let (root, mut work, plan, mut custody) = new_area();
        let path = work.path.join("d/out");
        assert!(custody
            .begin(&work, &plan, "d/out", 3)
            .unwrap()
            .append_with(b"abc", |f, _| {
                f.write_all(b"a")?;
                Err(io::Error::other("partial"))
            })
            .is_err());
        fs::rename(&path, root.path().join("saved")).unwrap();
        fs::write(&path, b"b").unwrap();
        assert!(custody.finish(&mut work, &plan).is_err());
        assert!(custody.release(&mut work, &plan).is_err());
        assert_eq!(fs::read(path).unwrap(), b"b");
    }
}
