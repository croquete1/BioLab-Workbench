//! Cada transação conserva o bloqueio físico apenas durante a atualização.
//! Nunca deduzir a dívida inicial a partir da pasta que vai receber a saída.
mod retained;
use super::{invalid, Id, Ledger};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[derive(Default)]
struct Domain {
    identity: Option<(Id, Id)>,
    owned: usize,
    blocked: bool,
}

static DOMAIN: Mutex<Domain> = Mutex::new(Domain {
    identity: None,
    owned: 0,
    blocked: false,
});

fn location() -> io::Result<(PathBuf, bool)> {
    select(
        option_env!("BIOLAB_QUOTA_LEDGER_PATH"),
        super::super::root::development(),
    )
}

fn select(configured: Option<&str>, development: bool) -> io::Result<(PathBuf, bool)> {
    if let Some(path) = configured {
        let path = PathBuf::from(path);
        if !path.is_absolute() {
            return Err(invalid());
        }
        return Ok((path, false));
    }
    // Uma cópia de produção nunca inicia um saldo novo junto do binário.
    if !development {
        return Err(io::ErrorKind::NotFound.into());
    }
    let exe = std::env::current_exe()?;
    Ok((
        exe.parent()
            .ok_or_else(invalid)?
            .join(".biolab-state-v1")
            .join("biolab-quota-v1.blq"),
        true,
    ))
}

fn create_folder(parent: &Path) -> io::Result<bool> {
    #[cfg(unix)]
    let result = {
        use std::os::unix::fs::DirBuilderExt;
        std::fs::DirBuilder::new().mode(0o700).create(parent)
    };
    #[cfg(not(unix))]
    let result = std::fs::create_dir(parent);
    match result {
        Ok(()) => {
            crate::queue::sync_parent(parent)?;
            Ok(true)
        }
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => Ok(false),
        Err(e) => Err(e),
    }
}

pub(super) fn lock(file: &std::fs::File) -> io::Result<()> {
    use std::fs::TryLockError;
    let start = Instant::now();
    loop {
        match file.try_lock() {
            Err(TryLockError::WouldBlock) if start.elapsed() < Duration::from_secs(2) => {
                std::thread::sleep(Duration::from_millis(1));
            }
            result => return result.map_err(io::Error::from),
        }
    }
}

fn acquire(path: &Path, bootstrap: bool) -> io::Result<Ledger> {
    if bootstrap && create_folder(path.parent().ok_or_else(invalid)?)? {
        return Ledger::load(path, true, true);
    }
    // Concorrência com o primeiro arranque ou com outra atualização.
    // Nunca criar o ficheiro se a pasta já existia.
    let start = Instant::now();
    loop {
        match Ledger::load(path, false, true) {
            Err(e)
                if ((bootstrap && e.kind() == io::ErrorKind::NotFound)
                    || e.kind() == io::ErrorKind::WouldBlock
                    || (cfg!(windows) && e.raw_os_error() == Some(32)))
                    && start.elapsed() < Duration::from_secs(2) =>
            {
                std::thread::sleep(Duration::from_millis(5));
            }
            result => return result,
        }
    }
}

fn minimum(raw: Option<&str>) -> Option<usize> {
    let text = raw?;
    let value = text.parse::<usize>().ok()?;
    (value <= super::SLOTS && text == value.to_string()).then_some(value)
}

impl Domain {
    fn apply(&mut self, path: &Path, bootstrap: bool, count: usize, add: bool) -> io::Result<()> {
        if self.blocked {
            return Err(invalid());
        }
        let mut ledger = acquire(path, bootstrap && self.identity.is_none())?;
        let identity = (ledger.parent, ledger.id);
        if !bootstrap
            && option_env!("BIOLAB_QUOTA_LEDGER_PATH").is_some()
            && (!super::super::root::bound_ledger(ledger.parent, ledger.id)
                || !option_env!("BIOLAB_QUOTA_VOLUME")
                    .is_some_and(|pin| biolab_native_quota::matches_volume(&ledger.file, pin)))
        {
            self.blocked = true;
            return Err(invalid());
        }
        let floor = if !bootstrap && option_env!("BIOLAB_QUOTA_LEDGER_PATH").is_some() {
            minimum(option_env!("BIOLAB_QUOTA_MINIMUM")).ok_or_else(invalid)?
        } else {
            0
        };
        if self.identity.is_some_and(|expected| identity != expected)
            || ledger.used < floor + self.owned
        {
            self.blocked = true;
            return Err(invalid());
        }
        if !bootstrap && option_env!("BIOLAB_QUOTA_LEDGER_PATH").is_some() {
            let root = Path::new(option_env!("BIOLAB_QUOTA_ROOT_PATH").ok_or_else(invalid)?);
            retained::check(root, ledger.used, if add { 0 } else { count })?;
            if !super::super::root::directory(root) {
                return Err(invalid());
            }
        }
        self.identity = Some(identity);
        if count == 0 {
            return if ledger.used == super::SLOTS {
                Err(io::ErrorKind::QuotaExceeded.into())
            } else {
                Ok(())
            };
        }
        let next = if add {
            self.owned.checked_add(count)
        } else {
            self.owned.checked_sub(count)
        }
        .ok_or_else(invalid)?;
        if let Err(e) = ledger.change(count, add) {
            self.blocked = ledger.blocked;
            return Err(e);
        }
        self.owned = next;
        Ok(())
    }
}

pub(super) fn change(count: usize, add: bool) -> bool {
    let Ok((path, bootstrap)) = location() else {
        return false;
    };
    if !bootstrap
        && !option_env!("BIOLAB_QUOTA_ROOT_PATH")
            .is_some_and(|path| super::super::root::directory(Path::new(path)))
    {
        return false;
    }
    DOMAIN
        .lock()
        .is_ok_and(|mut domain| domain.apply(&path, bootstrap, count, add).is_ok())
}

#[cfg(test)]
pub(super) fn check(root: &Path) {
    retained::regression(root);
    assert_eq!(minimum(Some("640")), Some(640));
    assert_eq!(minimum(Some("0")), Some(0));
    for raw in [None, Some("641"), Some("01"), Some("+1"), Some("")] {
        assert_eq!(minimum(raw), None);
    }
    let parent = root.join("domain");
    let path = parent.join("biolab-quota-v1.blq");
    assert!(select(None, false).is_err());
    assert!(select(Some(""), true).is_err());
    assert!(select(Some("relative"), false).is_err());
    assert!(select(None, true).unwrap().1);
    let configured = select(Some(path.to_str().unwrap()), false).unwrap();
    assert_eq!(configured, (path.clone(), false));
    let mut a = Domain::default();
    let mut b = Domain::default();
    a.apply(&path, true, 2, true).unwrap();
    b.apply(&configured.0, configured.1, 3, true).unwrap();
    assert!(a.apply(&path, true, 3, false).is_err());
    b.apply(&path, true, 3, false).unwrap();
    let mut restarted = Domain::default();
    assert!(restarted
        .apply(&configured.0, configured.1, super::SLOTS - 1, true)
        .is_err());
    assert!(restarted.apply(&path, true, 1, false).is_err());
    assert_eq!(Ledger::load(&path, false, true).unwrap().used, 2);
    a.apply(&path, true, 2, false).unwrap();
    assert_eq!(Ledger::load(&path, false, true).unwrap().used, 0);
    let bytes = std::fs::read(&path).unwrap();
    let mut full = bytes.clone();
    let start = full.len() - super::SLOTS;
    full[start..].fill(super::USED);
    std::fs::write(&path, &full).unwrap();
    let mut exhausted = Domain::default();
    assert!(exhausted.apply(&path, true, 0, true).is_err());
    assert!(exhausted.apply(&path, true, 1, true).is_err());
    assert_eq!(std::fs::read(&path).unwrap(), full);
    let mut fixed = Domain::default();
    let missing = root.join("missing");
    assert!(fixed
        .apply(&missing.join("biolab-quota-v1.blq"), false, 1, true)
        .is_err());
    assert!(!missing.try_exists().unwrap());
    let mut damaged = bytes.clone();
    *damaged.last_mut().unwrap() = super::USED;
    std::fs::write(&path, &damaged).unwrap();
    assert!(restarted.apply(&path, true, 1, true).is_err());
    assert_eq!(std::fs::read(&path).unwrap(), damaged);
    std::fs::remove_file(&path).unwrap();
    assert!(!create_folder(&parent).unwrap());
    assert!(!path.try_exists().unwrap());
    std::fs::remove_dir(parent).unwrap();
}
