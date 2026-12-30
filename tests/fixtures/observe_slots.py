"""Medição exterior das reservas da fila Rust. Só lê atributos na pasta do ensaio."""
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import re
import struct
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures.echo_limits import ObservationError, require
from tests.fixtures.echo_storage import MAX_SLOTS, SIZE, Extent

FILE_ID_INFO = 18
OPEN_EXISTING = 3
SHARE_READ_WRITE_DELETE = 7
SLOT = re.compile(r"scratch-[0-9a-f]{1,8}-[0-9a-f]{1,32}-[0-9a-f]{1,16}")


EXTENT = re.compile(r"extent-[0-9a-f]{32}")


def _identity(kernel, handle: int, *, directory: bool, full_serial: bool = False) -> tuple[int, int]:
    from tests.fixtures import extent_windows as api

    # FILE_ID_INFO e BY_HANDLE_FILE_INFORMATION. O núcleo usa o número
    # de volume da segunda API e compara o índice com os 128 bits da primeira.
    kernel.GetFileInformationByHandle.argtypes = [w.HANDLE, w.LPVOID]
    key = (ctypes.c_ubyte * 24)()
    info = (w.DWORD * 13)()
    api._check(kernel.GetFileInformationByHandleEx(handle, FILE_ID_INFO, key, ctypes.sizeof(key)))
    api._check(kernel.GetFileInformationByHandle(handle, info))
    index = (info[11] << 32) | info[12]
    require(index and int.from_bytes(bytes(key)[8:], "little") == index)
    require(bool(info[0] & 0x10) == directory and not info[0] & 0x400)
    require(directory or info[10] == 1)
    if full_serial:
        # st_dev do CPython Windows usa FILE_ID_INFO. A confirmação
        # das extensões acompanha o campo de 32 bits da fila Rust.
        serial = int.from_bytes(bytes(key)[:8], "little")
        require(serial & 0xFFFFFFFF == info[7])
        return serial, index
    return info[7], index


def _windows_delivery(origin: Extent | None) -> tuple[int, int]:
    from tests.fixtures import extent_windows as api

    report = measure()
    require(report[:5] == b"BLQ1\x01")
    if origin is not None:
        require(struct.unpack(">IQQ", report[5:]) == origin)
    kernel = api._api()
    handle = kernel.CreateFileW(
        ".", api.FILE_READ_ATTRIBUTES, SHARE_READ_WRITE_DELETE, None, OPEN_EXISTING,
        api.OPEN_REPARSE_POINT | 0x02000000, None,  # FILE_FLAG_BACKUP_SEMANTICS
    )
    if not handle or handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        identity = _identity(kernel, handle, directory=True)
    finally:
        api._check(kernel.CloseHandle(handle))
    alias = kernel.CreateFileW(
        "scratch.active", 0x80000000, SHARE_READ_WRITE_DELETE,
        None, OPEN_EXISTING, api.OPEN_REPARSE_POINT, None,
    )
    if alias and alias != w.HANDLE(-1).value:
        api._check(kernel.CloseHandle(alias))
        raise ObservationError("delivery lease absent")
    require(ctypes.get_last_error() == 32)  # ERROR_SHARING_VIOLATION
    return identity


def delivery_identity(origin: Extent | None = None) -> bytes:
    """A testemunha volta a observar a pasta enquanto o supervisor está vivo."""
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(Path.cwd().name == "delivery")
    if sys.platform == "win32":
        identity = _windows_delivery(origin)
    else:
        require(sys.platform == "linux")
        import errno
        import fcntl
        handle = os.open(".", os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            info = os.fstat(handle)
            identity = info.st_dev, info.st_ino
            require(not os.listdir(handle))
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                require(error.errno == errno.EWOULDBLOCK)
            else:
                raise ObservationError("delivery lease absent")
        finally:
            os.close(handle)
    if origin is not None:
        require(origin.volume == identity[0] and origin.index not in (0, identity[1]) and origin.size == SIZE)
    return struct.pack(">QQ", *identity)


def measure(folder: Path | None = None) -> bytes:
    from tests.fixtures import extent_windows as api

    require(sys.platform == "win32" and ctypes.sizeof(w.HANDLE) == 8)
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    scope = Path.cwd() if folder is None else folder
    name = scope.name
    require(name in ("slots", "delivery"))
    pattern, maximum = (EXTENT, 1) if name == "delivery" else (SLOT, MAX_SLOTS)
    kernel = api._api()
    rows: list[bytes] = []
    active = False
    identities: set[tuple[int, int]] = set()
    with os.scandir(scope) as entries:
        for entry in entries:
            if entry.name == "scratch.active":
                require(not active)
                active = True
                continue
            require(pattern.fullmatch(entry.name) and len(identities) < maximum)
            handle = kernel.CreateFileW(
                entry.path, api.FILE_READ_ATTRIBUTES, SHARE_READ_WRITE_DELETE,
                None, OPEN_EXISTING, api.OPEN_REPARSE_POINT, None,
            )
            if not handle or handle == w.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                require(not os.get_handle_inheritable(handle))
                allocated = api._verify(kernel, handle, SIZE)
                identity = _identity(kernel, handle, directory=False)
                require(identity not in identities)
                identities.add(identity)
                volume, index = identity
                rows.append(struct.pack(">IQQ", volume, index, allocated))
            finally:
                api._check(kernel.CloseHandle(handle))
    require(active and len(rows) == len(identities) and 1 <= len(rows) <= MAX_SLOTS)
    return b"BLQ1" + bytes([len(rows)]) + b"".join(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["volume"] and sys.platform == "linux":
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        require(Path.cwd() == Path("/scratch/shared") and os.geteuid() != 0)
        require(os.path.ismount("/scratch") and os.stat("/scratch").st_dev == os.stat(".").st_dev)
        info = os.statvfs(".")
        total = info.f_blocks * info.f_frsize
        available = info.f_bavail * info.f_frsize
        require(total == MAX_SLOTS * SIZE and 0 <= available <= total)
        require(sys.stdout.buffer.write(struct.pack(">Q", total - available)) == 8)
        raise SystemExit(0)
    if sys.argv[1:] not in (["measure"], ["volume-measure"], ["volume-member"]) or sys.platform != "win32":
        raise SystemExit(64)
    try:
        # Canal privado com o supervisor local. Não expor nomes ou conteúdo.
        if sys.argv[1] == "measure":
            report = measure()
        else:
            from tests.fixtures.volume_windows import member

            require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
            with member(Path.cwd()):
                report = measure() if sys.argv[1] == "volume-measure" else b"BLV1"
        require(sys.stdout.buffer.write(report) == len(report))
        sys.stdout.buffer.flush()
    except (OSError, ObservationError, ValueError):
        raise SystemExit(24) from None
