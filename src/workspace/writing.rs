//! Escrita exclusiva do produtor cooperante. A raiz e os seus antecessores
//! exigem proteção externa contra mutações concorrentes e montagens internas.

use super::contents::Contents;
use super::removal::{Entry, Inventory, RemovalFailure};
use super::{
    add_bytes, create_private_dir, directory_id, is_real_dir, Output, OutputPlan, TaskWorkspace,
    WorkspaceError,
};
use crate::queue::publication_budget;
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

/// Destino da tentativa após a limpeza confirmada.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReconcileAction {
    Retry,
    Finish,
}

/// Contagens do inventário original. Excluem o marcador e a pasta da área.
/// A confirmação da saída dos processos continua a ser necessária.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RemovalProgress {
    pub removed_entries: usize,
    pub remaining_entries: usize,
    pub remaining_files: usize,
    pub remaining_bytes: u64,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Phase {
    Active,
    WriteUnconfirmed,
    Finished,
    Blocked {
        removed: usize,
        original: ReconcileAction,
    },
    Discarded,
    Released,
}

pub(crate) struct Custody {
    site: Arc<RemovalSite>,
    inventory: Inventory,
    contents: Contents,
    // Manter também as escritas parciais até confirmar a remoção ou perder a custódia.
    allocations: Vec<publication_budget::Reservation<'static>>,
    retention: Option<super::retention::Reservation>,
    phase: Phase,
}

impl Custody {
    pub(crate) fn removal_blocked(&self) -> bool {
        matches!(self.phase, Phase::Blocked { .. })
    }

    pub(crate) fn root_id(&self) -> super::inventory::FileId {
        self.site.parent_id
    }

    pub(crate) fn new(work: &TaskWorkspace, plan: &mut OutputPlan) -> Result<Self, WorkspaceError> {
        work.verify_location()?;
        let site = Arc::new(RemovalSite {
            path: work.path.clone(),
            parent_id: directory_id(&work.root)?,
            revoked: AtomicBool::new(false),
        });
        if plan
            .retention
            .as_ref()
            .is_some_and(|r| r.root != site.parent_id)
        {
            return Err(WorkspaceError::IdentityChanged);
        }
        let inventory = Inventory::capture(work, plan)?;
        if !inventory.entries.is_empty() {
            return Err(WorkspaceError::ForbiddenEntry);
        }
        Ok(Self {
            site,
            inventory,
            allocations: Vec::new(),
            contents: Contents::new(plan.retention.is_some()),
            retention: plan.retention.take(),
            phase: Phase::Active,
        })
    }

    fn verify(&self, work: &TaskWorkspace, plan: &OutputPlan) -> Result<(), WorkspaceError> {
        if work.removed()? {
            return Err(WorkspaceError::IdentityChanged);
        }
        self.verify_contents(work, plan)
    }

    fn verify_contents(
        &self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        self.verify_metadata(work, plan)?;
        let result = self.contents.verify(work, &self.inventory);
        if matches!(result, Err(WorkspaceError::ContentChanged)) {
            self.site.revoked.store(true, Ordering::Release);
        }
        result
    }

    fn verify_metadata(
        &self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        self.site.verify_parent()?;
        if self.site.path != work.path {
            return Err(WorkspaceError::IdentityChanged);
        }
        let current = Inventory::capture(work, plan)?;
        if self.inventory != current {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(())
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
        let size = usize::try_from(declared).map_err(|_| WorkspaceError::QuotaExceeded)?;
        let mut allocation =
            publication_budget::reserve(size).ok_or(WorkspaceError::QuotaExceeded)?;
        let retained = self.contents.reserve(declared)?;

        // Armar antes de qualquer mutação. Abandonar o escritor, mesmo por
        // pânico, não permite recomeçar ou emitir uma prova de retoma.
        self.phase = Phase::WriteUnconfirmed;
        if let Some(reservation) = &mut self.retention {
            reservation.writing = true;
        }
        allocation.track_private();
        self.allocations.push(allocation);
        self.inventory.create_parents(work, relative)?;
        let path = work.path.join(relative);
        let file = create_exclusive(&path)?;
        let entry = Entry {
            id: handle_id(&file)?,
            bytes: Some(0),
        };
        entry.verify(&path)?;
        self.inventory.entries.insert(relative.to_owned(), entry);
        self.contents.begin(relative, retained);
        self.verify(work, plan)?;
        if !self
            .allocations
            .last()
            .ok_or(WorkspaceError::QuotaExceeded)?
            .prepare(&file)?
        {
            return Err(WorkspaceError::QuotaExceeded);
        }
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
            Phase::Finished | Phase::Discarded | Phase::Blocked { .. } => {
                Err(WorkspaceError::IdentityChanged)
            }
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

    /// O resto é o inventário fechado menos os unlink confirmados. Uma vez
    /// observada qualquer divergência, nem repor o nome permite continuar.
    pub(crate) fn remaining(
        &self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
        action: ReconcileAction,
    ) -> Result<RemovalProgress, WorkspaceError> {
        let Phase::Blocked { removed, original } = self.phase else {
            return Err(WorkspaceError::IdentityChanged);
        };
        if (action == ReconcileAction::Retry && original != action)
            || work.cleanup != super::Cleanup::RemovalUnconfirmed
        {
            return Err(WorkspaceError::IdentityChanged);
        }
        if let Err(error) = self.verify_contents(work, plan) {
            self.site.revoked.store(true, Ordering::Release);
            return Err(error);
        }
        let files = self
            .inventory
            .entries
            .values()
            .filter_map(|entry| entry.bytes);
        Ok(RemovalProgress {
            removed_entries: removed,
            remaining_entries: self.inventory.entries.len(),
            remaining_files: files.clone().count(),
            remaining_bytes: files.sum(),
        })
    }

    fn remove(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
        action: ReconcileAction,
        removed: usize,
    ) -> Result<(), WorkspaceError> {
        let initial = self.inventory.entries.len();
        // Armar primeiro o estado inconclusivo, inclusive perante pânico.
        self.phase = Phase::Finished;
        work.cleanup = super::Cleanup::RemovalUnconfirmed;
        if let Err(failure) = self.inventory.remove_remaining(work, &mut self.contents) {
            if matches!(failure, RemovalFailure::Blocked(_))
                && self.verify_contents(work, plan).is_ok()
            {
                self.phase = Phase::Blocked {
                    removed: removed + (initial - self.inventory.entries.len()),
                    original: action,
                };
            }
            return Err(failure.into_error());
        }
        work.confirm_absence()?;
        if !self.site.still_absent() {
            return Err(WorkspaceError::IdentityChanged);
        }
        for allocation in &mut self.allocations {
            allocation.confirm_removed();
        }
        self.allocations.clear();
        if let Some(mut reservation) = self.retention.take() {
            reservation.writing = false;
        }
        Ok(())
    }

    pub(crate) fn finish(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        self.verify(work, plan)?;
        self.remove(work, plan, ReconcileAction::Finish, 0)?;
        self.phase = Phase::Discarded;
        Ok(())
    }

    pub(crate) fn check_discard(
        &self,
        work: &TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<(), WorkspaceError> {
        match self.phase {
            Phase::Active | Phase::WriteUnconfirmed => self.verify(work, plan),
            Phase::Discarded | Phase::Released => self.verify_released(work),
            Phase::Finished | Phase::Blocked { .. } => Err(WorkspaceError::IdentityChanged),
        }
    }

    /// Conservar a prova local em caso de falha de publicação da fila. Uma
    /// recusa de remoção exige o percurso explícito de continuação.
    pub(crate) fn discard(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
    ) -> Result<Arc<RemovalSite>, WorkspaceError> {
        match self.phase {
            Phase::Active | Phase::WriteUnconfirmed => self.finish(work, plan)?,
            Phase::Discarded | Phase::Released => self.verify_released(work)?,
            Phase::Finished | Phase::Blocked { .. } => return Err(WorkspaceError::IdentityChanged),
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
            self.verify(work, plan)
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
            self.verify(work, plan)?;
            self.remove(work, plan, ReconcileAction::Retry, 0)?;
            self.phase = Phase::Released;
        } else {
            self.verify_released(work)?;
        }
        Ok(Arc::clone(&self.site))
    }

    pub(crate) fn continue_removal(
        &mut self,
        work: &mut TaskWorkspace,
        plan: &OutputPlan,
        action: ReconcileAction,
    ) -> Result<Arc<RemovalSite>, WorkspaceError> {
        let progress = self.remaining(work, plan, action)?;
        self.remove(work, plan, action, progress.removed_entries)?;
        self.phase = if action == ReconcileAction::Retry {
            Phase::Released
        } else {
            Phase::Discarded
        };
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
        // Não reler todo o prefixo a cada bloco. A comparação integral é
        // obrigatória ao fechar, ao admitir outra saída e antes da remoção.
        self.custody.verify_metadata(self.work, self.plan)?;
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
        let length = usize::try_from(entry.bytes.ok_or(WorkspaceError::IdentityChanged)?)
            .map_err(|_| WorkspaceError::QuotaExceeded)?;
        if !self
            .custody
            .allocations
            .last()
            .ok_or(WorkspaceError::QuotaExceeded)?
            .permits(&self.file, length)?
        {
            return Err(WorkspaceError::QuotaExceeded);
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
        self.custody.contents.append(
            &self.relative,
            before,
            &bytes[..(actual - before) as usize],
        )?;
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
        if self.observed()?.bytes != Some(self.declared) {
            return Err(WorkspaceError::WriteUnconfirmed);
        }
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
    if !crate::queue::publication_budget::root::file(path) {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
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
        let mut plan = OutputPlan::new(
            &["d/out", "next"],
            Quota {
                max_files: 2,
                max_total_bytes: 8,
                max_entries: 4,
            },
        )
        .unwrap();
        let custody = Custody::new(&work, &mut plan).unwrap();
        work.defer_cleanup();
        (root, work, plan, custody)
    }

    #[test]
    fn failed_write_never_adopts_an_unexpected_prefix_from_disk() {
        for different in [true, false] {
            let (root, mut work, mut plan, _) = new_area();
            let reserve = |plan: &mut OutputPlan| {
                crate::workspace::retention::reserve(root.path(), std::iter::once(plan))
            };
            reserve(&mut plan).unwrap();
            let mut custody = Custody::new(&work, &mut plan).unwrap();
            let first = custody.begin(&work, &plan, "d/out", 4).unwrap();
            let second = first.append(b"a").unwrap();
            let failure = second.append_with(
                b"bcd",
                if different {
                    |file, _| {
                        file.write_all(b"xy")?;
                        Err(io::Error::other("partial"))
                    }
                } else {
                    |file, bytes| {
                        file.write_all(&bytes[..2])?;
                        Err(io::Error::other("partial"))
                    }
                },
            );
            assert!(matches!(failure, Err(WorkspaceError::Io(_))));
            let file = work.path().join("d/out");
            let mut next = OutputPlan::new(
                &["next"],
                Quota {
                    max_files: 1,
                    max_entries: 2,
                    max_total_bytes: crate::recovery::MAX_RETAINED_OUTPUT_BYTES,
                },
            )
            .unwrap();
            assert!(matches!(
                reserve(&mut next),
                Err(WorkspaceError::QuotaExceeded)
            ));
            let removal = custody.finish(&mut work, &plan);
            if different {
                assert!(matches!(
                    reserve(&mut next),
                    Err(WorkspaceError::QuotaExceeded)
                ));
                assert!(matches!(removal, Err(WorkspaceError::ContentChanged)));
                assert_eq!(fs::read(&file).unwrap(), b"axy");
                fs::write(&file, b"abc").unwrap();
                assert!(custody.finish(&mut work, &plan).is_err());
                // Outra guarda continua viva. Abandonar a escrita incerta
                // não deve permitir que um novo lote reutilize a parcela.
                reserve(&mut plan).unwrap();
                let before = publication_budget::retained_units();
                drop(custody);
                assert!(publication_budget::retained_units() > before);
                assert!(matches!(
                    reserve(&mut next),
                    Err(WorkspaceError::WriteUnconfirmed)
                ));
                assert_eq!(fs::read(&file).unwrap(), b"abc");
            } else {
                removal.unwrap();
                reserve(&mut next).unwrap();
                assert!(!file.try_exists().unwrap());
            }
        }
    }

    #[test]
    fn short_write_or_sync_failure_only_allows_checked_discard() {
        {
            let (_root, mut work, mut plan, mut custody) = new_area();
            let excess = 32 * 1024 * 1024 + 1;
            plan.quota.max_total_bytes = excess;
            assert!(matches!(
                custody.begin(&work, &plan, "d/out", excess),
                Err(WorkspaceError::QuotaExceeded)
            ));
            assert!(!work.path().join("d").try_exists().unwrap());
            assert!(custody.allocations.is_empty());
            custody
                .begin(&work, &plan, "next", 0)
                .unwrap()
                .complete()
                .unwrap();
            assert_eq!(custody.allocations.len(), 1);
            custody.finish(&mut work, &plan).unwrap();
            assert!(custody.allocations.is_empty());
        }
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
            assert_eq!(custody.allocations.len(), 1);
            assert_eq!(fs::read(path.join("d/out")).unwrap(), expected);
            assert!(matches!(
                custody.begin(&work, &plan, "next", 1),
                Err(WorkspaceError::WriteUnconfirmed)
            ));
            assert!(custody.release(&mut work, &plan).is_err());
            assert!(path.join(OWNER_MARKER).is_file());
            custody.finish(&mut work, &plan).unwrap();
            assert!(custody.allocations.is_empty());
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
