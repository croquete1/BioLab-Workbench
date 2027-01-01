//! Reserva conjunta dos documentos privados em vias de publicação.
use super::{history::MAX_HISTORY_BYTES, MAX_TRACKED_BYTES};
use std::sync::Mutex;
pub(crate) mod ledger;
pub(crate) mod root;

// Um histórico e dois documentos completos. Cada candidato, mesmo vazio,
// ocupa pelo menos uma unidade. A unidade não mede os blocos do volume.
const UNIT: usize = 64 * 1024;
const LIMIT: usize = MAX_HISTORY_BYTES + 2 * MAX_TRACKED_BYTES;
// Até 640 posições. Sem prova de remoção, só o fim do processo
// termina a exclusão nativa. Não guardar nomes nem conteúdo.
static RESIDUES: Mutex<Vec<biolab_native_quota::Lease>> = Mutex::new(Vec::new());
static ACTIVE: Mutex<usize> = Mutex::new(0);

pub(crate) struct Reservation<'a> {
    pool: &'a Mutex<usize>,
    charge: usize,
    pending: bool,
    registered: bool,
    leases: Vec<biolab_native_quota::Lease>,
    pub(super) bound: usize,
}

pub(crate) fn reserve(bytes: usize) -> Option<Reservation<'static>> {
    // Limite por objeto da pré-alocação nativa, antes de criar pastas.
    if bytes > MAX_HISTORY_BYTES {
        return None;
    }
    registered(bytes)
}

fn registered(bytes: usize) -> Option<Reservation<'static>> {
    let mut entry = claim(bytes)?;
    if !ledger::change(entry.charge, true) {
        return None;
    }
    entry.registered = true;
    Some(entry)
}

fn claim(bytes: usize) -> Option<Reservation<'static>> {
    let mut reservation = acquire(&ACTIVE, bytes)?;
    reservation.leases = biolab_native_quota::reserve(
        biolab_native_quota::Pool::Publication,
        reservation.charge / UNIT,
    )
    .ok()?;
    Some(reservation)
}

fn acquire(pool: &Mutex<usize>, bound: usize) -> Option<Reservation<'_>> {
    let charge = bound.max(1).checked_next_multiple_of(UNIT)?;
    let mut used = pool.lock().ok()?;
    *used = used.checked_add(charge).filter(|&n| n <= LIMIT)?;
    Some(Reservation {
        pool,
        charge,
        leases: Vec::new(),
        pending: false,
        registered: false,
        bound,
    })
}

impl Reservation<'_> {
    #[cfg(test)]
    pub(super) fn removal_pending(&self) -> bool {
        self.pending
    }

    pub(crate) fn track_private(&mut self) {
        self.pending = true;
    }

    pub(crate) fn confirm_removed(&mut self) {
        self.pending = false;
    }

    // A reserva cobre o candidato inteiro até à substituição. Só a parte
    // já debitada ao documento anterior pode voltar ao saldo disponível.
    pub(super) fn published(&mut self, previous_len: Option<usize>) {
        let Some(previous) = previous_len else { return };
        let Some(covered) = previous.max(1).checked_next_multiple_of(UNIT) else {
            return;
        };
        let refundable = covered.min(self.charge);
        if refundable < self.charge {
            RESIDUES
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .extend(self.leases.drain(refundable / UNIT..));
            self.charge = refundable;
        }
        self.confirm_removed();
    }

    pub(crate) fn prepare(&self, file: &std::fs::File) -> std::io::Result<bool> {
        if !self.permits(file, 0)? {
            return Ok(false);
        }
        biolab_native_quota::prepare(file, self.charge)?;
        self.ready(file)
    }

    pub(super) fn ready(&self, file: &std::fs::File) -> std::io::Result<bool> {
        if !self.permits(file, 0)? {
            return Ok(false);
        }
        #[cfg(windows)]
        return Ok(biolab_native_quota::allocation(file, 0)? == self.charge as u64);
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::MetadataExt;
            Ok(file.metadata()?.blocks().checked_mul(512) == Some(self.charge as u64))
        }
        #[cfg(not(any(windows, target_os = "linux")))]
        Ok(false)
    }

    pub(crate) fn permits(&self, file: &std::fs::File, bytes: usize) -> std::io::Result<bool> {
        let info = file.metadata()?;
        if !info.is_file() || bytes > self.bound || info.len() != bytes as u64 {
            return Ok(false);
        }
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::MetadataExt;
            Ok(self.fits_blocks(info.blocks()))
        }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            const SPARSE_OR_COMPRESSED: u32 = 0x200 | 0x800;
            Ok(info.file_attributes() & (SPARSE_OR_COMPRESSED | 0x400) == 0
                && biolab_native_quota::allocation(file, info.len())? <= self.charge as u64)
        }
        #[cfg(not(any(windows, target_os = "linux")))]
        Ok(false)
    }

    #[cfg(any(target_os = "linux", test))]
    fn fits_blocks(&self, blocks: u64) -> bool {
        blocks
            .checked_mul(512)
            .is_some_and(|size| size <= self.charge as u64)
    }
}

impl Drop for Reservation<'_> {
    fn drop(&mut self) {
        if self.pending || (self.registered && !ledger::change(self.charge, false)) {
            RESIDUES
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .append(&mut self.leases);
            return;
        }
        if let Ok(mut used) = self.pool.lock() {
            *used -= self.charge;
        }
    }
}

#[cfg(test)]
pub(crate) fn retained_units() -> usize {
    RESIDUES.lock().unwrap().len()
}

#[cfg(test)]
pub(super) fn check_contention() {
    let home = crate::workspace::TaskWorkspace::create(&std::env::temp_dir(), "ledger").unwrap();
    ledger::check_restart(home.path());
    home.finish().unwrap();
    let pool = Mutex::new(0);
    assert!(acquire(&pool, usize::MAX).is_none());
    let history = acquire(&pool, MAX_HISTORY_BYTES).unwrap();
    let queue = acquire(&pool, MAX_TRACKED_BYTES).unwrap();
    let gate = std::sync::Barrier::new(2);
    let race = || {
        gate.wait();
        acquire(&pool, MAX_TRACKED_BYTES)
    };
    let (a, b) = std::thread::scope(|scope| {
        let other = scope.spawn(race);
        (race(), other.join().unwrap())
    });
    assert_ne!(a.is_some(), b.is_some());
    assert!(acquire(&pool, 0).is_none());
    drop((a, b, queue, history));
    let empty = acquire(&pool, 0).unwrap();
    assert!(acquire(&pool, LIMIT - UNIT + 1).is_none());
    assert!(empty.fits_blocks(128));
    assert!(!empty.fits_blocks(129));
    assert!(!empty.fits_blocks(u64::MAX));
    drop(empty);
    assert!(acquire(&pool, LIMIT).is_some());
    let mut cleaned = acquire(&pool, UNIT).unwrap();
    cleaned.track_private();
    cleaned.confirm_removed();
    drop(cleaned);
    let mut abandoned = acquire(&pool, LIMIT).unwrap();
    abandoned.track_private();
    drop(abandoned);
    assert!(acquire(&pool, 0).is_none());
}

// Conferir a pasta protegida em cada publicação, mesmo depois de reiniciar.
// O nome apenas seleciona candidatos para contabilização, nunca para limpeza.
pub(super) fn account_previous(
    path: &std::path::Path,
) -> std::io::Result<Option<Reservation<'static>>> {
    let total = measure(path, None)?;
    if total == 0 {
        return Ok(None);
    }
    registered(total)
        .map(Some)
        .ok_or_else(|| std::io::ErrorKind::QuotaExceeded.into())
}

// O próprio temporário já dispõe de parcela. Só o seu nome verificado
// pode ficar fora da segunda medição da pasta de destino.
pub(super) fn still_covered(
    path: &std::path::Path,
    own: Option<&std::ffi::OsStr>,
    prior: Option<&Reservation<'_>>,
) -> bool {
    measure(path, own).is_ok_and(|bytes| bytes <= prior.map_or(0, |p| p.charge))
}

fn measure(path: &std::path::Path, own: Option<&std::ffi::OsStr>) -> std::io::Result<usize> {
    use std::{fs, io};
    let parent = path.parent().ok_or(io::ErrorKind::InvalidInput)?;
    let parent = if parent.as_os_str().is_empty() {
        std::path::Path::new(".")
    } else {
        parent
    };
    let mut total = 0usize;
    for (index, item) in fs::read_dir(parent)?.enumerate() {
        if index >= crate::workspace::MAX_WORKSPACE_SCAN_ENTRIES {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let item = item?;
        let name = item.file_name();
        if Some(name.as_os_str()) == own {
            continue;
        }
        let name = name.to_string_lossy();
        let queue = name.rsplit_once(".tmp-").is_some_and(|(_, tail)| {
            let mut parts = tail.split('-');
            let number = |part: &str| !part.is_empty() && part.bytes().all(|b| b.is_ascii_digit());
            parts.next().is_some_and(number)
                && parts.next().is_none_or(number)
                && parts.next().is_none()
        });
        let report = name.ends_with(".tmp")
            && (name.starts_with(".biolab-history-") || name.starts_with(".biolab-output-"));
        if !queue && !report {
            continue;
        }
        let info = fs::symlink_metadata(item.path())?;
        if !info.is_file() {
            continue;
        }
        let bytes = occupied(&item, &info)?.max(info.len()).max(1);
        let charge = usize::try_from(bytes)
            .ok()
            .and_then(|n| n.checked_next_multiple_of(UNIT))
            .ok_or(io::ErrorKind::InvalidData)?;
        total = total
            .checked_add(charge)
            .filter(|n| *n <= LIMIT)
            .ok_or(io::ErrorKind::QuotaExceeded)?;
    }
    Ok(total)
}

#[cfg(target_os = "linux")]
fn occupied(_: &std::fs::DirEntry, info: &std::fs::Metadata) -> std::io::Result<u64> {
    use std::os::unix::fs::MetadataExt;
    info.blocks()
        .checked_mul(512)
        .ok_or_else(|| std::io::ErrorKind::InvalidData.into())
}

#[cfg(windows)]
fn occupied(item: &std::fs::DirEntry, info: &std::fs::Metadata) -> std::io::Result<u64> {
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
    // FILE_READ_ATTRIBUTES e FILE_FLAG_OPEN_REPARSE_POINT, sem acesso ao conteúdo.
    let file = std::fs::File::options()
        .access_mode(0x80)
        .custom_flags(0x0020_0000)
        .open(item.path())?;
    if (info.file_attributes() | file.metadata()?.file_attributes()) & 0x400 != 0 {
        return Err(std::io::ErrorKind::InvalidData.into());
    }
    biolab_native_quota::allocation(&file, info.len())
}

#[cfg(not(any(windows, target_os = "linux")))]
fn occupied(_: &std::fs::DirEntry, _: &std::fs::Metadata) -> std::io::Result<u64> {
    Err(std::io::ErrorKind::Unsupported.into())
}
