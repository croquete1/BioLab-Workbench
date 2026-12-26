//! Escrita exclusiva do produtor cooperante. A raiz e os seus antecessores
//! exigem proteção externa contra mutações concorrentes e montagens internas.

use super::removal::{Entry, Inventory};
use super::{
    add_bytes, create_private_dir, file_id, is_real_dir, Output, OutputPlan, TaskWorkspace,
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

fn directory_id(path: &Path) -> Result<(u64, u64), WorkspaceError> {
    let metadata = fs::symlink_metadata(path).map_err(|_| WorkspaceError::IdentityChanged)?;
    if !is_real_dir(&metadata) {
        return Err(WorkspaceError::IdentityChanged);
    }
    file_id(path, &metadata).map_err(|_| WorkspaceError::IdentityChanged)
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
    Released,
}

pub(crate) struct Custody {
    site: Arc<RemovalSite>,
    inventory: Inventory,
    phase: Phase,
}

impl Custody {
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

    pub(crate) fn write(
        &mut self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
        relative: &str,
        data: &[u8],
    ) -> Result<Output, WorkspaceError> {
        self.write_with(work, plan, relative, data, |file, bytes| {
            file.write_all(bytes)?;
            file.sync_all()
        })
    }

    fn write_with(
        &mut self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
        relative: &str,
        data: &[u8],
        write: fn(&mut File, &[u8]) -> io::Result<()>,
    ) -> Result<Output, WorkspaceError> {
        if self.phase != Phase::Active {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        let bytes = u64::try_from(data.len()).map_err(|_| WorkspaceError::QuotaExceeded)?;
        self.inventory.check_budget(plan, relative, bytes)?;
        self.verify(work, plan)?;

        // Armar antes de qualquer mutação. Um erro ou pânico nunca autoriza
        // uma nova escrita ou retoma. A limpeza exige o inventário exato.
        self.phase = Phase::WriteUnconfirmed;
        self.inventory.create_parents(work, relative)?;
        let path = work.path.join(relative);
        let mut file = create_exclusive(&path)?;
        let id = handle_id(&file)?;
        let mut entry = Entry { id, bytes: Some(0) };
        entry.verify(&path)?;
        let result = write(&mut file, data);
        let actual = file.metadata()?.len();
        if actual > bytes || handle_id(&file)? != id {
            return Err(WorkspaceError::IdentityChanged);
        }
        entry.bytes = Some(actual);
        entry.verify(&path)?;
        self.inventory.entries.insert(relative.to_owned(), entry);
        drop(file);
        self.verify(work, plan)?;
        result?;
        if actual != bytes {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
        self.phase = Phase::Active;
        Ok(Output {
            relative: relative.to_owned(),
            bytes,
        })
    }

    pub(crate) fn can_recover(&self) -> Result<(), WorkspaceError> {
        match self.phase {
            Phase::Active | Phase::Released => Ok(()),
            Phase::WriteUnconfirmed => Err(WorkspaceError::WriteUnconfirmed),
            Phase::Finished => Err(WorkspaceError::IdentityChanged),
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
        self.remove(work, plan)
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
        } else if !work.removed()? || !self.site.still_absent() {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(Arc::clone(&self.site))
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

fn create_exclusive(path: &Path) -> io::Result<File> {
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
fn handle_id(file: &File) -> Result<(u64, u64), WorkspaceError> {
    use std::os::unix::fs::MetadataExt;
    let metadata = file.metadata()?;
    if !metadata.is_file() || metadata.nlink() != 1 {
        return Err(WorkspaceError::ForbiddenEntry);
    }
    Ok((metadata.dev(), metadata.ino()))
}

#[cfg(windows)]
fn handle_id(file: &File) -> Result<(u64, u64), WorkspaceError> {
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
                .write_with(&work, &plan, "d/out", b"abc", writer)
                .is_err());
            assert_eq!(fs::read(path.join("d/out")).unwrap(), expected);
            assert!(matches!(
                custody.write(&work, &plan, "next", b"x"),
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
    fn unwind_during_output_never_adopts_an_unrecorded_file() {
        let (_root, mut work, plan, mut custody) = new_area();
        let path = work.path().to_owned();
        let unwind = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let _ = custody.write_with(&work, &plan, "d/out", b"abc", |f, _| {
                f.write_all(b"a")?;
                panic!("falha sintética")
            });
        }));
        assert!(unwind.is_err());
        assert!(custody.write(&work, &plan, "next", b"x").is_err());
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
            .write_with(&work, &plan, "d/out", b"abc", |f, _| {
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
