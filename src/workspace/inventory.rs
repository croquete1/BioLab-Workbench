//! Inventário só de leitura para diagnóstico de áreas sem guarda em memória.

use super::{
    device_of, directory_id, file_id, is_real_dir, is_real_file, same_device, valid_task_id,
    ObjectReference, TaskWorkspace, WorkspaceError, MAX_MARKER_BYTES, OWNER_MARKER,
};
use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs;
use std::path::Path;
use std::time::SystemTime;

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

pub(crate) type FileId = (u64, u64);

/// Metadados observáveis. Nunca inclui o token nem permite recriar TaskWorkspace.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct AreaStamp {
    pub(crate) directory: FileId,
    pub(crate) marker: FileId,
    pub(crate) marker_bytes: u64,
}

impl TaskWorkspace {
    pub(crate) fn area_stamp(&self) -> AreaStamp {
        AreaStamp {
            directory: self.identity.file_id,
            marker: self.identity.marker_id,
            marker_bytes: self.identity.token.len() as u64,
        }
    }
}

#[derive(Clone, PartialEq, Eq)]
pub(crate) struct RootScan {
    pub(crate) candidates: BTreeMap<String, Result<AreaStamp, WorkspaceMarkerStatus>>,
    pub(crate) unclassified_entries: usize,
}

/// Enumera candidatos com nomes gerados pelo projeto. Não lê saídas, não percorre
/// subpastas e não transforma um marcador em autoridade para reabrir ou apagar.
pub fn inspect_workspace_root(root: &Path) -> Result<WorkspaceInventory, WorkspaceError> {
    let scan = scan_root(root, None)?;
    let candidate_count = scan.candidates.len();
    let omitted_candidates = candidate_count.saturating_sub(MAX_REPORTED_WORKSPACE_CANDIDATES);
    let candidates = scan
        .candidates
        .into_iter()
        .take(MAX_REPORTED_WORKSPACE_CANDIDATES)
        .map(|(name, observation)| WorkspaceCandidate {
            name,
            marker: observation
                .err()
                .unwrap_or(WorkspaceMarkerStatus::PresentUnverified),
        })
        .collect();
    Ok(WorkspaceInventory {
        candidate_count,
        omitted_candidates,
        unclassified_entries: scan.unclassified_entries,
        candidates,
    })
}

/// A fila com registo persistente tem de poder voltar a enumerar a raiz.
/// Contar todas as entradas, incluindo trabalho alheio, sem o inspecionar.
pub(crate) fn require_scan_capacity(root: &Path, additional: usize) -> Result<(), WorkspaceError> {
    let remaining = MAX_WORKSPACE_SCAN_ENTRIES
        .checked_sub(additional)
        .ok_or(WorkspaceError::TooManyEntries)?;
    for (index, entry) in fs::read_dir(root)?.enumerate() {
        entry?;
        if index >= remaining {
            return Err(WorkspaceError::TooManyEntries);
        }
    }
    Ok(())
}

pub(crate) fn scan_root(root: &Path, expected: Option<FileId>) -> Result<RootScan, WorkspaceError> {
    scan(root, expected, None)
}

// Os tempos distinguem alterações observáveis. Não provam identidade nem ordem.
#[derive(Default, PartialEq, Eq)]
struct EntryObservation {
    directory: Option<FileId>,
    created: Option<SystemTime>,
    marker_created: Option<SystemTime>,
    marker_modified: Option<SystemTime>,
}

/// Só durante a revisão. Nomes nativos sem conversões com perda e, se
/// observado, o ID da pasta candidata mesmo quando falta o marcador.
/// Não abrir entradas alheias nem incluir os seus nomes num relatório.
#[derive(PartialEq, Eq)]
pub(crate) struct ReviewScan {
    pub(crate) inventory: RootScan,
    entries: BTreeMap<OsString, EntryObservation>,
}

impl ReviewScan {
    /// Apenas na primeira leitura. A segunda compara os mesmos IDs enquanto
    /// estas referências impedem a reutilização, sem duplicar os descritores.
    pub(crate) fn retain(
        &self,
        root: &Path,
        expected: FileId,
    ) -> Result<Vec<ObjectReference>, WorkspaceError> {
        let originals = vec![ObjectReference::directory(root, expected)?];
        // Em Windows manter um descendente aberto impede renomear a raiz.
        // Conferir o índice de ficheiro e os atributos nas duas enumerações.
        #[cfg(target_os = "linux")]
        let mut originals = originals;
        #[cfg(target_os = "linux")]
        for (name, stamp) in &self.inventory.candidates {
            let Some(directory) = self
                .entries
                .get(std::ffi::OsStr::new(name))
                .and_then(|seen| seen.directory)
            else {
                continue;
            };
            let path = root.join(name);
            originals.push(ObjectReference::directory(&path, directory)?);
            if let Ok(stamp) = stamp {
                originals.push(ObjectReference::marker(
                    &path.join(OWNER_MARKER),
                    stamp.marker,
                )?);
            }
        }
        Ok(originals)
    }
}

pub(crate) fn review_root(root: &Path, expected: FileId) -> Result<ReviewScan, WorkspaceError> {
    let mut entries = BTreeMap::new();
    let inventory = scan(root, Some(expected), Some(&mut entries))?;
    Ok(ReviewScan { inventory, entries })
}

fn scan(
    root: &Path,
    expected: Option<FileId>,
    mut entries: Option<&mut BTreeMap<OsString, EntryObservation>>,
) -> Result<RootScan, WorkspaceError> {
    let original_id = directory_id(root).map_err(|_| WorkspaceError::InvalidRoot)?;
    if expected.is_some_and(|id| id != original_id) {
        return Err(WorkspaceError::IdentityChanged);
    }
    let canonical = fs::canonicalize(root).map_err(|_| WorkspaceError::InvalidRoot)?;
    let canonical_metadata =
        fs::symlink_metadata(&canonical).map_err(|_| WorkspaceError::InvalidRoot)?;
    if !is_real_dir(&canonical_metadata)
        || file_id(&canonical, &canonical_metadata).ok() != Some(original_id)
    {
        return Err(WorkspaceError::InvalidRoot);
    }
    let expected_device = device_of(&canonical_metadata);

    let mut candidates = BTreeMap::new();
    let mut unclassified_entries = 0_usize;
    let mut scanned = 0_usize;
    // Além do máximo de 10 000 entradas, limitar os bytes retidos em memória.
    let mut remaining_name_bytes = 8 * 1024 * 1024_usize;
    for entry in fs::read_dir(&canonical)? {
        scanned = scanned
            .checked_add(1)
            .ok_or(WorkspaceError::TooManyEntries)?;
        if scanned > MAX_WORKSPACE_SCAN_ENTRIES {
            return Err(WorkspaceError::TooManyEntries);
        }
        let native = entry?.file_name();
        let mut observed = EntryObservation::default();
        if let Some(name) = native.to_str().filter(|n| is_generated_workspace_name(n)) {
            let stamp = observe(&canonical.join(name), expected_device, &mut observed);
            if candidates.insert(name.to_owned(), stamp).is_some() {
                return Err(WorkspaceError::IdentityChanged);
            }
        } else {
            unclassified_entries += 1;
        }
        if let Some(names) = entries.as_deref_mut() {
            remaining_name_bytes = remaining_name_bytes
                .checked_sub(native.len())
                .ok_or(WorkspaceError::TooManyEntries)?;
            if names.insert(native, observed).is_some() {
                return Err(WorkspaceError::IdentityChanged);
            }
        }
    }
    if directory_id(root)? != original_id || directory_id(&canonical)? != original_id {
        return Err(WorkspaceError::IdentityChanged);
    }
    Ok(RootScan {
        candidates,
        unclassified_entries,
    })
}

fn observe(
    directory: &Path,
    expected_device: Option<u64>,
    observed: &mut EntryObservation,
) -> Result<AreaStamp, WorkspaceMarkerStatus> {
    use WorkspaceMarkerStatus::{Unobservable, UnsafeOrChanged};
    let metadata = fs::symlink_metadata(directory).map_err(|_| Unobservable)?;
    if !is_real_dir(&metadata) || !same_device(expected_device, &metadata) {
        return Err(UnsafeOrChanged);
    }
    let id = file_id(directory, &metadata).map_err(|_| Unobservable)?;
    observed.directory = Some(id);
    observed.created = metadata.created().ok();
    let marker = directory.join(OWNER_MARKER);
    let result = match fs::symlink_metadata(&marker) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            Err(WorkspaceMarkerStatus::Missing)
        }
        Err(_) => Err(Unobservable),
        Ok(metadata)
            if same_device(expected_device, &metadata)
                && is_real_file(&marker, &metadata)
                && metadata.len() <= MAX_MARKER_BYTES =>
        {
            observed.marker_created = metadata.created().ok();
            observed.marker_modified = metadata.modified().ok();
            Ok(AreaStamp {
                directory: id,
                marker: file_id(&marker, &metadata).map_err(|_| Unobservable)?,
                marker_bytes: metadata.len(),
            })
        }
        Ok(_) => Err(UnsafeOrChanged),
    };
    if directory_id(directory).ok() != Some(id) {
        return Err(UnsafeOrChanged);
    }
    result
}

pub(crate) fn valid_attempt_name(name: &str) -> bool {
    let Some(suffix) = name.strip_prefix("attempt-") else {
        return false;
    };
    let mut parts = suffix.split('-');
    [8, 32, 16].into_iter().all(|length| {
        parts.next().is_some_and(|part| {
            lower_hex(part, length) && (part.len() == 1 || !part.starts_with('0'))
        })
    }) && parts.next().is_none()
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
