//! Reserva conjunta dos documentos privados em vias de publicação.
use super::{history::MAX_HISTORY_BYTES, MAX_TRACKED_BYTES};
use std::sync::Mutex;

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
    leases: Vec<biolab_native_quota::Lease>,
    pub(super) bound: usize,
}

pub(crate) fn reserve(bytes: usize) -> Option<Reservation<'static>> {
    // Limite por objeto da pré-alocação nativa, antes de criar pastas.
    if bytes > MAX_HISTORY_BYTES {
        return None;
    }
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
        bound,
    })
}

impl Reservation<'_> {
    pub(crate) fn track_private(&mut self) {
        self.pending = true;
    }

    pub(crate) fn confirm_removed(&mut self) {
        self.pending = false;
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
        if self.pending {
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
