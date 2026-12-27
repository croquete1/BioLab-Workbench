//! Limpeza coordenada após observação. O inventário é fechado antes da
//! primeira remoção. Nenhum nome descoberto depois é apagado recursivamente.
//! Exige uma raiz estável, sem escritores concorrentes nem montagens internas.

use super::contents::Contents;
use super::{
    file_id, is_real_dir, is_real_file, OutputPlan, TaskWorkspace, WorkspaceError, OWNER_MARKER,
};
use std::collections::BTreeMap;
use std::fs;
use std::io;
use std::path::Path;

/// Só a recusa de um unlink identificado pode deixar uma continuação.
/// A falta do marcador ou uma verificação falhada nunca dão esse direito.
pub(super) enum RemovalFailure {
    Blocked(io::Error),
    Unverified(WorkspaceError),
}

impl RemovalFailure {
    fn unlink(error: io::Error) -> Self {
        let denied = error.kind() == io::ErrorKind::PermissionDenied
            || (cfg!(windows) && matches!(error.raw_os_error(), Some(32 | 33)));
        if denied {
            Self::Blocked(error)
        } else {
            Self::Unverified(error.into())
        }
    }

    pub(super) fn into_error(self) -> WorkspaceError {
        match self {
            Self::Blocked(error) => error.into(),
            Self::Unverified(error) => error,
        }
    }
}

impl From<WorkspaceError> for RemovalFailure {
    fn from(error: WorkspaceError) -> Self {
        Self::Unverified(error)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Entry {
    pub(super) id: (u64, u64),
    pub(super) bytes: Option<u64>,
}

impl Entry {
    fn observed(path: &Path, metadata: &fs::Metadata) -> Result<Self, WorkspaceError> {
        Ok(Self {
            id: file_id(path, metadata).map_err(|_| WorkspaceError::ForbiddenEntry)?,
            bytes: metadata.is_file().then_some(metadata.len()),
        })
    }

    pub(super) fn verify(&self, path: &Path) -> Result<(), WorkspaceError> {
        let metadata = fs::symlink_metadata(path)?;
        let valid = match self.bytes {
            None => is_real_dir(&metadata),
            Some(_) => is_real_file(path, &metadata),
        };
        if !valid || *self != Self::observed(path, &metadata)? {
            return Err(WorkspaceError::ForbiddenEntry);
        }
        Ok(())
    }
}

/// No máximo 256 saídas, os seus prefixos e o marcador. A identidade de
/// diretórios não inclui tamanho, que muda ao remover os seus filhos.
#[derive(PartialEq, Eq)]
pub(super) struct Inventory {
    marker: Entry,
    pub(super) entries: BTreeMap<String, Entry>,
}

impl Inventory {
    pub(super) fn marker(work: &TaskWorkspace) -> Result<Entry, WorkspaceError> {
        work.verify_identity()?;
        let marker = work.path.join(OWNER_MARKER);
        Entry::observed(&marker, &fs::symlink_metadata(&marker)?)
    }

    pub(super) fn empty(marker: Entry) -> Self {
        Self {
            marker,
            entries: BTreeMap::new(),
        }
    }

    pub(super) fn capture(work: &TaskWorkspace, plan: &OutputPlan) -> Result<Self, WorkspaceError> {
        let mut inventory = Self::empty(Self::marker(work)?);
        work.collect(plan.quota, Some(plan), Some(&mut inventory))?;
        Ok(inventory)
    }

    pub(super) fn record(
        &mut self,
        relative: &str,
        path: &Path,
        metadata: &fs::Metadata,
    ) -> Result<(), WorkspaceError> {
        let entry = Entry::observed(path, metadata)?;
        if self.entries.insert(relative.to_owned(), entry).is_some() {
            return Err(WorkspaceError::ForbiddenEntry);
        }
        Ok(())
    }

    pub(super) fn verify_root(&self, work: &TaskWorkspace) -> Result<(), WorkspaceError> {
        work.verify_bound_marker()?;
        self.marker.verify(&work.path.join(OWNER_MARKER))
    }

    pub(super) fn verify_parents(
        &self,
        work: &TaskWorkspace,
        relative: &str,
    ) -> Result<(), WorkspaceError> {
        self.verify_root(work)?;
        for (separator, _) in relative.match_indices('/') {
            let parent = &relative[..separator];
            self.entries
                .get(parent)
                .filter(|entry| entry.bytes.is_none())
                .ok_or(WorkspaceError::ForbiddenEntry)?
                .verify(&work.path.join(parent))?;
        }
        Ok(())
    }

    pub(super) fn remove(mut self, work: &TaskWorkspace) -> Result<(), WorkspaceError> {
        self.remove_remaining(work, &mut Contents::default())
            .map_err(RemovalFailure::into_error)
    }

    pub(super) fn remove_remaining(
        &mut self,
        work: &TaskWorkspace,
        contents: &mut Contents,
    ) -> Result<(), RemovalFailure> {
        // Retirar do inventário original apenas depois de o SO confirmar cada
        // remoção. Na ordem lexical inversa os filhos precedem os seus pais.
        while let Some((relative, entry)) = self.entries.last_key_value() {
            self.verify_parents(work, relative)?;
            let path = work.path.join(relative);
            entry.verify(&path)?;
            if entry.bytes.is_some() {
                contents.verify_file(relative, &path, entry)?;
                fs::remove_file(path).map_err(RemovalFailure::unlink)?;
                contents.forget(relative);
            } else {
                fs::remove_dir(path).map_err(RemovalFailure::unlink)?;
            }
            self.entries.pop_last();
        }
        self.verify_empty(work)?;
        fs::remove_file(work.path.join(OWNER_MARKER)).map_err(RemovalFailure::unlink)?;
        // Sem marcador, uma falha já não permite nova tentativa de remoção.
        fs::remove_dir(&work.path).map_err(WorkspaceError::Io)?;
        Ok(())
    }

    pub(super) fn verify_empty(&self, work: &TaskWorkspace) -> Result<(), WorkspaceError> {
        self.verify_root(work)?;
        Self::only_marker(work)?;
        self.verify_root(work)
    }

    pub(super) fn only_marker(work: &TaskWorkspace) -> Result<(), WorkspaceError> {
        let mut remaining = fs::read_dir(&work.path)?;
        let first = remaining
            .next()
            .transpose()?
            .ok_or(WorkspaceError::IdentityChanged)?;
        if first.file_name() != OWNER_MARKER || remaining.next().is_some() {
            return Err(WorkspaceError::ForbiddenEntry);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::workspace::Quota;

    #[test]
    fn unpublished_cleanup_keeps_unexpected_entries_and_copied_markers() {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "precommit").unwrap();
        for case in ["empty", "marker", "file", "directory"] {
            let work = TaskWorkspace::unpublished(root.path()).unwrap();
            let path = work.path().to_owned();
            let marker = path.join(OWNER_MARKER);
            let saved = root.path().join("saved");
            let original = fs::read(&marker).unwrap();
            work.check_unpublished().unwrap();
            match case {
                "marker" => {
                    fs::rename(&marker, &saved).unwrap();
                    fs::copy(&saved, &marker).unwrap();
                }
                "file" => fs::write(path.join("item"), b"keep").unwrap(),
                "directory" => fs::create_dir(path.join("new")).unwrap(),
                _ => {}
            }
            if case != "empty" {
                assert!(work.check_unpublished().is_err());
            }
            drop(work);
            if case == "empty" {
                assert!(!path.try_exists().unwrap());
            } else {
                assert_eq!(fs::read(&marker).unwrap(), original);
                match case {
                    "marker" => assert_eq!(fs::read(&saved).unwrap(), original),
                    "file" => assert_eq!(fs::read(path.join("item")).unwrap(), b"keep"),
                    "directory" => assert!(path.join("new").is_dir()),
                    _ => unreachable!(),
                }
            }
        }
    }

    fn snapshot() -> (TaskWorkspace, TaskWorkspace, Inventory) {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "inventory").unwrap();
        let mut area = TaskWorkspace::create(root.path(), "child").unwrap();
        area.defer_cleanup();
        let plan = OutputPlan::new(
            &["out/item", "optional"],
            Quota {
                max_files: 2,
                max_entries: 4,
                max_total_bytes: 6,
            },
        )
        .unwrap();
        fs::write(area.output_path("out/item").unwrap(), b"old").unwrap();
        let snapshot = Inventory::capture(&area, &plan).unwrap();
        (root, area, snapshot)
    }

    #[test]
    fn late_entries_are_never_swept_even_when_their_name_was_allowed() {
        for relative in ["optional", "extra", "out/extra"] {
            let (_root, mut area, snapshot) = snapshot();
            let late = area.path().join(relative);
            fs::write(&late, b"new").unwrap();
            assert!(area.remove_inventory(snapshot).is_err());
            // A remoção parcial do prefixo conhecido nunca é uma confirmação.
            assert!(!area.path().join("out/item").try_exists().unwrap());
            assert!(area.path().join(OWNER_MARKER).is_file());
            assert!(area.removed().is_err());
            assert!(area.output_path("out/item").is_err());
            let wider = OutputPlan::new(
                &["optional", "extra", "out/extra"],
                Quota {
                    max_files: 3,
                    max_entries: 5,
                    max_total_bytes: 9,
                },
            )
            .unwrap();
            assert!(matches!(
                area.finish_observed(&wider),
                Err(WorkspaceError::IdentityChanged)
            ));
            drop(area);
            assert_eq!(fs::read(late).unwrap(), b"new");
        }
    }

    #[test]
    fn changed_file_or_parent_is_rejected_before_removing_the_target() {
        for name in ["out/item", "out"] {
            let (root, area, snapshot) = snapshot();
            let item = area.path().join("out/item");
            let saved = root.path().join("saved");
            fs::rename(area.path().join(name), &saved).unwrap();
            if name == "out" {
                fs::create_dir(area.path().join("out")).unwrap();
                // Repor o próprio ficheiro. Só o pai tem identidade diferente.
                fs::rename(saved.join("item"), &item).unwrap();
            } else {
                fs::write(&item, b"old").unwrap();
            }
            assert!(matches!(
                snapshot.remove(&area),
                Err(WorkspaceError::ForbiddenEntry)
            ));
            assert_eq!(fs::read(item).unwrap(), b"old");
        }
    }

    #[test]
    fn late_growth_or_hard_link_prevents_disposal() {
        for grow in [true, false] {
            let (root, area, snapshot) = snapshot();
            let item = area.path().join("out/item");
            if grow {
                fs::write(&item, b"changed").unwrap();
            } else {
                fs::hard_link(&item, root.path().join("outside")).unwrap();
            }
            assert!(matches!(
                snapshot.remove(&area),
                Err(WorkspaceError::ForbiddenEntry)
            ));
            assert!(item.is_file());
        }
    }

    #[test]
    fn copied_owner_marker_cannot_replace_the_observed_file() {
        let (root, area, snapshot) = snapshot();
        let marker = area.path().join(OWNER_MARKER);
        let saved = root.path().join("original");
        fs::rename(&marker, &saved).unwrap();
        fs::copy(&saved, &marker).unwrap();
        assert!(matches!(
            snapshot.remove(&area),
            Err(WorkspaceError::ForbiddenEntry)
        ));
        assert_eq!(fs::read(marker).unwrap(), fs::read(saved).unwrap());
        assert_eq!(fs::read(area.path().join("out/item")).unwrap(), b"old");
    }
}
