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
from tests.fixtures.echo_storage import MAX_SLOTS, SIZE

FILE_ID_INFO = 18
OPEN_EXISTING = 3
SHARE_READ_WRITE_DELETE = 7
SLOT = re.compile(r"scratch-[0-9a-f]{1,8}-[0-9a-f]{1,32}-[0-9a-f]{1,16}")


def measure() -> bytes:
    from tests.fixtures import extent_windows as api

    require(sys.platform == "win32" and ctypes.sizeof(w.HANDLE) == 8)
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(Path.cwd().name == "slots")
    kernel = api._api()
    kernel.GetFileInformationByHandle.argtypes = [w.HANDLE, w.LPVOID]
    rows: list[bytes] = []
    active = False
    identities: set[bytes] = set()
    with os.scandir(".") as entries:
        for entry in entries:
            if entry.name == "scratch.active":
                require(not active)
                active = True
                continue
            require(SLOT.fullmatch(entry.name) and len(identities) < MAX_SLOTS)
            handle = kernel.CreateFileW(
                entry.name, api.FILE_READ_ATTRIBUTES, SHARE_READ_WRITE_DELETE,
                None, OPEN_EXISTING, api.OPEN_REPARSE_POINT, None,
            )
            if not handle or handle == w.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                require(not os.get_handle_inheritable(handle))
                allocated = api._verify(kernel, handle, SIZE)
                # FILE_ID_INFO inclui o volume e os 128 bits da identidade.
                identity = (ctypes.c_ubyte * 24)()
                api._check(kernel.GetFileInformationByHandleEx(
                    handle, FILE_ID_INFO, identity, ctypes.sizeof(identity),
                ))
                key = bytes(identity)
                require(any(key[8:]) and key not in identities)
                identities.add(key)
                # BY_HANDLE_FILE_INFORMATION. Os mesmos campos que o
                # winapi-util lê no handle original do dono da reserva.
                info = (w.DWORD * 13)()
                api._check(kernel.GetFileInformationByHandle(handle, info))
                index = (info[11] << 32) | info[12]
                require(info[10] == 1 and index and int.from_bytes(key[8:], "little") == index)
                rows.append(struct.pack(">IQQ", info[7], index, allocated))
            finally:
                api._check(kernel.CloseHandle(handle))
    require(active and len(rows) == len(identities) and 1 <= len(rows) <= MAX_SLOTS)
    return b"BLQ1" + bytes([len(rows)]) + b"".join(rows)


if __name__ == "__main__":
    if sys.argv[1:] != ["measure"] or sys.platform != "win32":
        raise SystemExit(64)
    try:
        # Canal privado com o supervisor local. Não expor nomes ou conteúdo.
        report = measure()
        require(sys.stdout.buffer.write(report) == len(report))
        sys.stdout.buffer.flush()
    except (OSError, ObservationError, ValueError):
        raise SystemExit(24) from None
