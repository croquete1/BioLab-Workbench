"""Extensão Windows da sonda. O único identificador de ficheiro restante só consulta atributos."""
from contextlib import contextmanager, ExitStack
import ctypes
import mmap
from ctypes import wintypes as w
import os
from pathlib import Path
import time

from tests.fixtures.echo_storage import INITIAL, SIZE, Extent, deliveries, extent_size
from tests.fixtures.echo_limits import ObservationError, require

GENERIC_READ_WRITE = 0xC0000000
FILE_READ_ATTRIBUTES = 0x0080
CREATE_NEW = 1
DELETE_ON_CLOSE = 0x04000000
OPEN_REPARSE_POINT = 0x00200000
FILE_ATTRIBUTE_NORMAL = 0x80
SPARSE_REPARSE_COMPRESSED = 0x200 | 0x400 | 0x800
FILE_STANDARD_INFO = 1
FILE_ALLOCATION_INFO = 5
FILE_ATTRIBUTE_TAG_INFO = 9
PAGE_READWRITE = 4
FILE_MAP_WRITE = 2
ERROR_ACCESS_DENIED = 5
P = ctypes.POINTER


class _Standard(ctypes.Structure):
    _fields_ = [
        ("allocation", ctypes.c_longlong), ("length", ctypes.c_longlong), ("links", w.DWORD),
        ("pending", ctypes.c_ubyte), ("directory", ctypes.c_ubyte),
    ]


def _api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer, size = w.LPVOID, ctypes.c_size_t
    handle, word = w.HANDLE, w.DWORD
    kernel.CreateFileW.argtypes = [w.LPCWSTR, word, word, pointer, word, word, handle]
    kernel.CreateFileW.restype = handle
    kernel.WriteFile.argtypes = [handle, pointer, word, P(word), pointer]
    kernel.FlushFileBuffers.argtypes = [handle]
    kernel.SetFileInformationByHandle.argtypes = [handle, w.INT, pointer, word]
    kernel.GetFileInformationByHandleEx.argtypes = [handle, w.INT, pointer, word]
    kernel.CreateFileMappingW.argtypes = [handle, pointer, word, word, word, w.LPCWSTR]
    kernel.CreateFileMappingW.restype = handle
    kernel.MapViewOfFile.argtypes = [handle, word, word, word, size]
    kernel.MapViewOfFile.restype = pointer
    kernel.UnmapViewOfFile.argtypes = [pointer]
    kernel.FlushViewOfFile.argtypes = [pointer, size]
    kernel.GetCurrentProcess.restype = handle
    kernel.DuplicateHandle.argtypes = [handle, handle, handle, P(handle), word, w.BOOL, word]
    kernel.CloseHandle.argtypes = [handle]
    return kernel


def _check(value) -> None:
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())


def _standard(kernel, handle: int, *, retained: bool = False) -> _Standard:
    info = _Standard()
    tag = (w.DWORD * 2)()
    _check(kernel.GetFileInformationByHandleEx(
        handle, FILE_STANDARD_INFO, ctypes.byref(info), ctypes.sizeof(info),
    ))
    _check(kernel.GetFileInformationByHandleEx(
        handle, FILE_ATTRIBUTE_TAG_INFO, tag, ctypes.sizeof(tag),
    ))
    require(not info.directory and not tag[0] & SPARSE_REPARSE_COMPRESSED)
    require(info.links == 1 or (retained and info.links == 0))
    return info


def publication_size(kernel, handle: int) -> tuple[int, int]:
    info = _standard(kernel, handle)
    # Um documento residente no registo NTFS pode ocupar zero clusters.
    require(not info.pending)
    return info.length, info.allocation


def _verify(kernel, handle: int, total: int, *, reserved: bool = False) -> int:
    info = _standard(kernel, handle)
    require(info.allocation == total and info.length == (0 if reserved else total))
    return info.allocation


def _preallocate(kernel, handle: int, total: int) -> None:
    # Reservar a capacidade exata no objeto exclusivo, sem adiantar o EOF.
    size = ctypes.c_longlong(total)
    _check(kernel.SetFileInformationByHandle(
        handle, FILE_ALLOCATION_INFO, ctypes.byref(size), ctypes.sizeof(size),
    ))
    _verify(kernel, handle, total, reserved=True)


def _initialize(kernel, handle: int, slots: int) -> None:
    total = extent_size(slots)
    written = w.DWORD()
    _check(kernel.WriteFile(handle, INITIAL * slots, total, ctypes.byref(written), None))
    require(written.value == total)
    _check(kernel.FlushFileBuffers(handle))
    _verify(kernel, handle, total)


def _closed(path: Path) -> None:
    # Observar apenas. Uma entrada alheia nunca é eliminada por nome.
    for _ in range(20):
        try:
            path.lstat()
        except FileNotFoundError:
            return
        time.sleep(0.01)
    raise ObservationError("storage release unconfirmed")


def _deny_growth(kernel, mapping: int, readonly: int, total: int) -> None:
    # Exigir a recusa de mais um byte tanto na vista inteira como no único
    # byte de uma nova vista que começaria logo após a última.
    for offset, length in ((0, total + 1), (total, 1)):
        larger = kernel.MapViewOfFile(mapping, FILE_MAP_WRITE, 0, offset, length)
        if larger:
            _check(kernel.UnmapViewOfFile(larger))
            raise ObservationError("kernel allowed a larger view")
        require(ctypes.get_last_error() == ERROR_ACCESS_DENIED)
    written = w.DWORD()
    require(not kernel.WriteFile(readonly, b"*", 1, ctypes.byref(written), None))
    require(ctypes.get_last_error() == ERROR_ACCESS_DENIED and written.value == 0)


@contextmanager
def exclusive_delivery():
    kernel = _api()
    path = Path.cwd() / "scratch.active"
    flags = DELETE_ON_CLOSE | OPEN_REPARSE_POINT | FILE_ATTRIBUTE_NORMAL
    handle = kernel.CreateFileW(str(path), GENERIC_READ_WRITE, 0, None, CREATE_NEW, flags, None)
    if not handle or handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(not os.get_handle_inheritable(handle) and os.listdir(".") == [path.name])
        yield
    finally:
        _check(kernel.CloseHandle(handle))
        _closed(path)


@contextmanager
def mapped(slots: int):
    total = extent_size(slots)
    require(SIZE % mmap.ALLOCATIONGRANULARITY == 0)
    require(ctypes.sizeof(w.HANDLE) == 8 and ctypes.sizeof(_Standard) == 24)
    kernel = _api()
    path = Path.cwd() / ("extent-" + os.urandom(16).hex())
    flags = DELETE_ON_CLOSE | OPEN_REPARSE_POINT | FILE_ATTRIBUTE_NORMAL
    with ExitStack() as cleanup:
        raw = kernel.CreateFileW(str(path), GENERIC_READ_WRITE, 0, None, CREATE_NEW, flags, None)
        if not raw or raw == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        cleanup.callback(_closed, path)
        try:
            require(not os.get_handle_inheritable(raw))
            _preallocate(kernel, raw, total)
            _initialize(kernel, raw, slots)
            process = kernel.GetCurrentProcess()
            observer = w.HANDLE()
            _check(kernel.DuplicateHandle(
                process, raw, process, ctypes.byref(observer), FILE_READ_ATTRIBUTES, False, 0,
            ))
            cleanup.callback(lambda: _check(kernel.CloseHandle(observer)))
            require(not os.get_handle_inheritable(observer.value))
            mapping = kernel.CreateFileMappingW(raw, None, PAGE_READWRITE, 0, total, None)
            _check(mapping)
            addresses: list[int] = []
            try:
                require(not os.get_handle_inheritable(mapping))
                for index in range(slots):
                    address = kernel.MapViewOfFile(mapping, FILE_MAP_WRITE, 0, index * SIZE, SIZE)
                    _check(address)
                    cleanup.callback(lambda ptr=address: _check(kernel.UnmapViewOfFile(ptr)))
                    addresses.append(address)
                _deny_growth(kernel, mapping, observer.value, total)
            finally:
                _check(kernel.CloseHandle(mapping))
        finally:
            _check(kernel.CloseHandle(raw))
        _verify(kernel, observer.value, total)

        def write(index: int, data: bytes) -> None:
            address = addresses[index]
            if data:
                ctypes.memmove(address, data, len(data))
            _check(kernel.FlushViewOfFile(address, SIZE))
            _verify(kernel, observer.value, total)

        def read(index: int) -> bytes:
            return ctypes.string_at(addresses[index], SIZE)

        def allocated() -> Extent:
            from tests.fixtures.observe_slots import _identity

            origin = _identity(kernel, observer.value, directory=False)
            return Extent(*origin, _verify(kernel, observer.value, total))

        with deliveries(slots, read, write) as group:
            yield group, allocated
            require(allocated().size == total)
