"""Perfil físico Win64. A consulta não altera o volume nem o Job externo."""
import ctypes as c
from pathlib import Path
import re
import sys

if __package__:
    from . import process_limits as limits
    from .output_quota import UNIT, _CAPACITY
else:
    import process_limits as limits
    from output_quota import UNIT, _CAPACITY


def _require(valid: bool) -> None:
    if not valid:
        raise OSError("Volume ou processo sem limite confirmado.")


class _Space(c.Structure):
    # DISK_SPACE_INFORMATION. Nunca usar CallerTotalAllocationUnits como teto físico.
    _fields_ = [("actual", c.c_uint64), ("remaining", c.c_uint64 * 10),
                ("sectors", c.c_uint32), ("sector_bytes", c.c_uint32)]


def capacity(space: _Space) -> int:
    unit = space.sectors * space.sector_bytes
    total = space.actual * unit
    _require(space.sector_bytes in (512, 1024, 2048, 4096)
             and 0 < unit <= UNIT and UNIT % unit == 0 and 0 < total <= UNIT * _CAPACITY)
    return total


def native_volume(installation) -> tuple[str, int, int]:
    _require(sys.platform == "win32" and c.sizeof(c.c_void_p) == 8)
    mount = installation.ledger.parent
    root = Path(mount.anchor)
    _require(mount.parent == root and installation.root.parent == mount
             and re.fullmatch(r"[A-Za-z]:\\", str(root)) is not None)
    lib = c.WinDLL("kernel32", use_last_error=True)
    try:
        space = lib.GetDiskSpaceInformationW
    except AttributeError as exc:
        raise OSError("Capacidade real indisponível.") from exc
    space.argtypes, space.restype = [c.c_wchar_p, c.POINTER(_Space)], c.c_long
    drive = lib.GetDriveTypeW
    drive.argtypes, drive.restype = [c.c_wchar_p], c.c_uint32
    name = lib.GetVolumeNameForVolumeMountPointW
    name.argtypes, name.restype = [c.c_wchar_p, c.c_wchar_p, c.c_uint32], c.c_int
    info = lib.GetVolumeInformationW
    info.argtypes = [c.c_wchar_p, c.c_wchar_p, c.c_uint32, c.POINTER(c.c_uint32),
                     c.POINTER(c.c_uint32), c.POINTER(c.c_uint32), c.c_wchar_p, c.c_uint32]
    info.restype = c.c_int
    path = str(root)
    guid, fs = c.create_unicode_buffer(64), c.create_unicode_buffer(32)
    serial = c.c_uint32()
    result = _Space()
    _require(drive(path) == 3 and name(path, guid, len(guid)) and guid.value
             and info(path, None, 0, c.byref(serial), None, None, fs, len(fs))
             and fs.value == "NTFS" and serial.value == (mount.stat().st_dev & 0xffffffff)
             and space(path, c.byref(result)) == 0)
    return guid.value, serial.value, capacity(result)


def writer_limits() -> None:
    _require(_job_limits() == _job_limits())


def _job_limits() -> tuple[bytes, bytes, bytes]:
    observed = limits._windows_job()
    _require(isinstance(observed, tuple))
    extended, rate = observed
    values = limits._windows_values(extended, rate)
    basic = limits.BASIC.unpack_from(extended)
    # PROCESS_TIME, ACTIVE_PROCESS, JOB_MEMORY e KILL_ON_JOB_CLOSE. Sem breakaway.
    required = 0x2 | limits.ACTIVE_PROCESS | limits.JOB_MEMORY | 0x2000
    _require(basic[2] & required == required and not basic[2] & (0x800 | 0x1000)
             and 0 < basic[0] <= 90 * 10_000_000 and values["active_process_limit"] == 1
             and 0 < values["job_memory_bytes"] <= 512 << 20
             and values["cpu_mode"] == "hard_cap" and values["cpu_rate_per_10000"] <= 2500)
    # Os contadores de I/O e os picos podem variar entre as leituras.
    offset = limits.BASIC.size + limits.IO_COUNTERS.size
    return extended[:limits.BASIC.size], extended[offset:offset + 16], rate
