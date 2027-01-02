//! Raiz de escrita de produção. Nunca aceitar configuração do processo.
use crate::workspace::directory_id;
use std::path::{Component, Path};

pub(super) fn development() -> bool {
    cfg!(debug_assertions)
        && option_env!("BIOLAB_QUOTA_LEDGER_PATH").is_none()
        && option_env!("BIOLAB_QUOTA_LEDGER_ID").is_none()
        && option_env!("BIOLAB_QUOTA_ROOT_PATH").is_none()
        && option_env!("BIOLAB_QUOTA_ROOT_ID").is_none()
        && option_env!("BIOLAB_QUOTA_VOLUME").is_none()
        && option_env!("BIOLAB_QUOTA_MINIMUM").is_none()
}

pub(crate) fn file(path: &Path) -> bool {
    path.file_name().is_some() && path.parent().is_some_and(directory)
}

pub(crate) fn directory(path: &Path) -> bool {
    let ledger = option_env!("BIOLAB_QUOTA_LEDGER_PATH");
    let root = option_env!("BIOLAB_QUOTA_ROOT_PATH");
    let id = option_env!("BIOLAB_QUOTA_ROOT_ID");
    match (ledger, root, id, option_env!("BIOLAB_QUOTA_LEDGER_ID")) {
        (None, None, None, None) => development(),
        (Some(ledger), Some(root), Some(id), Some(_)) => {
            check(Path::new(ledger), Path::new(root), id, path).is_some()
        }
        _ => false,
    }
}

pub(super) fn bound_ledger(parent: (u64, u64), file: (u64, u64)) -> bool {
    option_env!("BIOLAB_QUOTA_LEDGER_ID").is_some_and(|id| {
        id == format!(
            "{:016x} {:016x} {:016x} {:016x}",
            parent.0, parent.1, file.0, file.1
        )
    })
}

fn clean(path: &Path) -> bool {
    #[cfg(windows)]
    if !matches!(path.components().next(), Some(Component::Prefix(prefix))
        if matches!(prefix.kind(), std::path::Prefix::Disk(_) | std::path::Prefix::VerbatimDisk(_)))
    {
        return false;
    }
    path.is_absolute()
        && !path.components().any(|c| matches!(c, Component::ParentDir))
        && path
            .ancestors()
            .collect::<Vec<_>>()
            .into_iter()
            .rev()
            .all(|p| directory_id(p).is_ok())
}

fn check(ledger: &Path, root: &Path, id: &str, path: &Path) -> Option<()> {
    let parent = ledger.parent()?;
    if !clean(root)
        || !clean(parent)
        || root.parent().is_none()
        || path.components().any(|c| matches!(c, Component::ParentDir))
    {
        return None;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if parent.symlink_metadata().ok()?.mode() & 0o022 != 0 {
            return None;
        }
    }
    let metadata = ledger.symlink_metadata().ok()?;
    if !crate::workspace::is_real_file(ledger, &metadata) {
        return None;
    }
    let file = crate::workspace::file_id(ledger, &metadata).ok()?;
    let folder = directory_id(parent).ok()?;
    if !bound_ledger(folder, file) {
        return None;
    }
    let expected = directory_id(root).ok()?;
    if expected.1 == 0
        || id != format!("{:016x} {:016x}", expected.0, expected.1)
        || folder.0 != expected.0
        || file.0 != expected.0
    {
        return None;
    }
    let base = root.canonicalize().ok()?;
    if parent.canonicalize().ok()?.starts_with(&base) {
        return None;
    }
    let absolute = std::path::absolute(if path.as_os_str().is_empty() {
        Path::new(".")
    } else {
        path
    })
    .ok()?;
    if !clean(&absolute) {
        return None;
    }
    let destination = absolute.canonicalize().ok()?;
    destination.strip_prefix(&base).ok()?;
    // Conferir o volume de cada componente, incluindo montagens intermédias.
    for folder in destination.ancestors() {
        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            if folder.symlink_metadata().ok()?.mode() & 0o022 != 0 {
                return None;
            }
        }
        let current = directory_id(folder).ok()?;
        if current.0 != expected.0 {
            return None;
        }
        if folder == base {
            return (current == expected && directory_id(root).ok()? == expected).then_some(());
        }
    }
    None
}
