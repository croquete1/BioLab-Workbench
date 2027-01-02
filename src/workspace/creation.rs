//! Preparação privada da área, antes de a entregar ao chamador ou à fila.

use super::removal::{Entry, Inventory};
use super::writing::{create_exclusive, handle_id};
use super::{directory_id, Cleanup, Identity, TaskWorkspace, WorkspaceError, OWNER_MARKER};
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::PathBuf;

use crate::queue::publication_budget::{reserve, Reservation};

pub(super) struct MarkerCharge(pub(super) Reservation<'static>);

impl std::fmt::Debug for MarkerCharge {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        out.write_str("MarkerCharge")
    }
}

impl MarkerCharge {
    pub(super) fn reserve() -> Result<Self, WorkspaceError> {
        reserve(super::MAX_MARKER_BYTES as usize)
            .map(Self)
            .ok_or(WorkspaceError::QuotaExceeded)
    }
}

pub(super) fn initialize(
    root: PathBuf,
    path: PathBuf,
    token: String,
    charge: MarkerCharge,
) -> Result<TaskWorkspace, WorkspaceError> {
    initialize_with(root, path, token, charge, |file, data| {
        file.write_all(data)?;
        file.sync_all()
    })
}

fn initialize_with(
    root: PathBuf,
    path: PathBuf,
    token: String,
    charge: MarkerCharge,
    write: impl FnOnce(&mut File, &[u8]) -> io::Result<()>,
) -> Result<TaskWorkspace, WorkspaceError> {
    // A pasta já existe. Não devolver a parcela sem confirmar a remoção.
    let mut charge = charge;
    charge.0.track_private();
    let file_id = directory_id(&path)?;
    let file = match create_exclusive(&path.join(OWNER_MARKER)) {
        Ok(file) => file,
        Err(error) => {
            // A abertura falhou. Não existe qualquer prova de posse do marcador.
            if crate::queue::publication_budget::root::directory(&root)
                && directory_id(&path).ok() == Some(file_id)
                && fs::remove_dir(&path).is_ok()
                && fs::symlink_metadata(&path).is_err_and(|e| e.kind() == io::ErrorKind::NotFound)
            {
                charge.0.confirm_removed();
            }
            return Err(error.into());
        }
    };
    let marker_id = handle_id(&file)?;
    let mut work = TaskWorkspace {
        root,
        path,
        identity: Identity {
            file_id,
            marker_id,
            token,
        },
        cleanup: Cleanup::PendingObservation,
        marker_charge: Some(charge),
    };
    let token = work.identity.token.clone();
    let data = token.as_bytes();
    let marker = Entry {
        id: marker_id,
        bytes: Some(data.len() as u64),
    };
    {
        let mut pending = PendingMarker {
            work: &mut work,
            file: Some(file),
        };
        let target = pending
            .file
            .as_mut()
            .ok_or(WorkspaceError::IdentityChanged)?;
        let reservation = &pending
            .work
            .marker_charge
            .as_ref()
            .ok_or(WorkspaceError::QuotaExceeded)?
            .0;
        if !reservation.prepare(target)? {
            return Err(WorkspaceError::QuotaExceeded);
        }
        write(target, data)?;
        if !reservation.permits(target, data.len())? {
            return Err(WorkspaceError::QuotaExceeded);
        }
        Inventory::empty(marker).verify_empty(pending.work)?;
        drop(pending.file.take());
    }
    work.cleanup = Cleanup::Unpublished(marker);
    Ok(work)
}

/// Manter o ficheiro original aberto até conferir a identidade, inclusive
/// durante o desenrolar de um pânico. A limpeza nunca é recursiva.
struct PendingMarker<'a> {
    work: &'a mut TaskWorkspace,
    file: Option<File>,
}

impl Drop for PendingMarker<'_> {
    fn drop(&mut self) {
        let Some(file) = self.file.take() else {
            return;
        };
        let work = &mut *self.work;
        if handle_id(&file).ok() != Some(work.identity.marker_id)
            || !work
                .read_marker()
                .is_ok_and(|bytes| work.identity.token.as_bytes().starts_with(&bytes))
            || Inventory::only_marker(work).is_err()
        {
            return;
        }
        // Fechar antes de retirar o nome no Windows. Continuam a ser
        // necessárias raiz estável e exclusão de escritores concorrentes.
        drop(file);
        if fs::remove_file(work.path.join(OWNER_MARKER)).is_ok()
            && directory_id(&work.path).ok() == Some(work.identity.file_id)
            && fs::remove_dir(&work.path).is_ok()
        {
            let _ = work.confirm_absence();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::workspace::create_private_dir;

    const TOKEN: &str = "expected-marker";

    fn area(root: &TaskWorkspace) -> PathBuf {
        let path = root.path().join("child");
        create_private_dir(&path).unwrap();
        path
    }

    #[test]
    fn exclusive_open_failure_never_unlinks_a_foreign_marker() {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "collision").unwrap();
        let other = root.path().join("saved");
        fs::write(&other, TOKEN).unwrap();
        for case in ["matching", "link", "directory"] {
            let path = area(&root);
            let marker = path.join(OWNER_MARKER);
            match case {
                "matching" => fs::write(&marker, TOKEN).unwrap(),
                "link" => fs::hard_link(&other, &marker).unwrap(),
                _ => fs::create_dir(&marker).unwrap(),
            }
            assert!(matches!(
                initialize(
                    root.path().to_owned(),
                    path.clone(),
                    TOKEN.to_owned(),
                    MarkerCharge::reserve().unwrap()
                ),
                Err(WorkspaceError::Io(_))
            ));
            if case == "directory" {
                fs::remove_dir(&marker).unwrap();
            } else {
                assert_eq!(fs::read(&marker).unwrap(), TOKEN.as_bytes());
                fs::remove_file(&marker).unwrap();
            }
            fs::remove_dir(path).unwrap();
        }
        assert_eq!(fs::read(other).unwrap(), TOKEN.as_bytes());
    }

    #[test]
    fn failed_marker_write_only_discards_a_verified_prefix() {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "short-marker").unwrap();
        for n in [0, 3, TOKEN.len()] {
            let path = area(&root);
            let result = initialize_with(
                root.path().to_owned(),
                path.clone(),
                TOKEN.to_owned(),
                MarkerCharge::reserve().unwrap(),
                |file, data| {
                    file.write_all(&data[..n])?;
                    Err(io::Error::other("falha sintética"))
                },
            );
            assert!(matches!(result, Err(WorkspaceError::Io(_))));
            assert!(!path.try_exists().unwrap());
        }
        let path = area(&root);
        let unwind = std::panic::catch_unwind(|| {
            let _ = initialize_with(
                root.path().to_owned(),
                path.clone(),
                TOKEN.to_owned(),
                MarkerCharge::reserve().unwrap(),
                |file, data| {
                    file.write_all(&data[..2])?;
                    panic!("interrupção sintética")
                },
            );
        });
        assert!(unwind.is_err());
        assert!(!path.try_exists().unwrap());
    }

    #[test]
    fn unexpected_bytes_or_siblings_block_marker_rollback() {
        for case in ["other", "sibling", "truncated"] {
            let root = TaskWorkspace::create(&std::env::temp_dir(), "uncertain").unwrap();
            let path = area(&root);
            let sibling = path.join("keep");
            let result = initialize_with(
                root.path().to_owned(),
                path.clone(),
                TOKEN.to_owned(),
                MarkerCharge::reserve().unwrap(),
                |file, data| match case {
                    "other" => file.write_all(b"unknown"),
                    "sibling" => {
                        file.write_all(data)?;
                        fs::write(&sibling, b"saved")
                    }
                    _ => file.write_all(&data[..1]),
                },
            );
            assert!(result.is_err());
            let marker = path.join(OWNER_MARKER);
            match case {
                "other" => assert_eq!(fs::read(&marker).unwrap(), b"unknown"),
                "sibling" => {
                    assert_eq!(fs::read(&marker).unwrap(), TOKEN.as_bytes());
                    assert_eq!(fs::read(&sibling).unwrap(), b"saved");
                }
                _ => assert!(!path.try_exists().unwrap()),
            }
        }
    }
}
