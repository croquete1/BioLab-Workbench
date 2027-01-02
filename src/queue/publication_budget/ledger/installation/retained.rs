//! Limite inferior observado sob o bloqueio do registo. Nunca concede crédito.
use super::invalid;
use crate::workspace::{directory_id, file_id, is_real_file};
use std::io;
use std::path::Path;

const BATCHES: [&str; 3] = ["workspace-demo", "queue-reports", "hardware-reports"];

fn occupied(path: &Path, info: &std::fs::Metadata, volume: u64) -> io::Result<u64> {
    let identity = file_id(path, info)?;
    if identity.0 != volume || identity.1 == 0 || !is_real_file(path, info) {
        return Err(invalid());
    }
    #[cfg(unix)]
    let bytes = {
        use std::os::unix::fs::MetadataExt;
        info.blocks().checked_mul(512).ok_or_else(invalid)?
    };
    #[cfg(windows)]
    let bytes = {
        use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
        // Recusar compressão, ficheiro disperso ou reparse point.
        if info.file_attributes() & (0x800 | 0x200 | 0x400) != 0 {
            return Err(invalid());
        }
        let file = std::fs::File::options()
            .read(true)
            .custom_flags(0x0020_0000)
            .open(path)?;
        if crate::workspace::handle_id(&file).ok() != Some(identity) {
            return Err(invalid());
        }
        biolab_native_quota::allocation(&file, info.len())?
    };
    let current = path.symlink_metadata()?;
    if current.len() != info.len()
        || !is_real_file(path, &current)
        || file_id(path, &current)? != identity
    {
        return Err(invalid());
    }
    Ok(bytes
        .max(info.len())
        .max(1)
        .div_ceil(super::super::UNIT as u64))
}

fn count(folder: &Path, volume: u64, batch: bool, remaining: &mut u64) -> io::Result<()> {
    let id = directory_id(folder).map_err(|_| invalid())?;
    if id.0 != volume {
        return Err(invalid());
    }
    for (index, entry) in folder.read_dir()?.enumerate() {
        if index >= 10_000 {
            return Err(invalid());
        }
        let entry = entry?;
        let path = entry.path();
        let info = path.symlink_metadata()?;
        let name = entry.file_name();
        let name = name.to_string_lossy();
        let units = if !batch && BATCHES.contains(&name.as_ref()) {
            count(&path, volume, true, remaining)?;
            1
        } else if !batch && info.is_dir() {
            if directory_id(&path).is_err() || BATCHES.iter().any(|n| name.eq_ignore_ascii_case(n))
            {
                return Err(invalid());
            }
            continue;
        } else {
            if !info.is_file() {
                return Err(invalid());
            }
            occupied(&path, &info, volume)?
        };
        *remaining = remaining.checked_sub(units).ok_or_else(invalid)?;
    }
    if directory_id(folder).ok() != Some(id) {
        return Err(invalid());
    }
    Ok(())
}

pub(super) fn check(root: &Path, used: usize, refund: usize) -> io::Result<()> {
    let volume = directory_id(root).map_err(|_| invalid())?.0;
    let mut remaining = used.checked_sub(refund).ok_or_else(invalid)? as u64;
    count(root, volume, false, &mut remaining)
}

#[cfg(test)]
pub(super) fn regression(parent: &Path) {
    let root = parent.join("retained");
    let batch = root.join(BATCHES[0]);
    std::fs::create_dir_all(&batch).unwrap();
    let member = batch.join("report");
    let direct = root.join("direct");
    std::fs::write(&member, b"report").unwrap();
    std::fs::write(&direct, vec![1; super::super::UNIT + 1]).unwrap();
    assert!(check(&root, 3, 0).is_err());
    assert!(check(&root, 4, 1).is_err());
    check(&root, 5, 1).unwrap();
    std::fs::remove_file(member).unwrap();
    std::fs::remove_file(direct).unwrap();
    std::fs::remove_dir(batch).unwrap();
    std::fs::remove_dir(root).unwrap();
}
