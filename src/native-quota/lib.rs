//! Reservas sem ficheiros de coordenação, sem servidor e sem herança no exec.
#![deny(unsafe_op_in_unsafe_fn)]
use std::io;

#[derive(Clone, Copy)]
pub enum Pool {
    Publication,
    Scratch,
}

pub struct Lease {
    _handle: os::Handle,
}

pub fn reserve(pool: Pool, count: usize) -> io::Result<Vec<Lease>> {
    let (label, capacity) = match pool {
        Pool::Publication => ("publication", 640),
        Pool::Scratch => ("scratch", 32),
    };
    if count == 0 || count > capacity {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let mut batch = Vec::with_capacity(count);
    for index in 0..capacity {
        let name = format!("biolab.quota.v1.{label}.{index}");
        if let Some(handle) = os::claim(&name)? {
            batch.push(Lease { _handle: handle });
            if batch.len() == count {
                return Ok(batch);
            }
        }
    }
    // Ao recusar, devolver inclusive as parcelas parciais deste lote.
    Err(io::ErrorKind::WouldBlock.into())
}

#[cfg(windows)]
pub use os::allocation;

/// Reservar blocos sem alterar o comprimento lógico de um temporário exclusivo.
pub fn prepare(file: &std::fs::File, bytes: usize) -> io::Result<()> {
    if bytes == 0 || bytes > 32 * 1024 * 1024 || file.metadata()?.len() != 0 {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    os::prepare(file, bytes as i64)
}

#[cfg(windows)]
mod os {
    use std::{
        ffi::c_void,
        fs::File,
        io,
        os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
    };
    pub type Handle = OwnedHandle;
    #[repr(C)]
    #[derive(Default)]
    struct Standard {
        allocated: i64,
        eof: i64,
        links: u32,
        pending: u8,
        directory: u8,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn GetFileInformationByHandleEx(
            file: *mut c_void,
            class: i32,
            buf: *mut Standard,
            size: u32,
        ) -> i32;
        fn SetFileInformationByHandle(
            file: *mut c_void,
            class: i32,
            buf: *const i64,
            size: u32,
        ) -> i32;
        fn CreateEventW(
            attributes: *const c_void,
            manual: i32,
            initial: i32,
            name: *const u16,
        ) -> *mut c_void;
        fn GetLastError() -> u32;
    }

    pub fn prepare(file: &File, bytes: i64) -> io::Result<()> {
        // SAFETY: FileAllocationInfo (5) lê um LARGE_INTEGER alinhado.
        // O identificador e o valor permanecem válidos durante a chamada.
        if unsafe { SetFileInformationByHandle(file.as_raw_handle(), 5, &bytes, 8) } == 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }

    pub fn allocation(file: &File, length: u64) -> io::Result<u64> {
        let mut info = Standard::default();
        // SAFETY: File mantém o handle vivo. A classe FileStandardInfo (1)
        // escreve só na estrutura C indicada, com tamanho em bytes.
        let ok = unsafe {
            GetFileInformationByHandleEx(
                file.as_raw_handle(),
                1,
                &mut info,
                std::mem::size_of::<Standard>() as u32,
            )
        };
        if ok == 0 {
            return Err(io::Error::last_os_error());
        }
        if info.directory != 0 || u64::try_from(info.eof) != Ok(length) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        u64::try_from(info.allocated).map_err(|_| io::ErrorKind::InvalidData.into())
    }

    pub fn claim(name: &str) -> io::Result<Option<Handle>> {
        let wide: Vec<u16> = format!("Global\\{name}")
            .encode_utf16()
            .chain([0])
            .collect();
        // SAFETY: nome interno terminado em zero, atributos nulos (sem
        // herança). Consultar o erro antes de qualquer outra chamada.
        let (raw, status) = unsafe {
            let raw = CreateEventW(std::ptr::null(), 0, 0, wide.as_ptr());
            (raw, GetLastError())
        };
        if raw.is_null() {
            return Err(io::Error::from_raw_os_error(status as i32));
        }
        // SAFETY: o resultado não nulo entrega um handle próprio para CloseHandle.
        let handle = unsafe { Handle::from_raw_handle(raw) };
        Ok((status != 183).then_some(handle))
    }
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod os {
    use std::{
        io,
        os::fd::{AsRawFd, FromRawFd, OwnedFd},
    };
    pub type Handle = OwnedFd;
    pub fn prepare(file: &std::fs::File, bytes: i64) -> io::Result<()> {
        // SAFETY: Linux x86-64, off_t de 64 bits, FALLOC_FL_KEEP_SIZE.
        // O descritor continua aberto e o intervalo é positivo e limitado.
        if unsafe { fallocate(file.as_raw_fd(), 1, 0, bytes) } != 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }
    #[repr(C)]
    struct Address {
        family: u16,
        path: [u8; 108],
    }
    extern "C" {
        fn fallocate(fd: i32, mode: i32, offset: i64, length: i64) -> i32;
        fn socket(domain: i32, kind: i32, protocol: i32) -> i32;
        fn bind(fd: i32, addr: *const Address, len: u32) -> i32;
    }
    pub fn claim(name: &str) -> io::Result<Option<Handle>> {
        let mut addr = Address {
            family: 1,
            path: [0; 108],
        };
        addr.path[1..=name.len()].copy_from_slice(name.as_bytes());
        // SAFETY: ABI Linux AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC. Apenas
        // reservar um nome abstrato. Sem listen, connect ou troca de dados.
        let raw = unsafe { socket(1, 1 | 0o2000000, 0) };
        if raw < 0 {
            return Err(io::Error::last_os_error());
        }
        // SAFETY: socket devolveu um descritor novo, transferido uma só vez.
        let fd = unsafe { OwnedFd::from_raw_fd(raw) };
        // SAFETY: comprimento inclui família, zero inicial e nome interno.
        if unsafe { bind(fd.as_raw_fd(), &addr, (3 + name.len()) as u32) } == 0 {
            return Ok(Some(fd));
        }
        let err = io::Error::last_os_error();
        if err.kind() == io::ErrorKind::AddrInUse {
            Ok(None)
        } else {
            Err(err)
        }
    }
}

#[cfg(not(any(windows, all(target_os = "linux", target_arch = "x86_64"))))]
mod os {
    pub type Handle = ();
    pub fn prepare(_: &std::fs::File, _: i64) -> std::io::Result<()> {
        Err(std::io::ErrorKind::Unsupported.into())
    }
    pub fn claim(_: &str) -> std::io::Result<Option<Handle>> {
        Err(std::io::ErrorKind::Unsupported.into())
    }
}

/// Comparar o suporte do descritor bloqueado com a medição do instalador.
/// O saldo lógico não pode alargar o volume.
pub fn matches_volume(file: &std::fs::File, pin: &str) -> bool {
    // A biblioteca final não aceita o perfil do ensaio entre instalações.
    #[cfg(debug_assertions)]
    if pin == "fixture-v1" {
        return true;
    }
    volume(file).is_some_and(|(identity, bytes)| matches_capacity(pin, &identity, bytes))
}

fn matches_capacity(pin: &str, identity: &str, bytes: u64) -> bool {
    bytes > 0 && bytes <= 40 * 1024 * 1024 && pin == format!("{identity}|{bytes}")
}

#[cfg(all(
    target_os = "linux",
    target_arch = "x86_64",
    target_pointer_width = "64"
))]
fn volume(file: &std::fs::File) -> Option<(String, u64)> {
    use std::{io::Read, os::fd::AsRawFd};
    // ABI statfs de Linux x86-64, incluindo f_fsid e os campos de reserva.
    #[repr(C)]
    #[derive(Default)]
    struct Stats {
        kind: u64,
        block_size: u64,
        blocks: u64,
        counts: [u64; 4],
        fsid: [i32; 2],
        name_max: u64,
        fragment: u64,
        flags: u64,
        spare: [u64; 4],
    }
    const _: () = assert!(std::mem::size_of::<Stats>() == 120);
    extern "C" {
        fn fstatfs(fd: i32, stats: *mut Stats) -> i32;
    }
    let fd = file.as_raw_fd();
    let mut stats = Stats::default();
    // SAFETY: o descritor emprestado permanece aberto e Stats tem o layout nativo.
    if unsafe { fstatfs(fd, &mut stats) } != 0
        || stats.kind != 0xef53
        || stats.flags & 15 != 14 // rw, nosuid, nodev, noexec
        || stats.fragment == 0
        || stats.fragment != stats.block_size
    {
        return None;
    }
    let mut info = String::new();
    std::fs::File::open(format!("/proc/self/fdinfo/{fd}"))
        .ok()?
        .take(4097)
        .read_to_string(&mut info)
        .ok()?;
    let mut ids = info.lines().filter_map(|line| line.strip_prefix("mnt_id:"));
    let mount = ids.next()?.trim().parse::<u64>().ok()?;
    if info.len() > 4096 || !info.ends_with('\n') || mount == 0 || ids.next().is_some() {
        return None;
    }
    Some((
        format!("ext4:{mount}"),
        stats.blocks.checked_mul(stats.fragment)?,
    ))
}

#[cfg(all(windows, target_pointer_width = "64"))]
fn volume(file: &std::fs::File) -> Option<(String, u64)> {
    use std::{ffi::c_void, os::windows::io::AsRawHandle};
    #[repr(C)]
    #[derive(Default)]
    struct Space {
        actual: u64,
        other: [u64; 10],
        sectors: u32,
        sector_bytes: u32,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn GetFinalPathNameByHandleW(
            file: *mut c_void,
            buf: *mut u16,
            size: u32,
            flags: u32,
        ) -> u32;
        fn GetDiskSpaceInformationW(path: *const u16, space: *mut Space) -> i32;
    }
    let mut path = [0u16; 1024];
    // SAFETY: identificador emprestado e comprimento em unidades UTF-16.
    let len = unsafe {
        GetFinalPathNameByHandleW(
            file.as_raw_handle(),
            path.as_mut_ptr(),
            path.len() as u32,
            1,
        )
    } as usize;
    if len <= 49 || len >= path.len() {
        return None;
    }
    let guid = String::from_utf16(&path[..49]).ok()?;
    if !guid.starts_with(r"\\?\Volume{") || !guid.ends_with(r"}\") {
        return None;
    }
    path[49] = 0;
    let mut space = Space::default();
    // SAFETY: raiz terminada em NUL e DISK_SPACE_INFORMATION válido durante a chamada.
    if unsafe { GetDiskSpaceInformationW(path.as_ptr(), &mut space) } != 0
        || !matches!(space.sector_bytes, 512 | 1024 | 2048 | 4096)
    {
        return None;
    }
    let unit = u64::from(space.sectors) * u64::from(space.sector_bytes);
    if !unit.is_power_of_two() || unit > 65536 {
        return None;
    }
    Some((guid, space.actual.checked_mul(unit)?))
}

#[cfg(not(all(
    target_pointer_width = "64",
    any(windows, all(target_os = "linux", target_arch = "x86_64"))
)))]
fn volume(_: &std::fs::File) -> Option<(String, u64)> {
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{env, process::Command};

    #[test]
    fn exact_volume_capacity() {
        let pin = "ext4:1|41943040";
        assert!(matches_capacity(pin, "ext4:1", 41943040));
        assert!(!matches_capacity(pin, "ext4:2", 41943040));
        assert!(!matches_capacity(pin, "ext4:1", 41943039));
        assert!(!matches_capacity("id|41943041", "id", 41943041));
        assert!(!matches_capacity("id|0", "id", 0));
        let exe = std::fs::File::open(env::current_exe().unwrap()).unwrap();
        assert!(!matches_volume(&exe, "invalid"));
        #[cfg(all(windows, target_pointer_width = "64"))]
        assert!(volume(&exe).is_some());
    }

    #[test]
    fn concurrent_owners() {
        let pools = [(Pool::Scratch, 32), (Pool::Publication, 640)];
        if env::var_os("BIOLAB_NATIVE_QUOTA_TEST_CHILD").is_some() {
            let mut last = Vec::new();
            for (pool, _) in pools {
                assert!(reserve(pool, 2).is_err());
                last.push(reserve(pool, 1).unwrap());
                assert!(reserve(pool, 1).is_err());
            }
            // Sem Drop: o SO deve libertar as duas posições.
            std::process::exit(73);
        }
        let mut leases = Vec::new();
        for (pool, limit) in pools {
            assert!(reserve(pool, 0).is_err());
            assert!(reserve(pool, limit + 1).is_err());
            leases.push(reserve(pool, limit - 1).unwrap());
        }
        let child = Command::new(env::current_exe().unwrap())
            .args(["--exact", "tests::concurrent_owners"])
            .env("BIOLAB_NATIVE_QUOTA_TEST_CHILD", "1")
            .status()
            .unwrap();
        assert_eq!(child.code(), Some(73));
        for (pool, _) in pools {
            let _one = reserve(pool, 1).unwrap();
            assert!(reserve(pool, 1).is_err());
        }
        drop(leases);
        for (pool, count) in pools {
            assert!(reserve(pool, count).is_ok());
        }
    }
}
