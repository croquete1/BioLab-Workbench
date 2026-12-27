//! Inventário só de leitura para diagnóstico de áreas sem guarda em memória.

use super::{
    device_of, is_real_dir, is_real_file, same_device, valid_task_id, WorkspaceError,
    MAX_MARKER_BYTES, OWNER_MARKER,
};
use std::fs;
use std::path::Path;

/// Limite de entradas diretas observadas numa raiz de áreas.
pub const MAX_WORKSPACE_SCAN_ENTRIES: usize = 10_000;
/// Limite de candidatos que aparecem no JSON. O contador inclui os omitidos.
pub const MAX_REPORTED_WORKSPACE_CANDIDATES: usize = 256;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WorkspaceMarkerStatus {
    /// Existe um ficheiro regular pequeno. Não prova posse nem ausência de processos.
    PresentUnverified,
    Missing,
    UnsafeOrChanged,
    Unobservable,
}

impl WorkspaceMarkerStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::PresentUnverified => "present_unverified",
            Self::Missing => "missing",
            Self::UnsafeOrChanged => "unsafe_or_changed",
            Self::Unobservable => "unobservable",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkspaceCandidate {
    /// Nome ASCII validado pela convenção de criação; nunca é um caminho completo.
    pub name: String,
    pub marker: WorkspaceMarkerStatus,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkspaceInventory {
    pub candidate_count: usize,
    pub omitted_candidates: usize,
    pub unclassified_entries: usize,
    pub candidates: Vec<WorkspaceCandidate>,
}

/// Enumera candidatos com nomes gerados pelo projeto. Não lê saídas, não percorre
/// subpastas e não transforma um marcador em autoridade para reabrir ou apagar.
pub fn inspect_workspace_root(root: &Path) -> Result<WorkspaceInventory, WorkspaceError> {
    let before = fs::symlink_metadata(root).map_err(|_| WorkspaceError::InvalidRoot)?;
    if !is_real_dir(&before) {
        return Err(WorkspaceError::InvalidRoot);
    }
    let original_id = super::file_id(root, &before).map_err(|_| WorkspaceError::InvalidRoot)?;
    let canonical = fs::canonicalize(root).map_err(|_| WorkspaceError::InvalidRoot)?;
    let canonical_metadata =
        fs::symlink_metadata(&canonical).map_err(|_| WorkspaceError::InvalidRoot)?;
    if !is_real_dir(&canonical_metadata)
        || super::file_id(&canonical, &canonical_metadata).ok() != Some(original_id)
    {
        return Err(WorkspaceError::InvalidRoot);
    }
    let expected_device = device_of(&canonical_metadata);

    let mut candidates = Vec::new();
    let mut unclassified_entries = 0_usize;
    let mut scanned = 0_usize;
    for entry in fs::read_dir(&canonical)? {
        scanned = scanned
            .checked_add(1)
            .ok_or(WorkspaceError::TooManyEntries)?;
        if scanned > MAX_WORKSPACE_SCAN_ENTRIES {
            return Err(WorkspaceError::TooManyEntries);
        }
        let entry = entry?;
        let Some(name) = entry.file_name().to_str().map(str::to_owned) else {
            unclassified_entries += 1;
            continue;
        };
        if !is_generated_workspace_name(&name) {
            unclassified_entries += 1;
            continue;
        }

        let path = canonical.join(&name);
        let marker = match fs::symlink_metadata(&path) {
            Ok(metadata) if is_real_dir(&metadata) && same_device(expected_device, &metadata) => {
                inspect_marker(&path, expected_device)
            }
            Ok(_) => WorkspaceMarkerStatus::UnsafeOrChanged,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                WorkspaceMarkerStatus::Unobservable
            }
            Err(_) => WorkspaceMarkerStatus::Unobservable,
        };
        candidates.push(WorkspaceCandidate { name, marker });
    }

    candidates.sort_by(|left, right| left.name.cmp(&right.name));
    let candidate_count = candidates.len();
    let omitted_candidates = candidate_count.saturating_sub(MAX_REPORTED_WORKSPACE_CANDIDATES);
    candidates.truncate(MAX_REPORTED_WORKSPACE_CANDIDATES);
    Ok(WorkspaceInventory {
        candidate_count,
        omitted_candidates,
        unclassified_entries,
        candidates,
    })
}

fn inspect_marker(directory: &Path, expected_device: Option<u64>) -> WorkspaceMarkerStatus {
    let marker = directory.join(OWNER_MARKER);
    match fs::symlink_metadata(&marker) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            WorkspaceMarkerStatus::Missing
        }
        Err(_) => WorkspaceMarkerStatus::Unobservable,
        Ok(metadata)
            if same_device(expected_device, &metadata)
                && is_real_file(&marker, &metadata)
                && metadata.len() <= MAX_MARKER_BYTES =>
        {
            WorkspaceMarkerStatus::PresentUnverified
        }
        Ok(_) => WorkspaceMarkerStatus::UnsafeOrChanged,
    }
}

fn is_generated_workspace_name(name: &str) -> bool {
    let mut parts = name.rsplitn(4, '-');
    let Some(counter) = parts.next() else {
        return false;
    };
    let Some(nanos) = parts.next() else {
        return false;
    };
    let Some(process) = parts.next() else {
        return false;
    };
    let Some(task_id) = parts.next() else {
        return false;
    };
    name.len() <= 131
        && valid_task_id(task_id)
        && lower_hex(process, 16)
        && lower_hex(nanos, 32)
        && lower_hex(counter, 16)
}

fn lower_hex(value: &str, max_len: usize) -> bool {
    !value.is_empty()
        && value.len() <= max_len
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::sync::atomic::{AtomicU64, Ordering};

    struct Root(std::path::PathBuf);

    impl Root {
        fn new() -> Self {
            static NEXT: AtomicU64 = AtomicU64::new(0);
            for _ in 0..32 {
                let path = std::env::temp_dir().join(format!(
                    "biolab-inventory-{}-{}",
                    std::process::id(),
                    NEXT.fetch_add(1, Ordering::Relaxed)
                ));
                match fs::create_dir(&path) {
                    Ok(()) => return Self(path),
                    Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
                    Err(error) => panic!("temporary root: {error}"),
                }
            }
            panic!("could not create temporary root")
        }

        fn candidate(&self, name: &str, marker: WorkspaceMarkerStatus) -> std::path::PathBuf {
            let directory = self.0.join(name);
            fs::create_dir(&directory).unwrap();
            match marker {
                WorkspaceMarkerStatus::PresentUnverified => {
                    fs::write(directory.join(OWNER_MARKER), b"unverified token").unwrap();
                }
                WorkspaceMarkerStatus::Missing => {}
                WorkspaceMarkerStatus::UnsafeOrChanged => {
                    let source = self.0.join("shared-marker");
                    fs::write(&source, b"untrusted").unwrap();
                    fs::hard_link(source, directory.join(OWNER_MARKER)).unwrap();
                }
                WorkspaceMarkerStatus::Unobservable => unreachable!(),
            }
            directory
        }
    }

    impl Drop for Root {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn reports_marker_states_without_reading_or_removing_workspace_content() {
        let root = Root::new();
        let present = root.candidate("attempt-1-a-2-3", WorkspaceMarkerStatus::PresentUnverified);
        let missing = root.candidate("attempt-1-b-2-3", WorkspaceMarkerStatus::Missing);
        let linked = root.candidate("attempt-1-c-2-3", WorkspaceMarkerStatus::UnsafeOrChanged);
        fs::write(present.join("output"), b"preserve-me").unwrap();
        fs::write(root.0.join("ordinary-file"), b"unclassified").unwrap();

        let inventory = inspect_workspace_root(&root.0).unwrap();
        assert_eq!(inventory.candidate_count, 3);
        assert_eq!(inventory.omitted_candidates, 0);
        assert_eq!(inventory.unclassified_entries, 2);
        assert_eq!(
            inventory
                .candidates
                .iter()
                .map(|candidate| (candidate.name.as_str(), candidate.marker))
                .collect::<Vec<_>>(),
            [
                ("attempt-1-a-2-3", WorkspaceMarkerStatus::PresentUnverified),
                ("attempt-1-b-2-3", WorkspaceMarkerStatus::Missing),
                ("attempt-1-c-2-3", WorkspaceMarkerStatus::UnsafeOrChanged),
            ]
        );
        assert_eq!(fs::read(present.join("output")).unwrap(), b"preserve-me");
        assert!(missing.is_dir());
        assert!(linked.join(OWNER_MARKER).exists());

        for index in 0..=MAX_REPORTED_WORKSPACE_CANDIDATES {
            let name = format!("bulk-{index:03}-a-b-c");
            fs::create_dir(root.0.join(name)).unwrap();
        }
        let bounded = inspect_workspace_root(&root.0).unwrap();
        assert_eq!(
            bounded.candidate_count,
            3 + MAX_REPORTED_WORKSPACE_CANDIDATES + 1
        );
        assert_eq!(bounded.omitted_candidates, 4);
        assert_eq!(bounded.candidates.len(), MAX_REPORTED_WORKSPACE_CANDIDATES);
        assert_eq!(bounded.candidates.first().unwrap().name, "attempt-1-a-2-3");
        assert_eq!(bounded.candidates.last().unwrap().name, "bulk-252-a-b-c");
    }

    #[test]
    fn rejects_non_directory_roots_and_unrecognized_names_never_become_candidates() {
        let root = Root::new();
        let file = root.0.join("not-a-root");
        fs::write(&file, b"x").unwrap();
        assert!(matches!(
            inspect_workspace_root(&file),
            Err(WorkspaceError::InvalidRoot)
        ));
        fs::create_dir(root.0.join("attempt-1-g-2-3")).unwrap();
        fs::create_dir(root.0.join("attempt-1-2-3-extra")).unwrap();
        let inventory = inspect_workspace_root(&root.0).unwrap();
        assert_eq!(inventory.candidate_count, 0);
        assert_eq!(inventory.unclassified_entries, 3);

        for index in 0..=MAX_WORKSPACE_SCAN_ENTRIES {
            fs::write(root.0.join(format!("entry-{index:05}")), []).unwrap();
        }
        assert!(matches!(
            inspect_workspace_root(&root.0),
            Err(WorkspaceError::TooManyEntries)
        ));
    }
}
