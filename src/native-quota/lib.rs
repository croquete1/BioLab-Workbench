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

#[cfg(test)]
mod tests {
    use super::*;
    use std::{env, process::Command};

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
