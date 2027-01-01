//! Débito persistente antes da criação. Não inferir limpeza após reinício.
use super::{claim, Reservation, LIMIT, UNIT};
mod installation;
use crate::workspace::{directory_id, handle_id, is_real_file, ObjectReference};
use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

const SLOTS: usize = LIMIT / UNIT;
const FREE: u8 = 0x5a;
const USED: u8 = 0xa5;
type Id = (u64, u64);
static SESSION: OnceLock<Option<Mutex<Ledger>>> = OnceLock::new();

fn invalid() -> io::Error {
    io::ErrorKind::InvalidData.into()
}

struct Ledger {
    file: File,
    path: PathBuf,
    id: Id,
    parent: Id,
    _folder: ObjectReference,
    floor: usize,
    used: usize,
    blocked: bool,
    _debt: Option<Reservation<'static>>,
}

impl Ledger {
    fn open(path: &Path, create: bool) -> io::Result<Self> {
        Self::load(path, create, false)
    }

    fn load(path: &Path, create: bool, shared: bool) -> io::Result<Self> {
        if path
            .components()
            .any(|part| matches!(part, std::path::Component::ParentDir))
            || !path.is_absolute()
            || path.file_name().and_then(|n| n.to_str()) != Some("biolab-quota-v1.blq")
        {
            return Err(invalid());
        }
        let folder = path.parent().ok_or_else(invalid)?;
        let parent = directory_id(folder).map_err(|_| invalid())?;
        let reference = ObjectReference::directory(folder, parent).map_err(|_| invalid())?;
        if !create {
            let metadata = fs::symlink_metadata(path)?;
            if !is_real_file(path, &metadata) {
                return Err(invalid());
            }
            // Não disputar o bloqueio com o criador de um registo ainda vazio.
            if shared && metadata.len() == 0 {
                return Err(io::ErrorKind::WouldBlock.into());
            }
        }
        let mut options = File::options();
        options.read(true).write(true).create_new(create);
        #[cfg(windows)]
        {
            use std::os::windows::fs::OpenOptionsExt;
            // Na instalação os donos aguardam sobre o mesmo objeto. Não
            // permitir substituição. O registo adicional continua exclusivo.
            options
                .share_mode(if shared && !create { 3 } else { 1 })
                .custom_flags(0x0020_0000);
        }
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::OpenOptionsExt;
            // O_NOFOLLOW e O_NONBLOCK em Linux x86-64.
            options.mode(0o600).custom_flags(0o400000 | 0o4000);
        }
        let file = options.open(path)?;
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::MetadataExt;
            if file.metadata()?.mode() & 0o077 != 0 {
                return Err(invalid());
            }
        }
        if shared && !create {
            installation::lock(&file)?;
        } else {
            file.try_lock().map_err(io::Error::from)?;
        }
        let id = handle_id(&file).map_err(|_| invalid())?;
        let mut ledger = Self {
            file,
            path: path.into(),
            id,
            parent,
            _folder: reference,
            floor: 0,
            used: 0,
            blocked: false,
            _debt: None,
        };
        ledger.identity()?;
        if create {
            ledger.file.write_all(ledger.header().as_bytes())?;
            ledger.file.write_all(&[FREE; SLOTS])?;
            ledger.file.sync_all()?;
            super::super::sync_parent(path)?;
        }
        let used = ledger.read()?;
        if !shared && used > 0 {
            ledger._debt = Some(claim(used * UNIT).ok_or(io::ErrorKind::QuotaExceeded)?);
        }
        if !shared {
            ledger.floor = used;
        }
        ledger.used = used;
        Ok(ledger)
    }

    fn header(&self) -> String {
        format!(
            "biolab-quota-v1 {:016x} {:016x} {:016x} {:016x}\n",
            self.parent.0, self.parent.1, self.id.0, self.id.1
        )
    }

    fn identity(&self) -> io::Result<()> {
        if directory_id(self.path.parent().ok_or_else(invalid)?).ok() != Some(self.parent)
            || handle_id(&self.file).ok() != Some(self.id)
            || !is_real_file(&self.path, &fs::symlink_metadata(&self.path)?)
        {
            return Err(invalid());
        }
        ObjectReference::file(&self.path, self.id).map_err(|_| invalid())?;
        Ok(())
    }

    fn read(&mut self) -> io::Result<usize> {
        self.identity()?;
        let header = self.header();
        let mut bytes = vec![0; header.len() + SLOTS];
        if self.file.metadata()?.len() != bytes.len() as u64 {
            return Err(invalid());
        }
        self.file.rewind()?;
        self.file.read_exact(&mut bytes)?;
        let cells = bytes.strip_prefix(header.as_bytes()).ok_or_else(invalid)?;
        let used = cells.iter().take_while(|&&v| v == USED).count();
        if cells[used..].iter().any(|&v| v != FREE) {
            return Err(invalid());
        }
        Ok(used)
    }

    fn change(&mut self, count: usize, add: bool) -> io::Result<()> {
        if self.blocked {
            return Err(invalid());
        }
        let next = if add {
            self.used.checked_add(count)
        } else {
            self.used.checked_sub(count)
        }
        .filter(|&n| (self.floor..=SLOTS).contains(&n))
        .ok_or(io::ErrorKind::QuotaExceeded)?;
        // Uma falha de escrita ou sincronização nunca repõe capacidade.
        self.blocked = true;
        if self.read()? != self.used {
            return Err(invalid());
        }
        let offset = self.header().len() + self.used.min(next);
        self.file.seek(SeekFrom::Start(offset as u64))?;
        self.file
            .write_all(&vec![if add { USED } else { FREE }; count])?;
        self.file.sync_all()?;
        if self.read()? != next {
            return Err(invalid());
        }
        self.used = next;
        self.blocked = false;
        Ok(())
    }
}

/// Criar uma única vez em pasta privada já preparada, sem substituir ficheiros.
pub fn init_quota_ledger(path: &Path) -> io::Result<()> {
    if !super::root::development() {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    if path
        .parent()
        .and_then(Path::file_name)
        .is_some_and(|name| name.eq_ignore_ascii_case(".biolab-state-v1"))
    {
        return Err(invalid());
    }
    Ledger::open(path, true).map(drop)
}

/// Ativar antes da primeira reserva e manter a exclusão até sair.
pub fn use_quota_ledger(path: &Path) -> io::Result<()> {
    if !super::root::file(path) {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    let ledger = Ledger::open(path, false)?;
    SESSION.set(Some(Mutex::new(ledger))).map_err(|_| invalid())
}

pub(super) fn change(bytes: usize, add: bool) -> bool {
    if add {
        if !installation::change(bytes / UNIT, true) {
            return false;
        }
        if !additional(bytes, true) {
            installation::change(bytes / UNIT, false);
            return false;
        }
        true
    } else {
        additional(bytes, false) && installation::change(bytes / UNIT, false)
    }
}

pub(in crate::queue) fn scratch(count: usize, add: bool) -> bool {
    const _: () = assert!(super::super::scratch::SLOT_BYTES == UNIT);
    count > 0 && count <= super::super::scratch::MAX_SLOTS && change(count * UNIT, add)
}

fn additional(bytes: usize, add: bool) -> bool {
    match SESSION.get_or_init(|| None) {
        None => true,
        Some(session) => session
            .lock()
            .is_ok_and(|mut l| super::root::file(&l.path) && l.change(bytes / UNIT, add).is_ok()),
    }
}

#[cfg(test)]
pub(crate) fn check_restart(root: &Path) {
    installation::check(root);
    let path = root.join("biolab-quota-v1.blq");
    assert!(Ledger::open(&path, false).is_err());
    let mut first = Ledger::open(&path, true).unwrap();
    assert!(Ledger::open(&path, true).is_err());
    assert!(Ledger::open(&path, false).is_err());
    first.change(3, true).unwrap();
    first.change(1, false).unwrap();
    drop(first);
    {
        let mut next = Ledger::open(&path, false).unwrap();
        assert_eq!(next.floor, 2);
        assert!(next.change(1, false).is_err());
        assert!(next.change(SLOTS - 1, true).is_err());
        next.change(2, true).unwrap();
        next.change(2, false).unwrap();
        assert_eq!(next.read().unwrap(), 2);
    }
    let bytes = fs::read(&path).unwrap();
    let other = root.join("different");
    fs::create_dir(&other).unwrap();
    let copy = other.join("biolab-quota-v1.blq");
    fs::write(&copy, &bytes).unwrap();
    assert!(Ledger::open(&copy, false).is_err());
    assert_eq!(fs::read(&copy).unwrap(), bytes);
    fs::remove_file(copy).unwrap();
    fs::remove_dir(other).unwrap();
    let mut malformed = bytes;
    *malformed.last_mut().unwrap() = USED;
    fs::write(&path, &malformed).unwrap();
    assert!(Ledger::open(&path, false).is_err());
    assert_eq!(fs::read(&path).unwrap(), malformed);
    fs::remove_file(path).unwrap();
}
