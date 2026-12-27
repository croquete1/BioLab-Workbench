"""Extensão Windows da sonda. O único identificador de ficheiro restante só consulta atributos."""
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import time

from tests.fixtures.echo_storage import SIZE, single_delivery
from tests.fixtures.echo_limits import ObservationError, require

GENERIC_READ_WRITE = 0xC0000000
FILE_READ_ATTRIBUTES = 0x0080
CREATE_NEW = 1
DELETE_ON_CLOSE = 0x04000000
OPEN_REPARSE_POINT = 0x00200000
FILE_ATTRIBUTE_NORMAL = 0x80
SPARSE_REPARSE_COMPRESSED = 0x200 | 0x400 | 0x800
FILE_STANDARD_INFO = 1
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


def _verify(kernel, handle: int) -> None:
    info = _Standard()
    tag = (w.DWORD * 2)()
    _check(kernel.GetFileInformationByHandleEx(
        handle, FILE_STANDARD_INFO, ctypes.byref(info), ctypes.sizeof(info),
    ))
    _check(kernel.GetFileInformationByHandleEx(
        handle, FILE_ATTRIBUTE_TAG_INFO, tag, ctypes.sizeof(tag),
    ))
    require(not info.directory and info.links == 1 and not tag[0] & SPARSE_REPARSE_COMPRESSED)
    require(info.length == info.allocation == SIZE)


def _closed(path: Path) -> None:
    # Observar apenas. Uma entrada alheia nunca é eliminada por nome.
    for _ in range(20):
        try:
            path.lstat()
        except FileNotFoundError:
            return
        time.sleep(0.01)
    raise ObservationError("storage release unconfirmed")


def _deny_growth(kernel, mapping: int, readonly: int) -> None:
    # Uma vista válida está aberta enquanto se pede um byte em excesso.
    larger = kernel.MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0, SIZE + 1)
    if larger:
        _check(kernel.UnmapViewOfFile(larger))
        raise ObservationError("kernel allowed a larger view")
    require(ctypes.get_last_error() == ERROR_ACCESS_DENIED)
    written = w.DWORD()
    require(not kernel.WriteFile(readonly, b"*", 1, ctypes.byref(written), None))
    require(ctypes.get_last_error() == ERROR_ACCESS_DENIED and written.value == 0)


@contextmanager
def mapped():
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
            initial = b"\xA5" * SIZE
            written = w.DWORD()
            _check(kernel.WriteFile(raw, initial, SIZE, ctypes.byref(written), None))
            require(written.value == SIZE)
            _check(kernel.FlushFileBuffers(raw))
            _verify(kernel, raw)
            process = kernel.GetCurrentProcess()
            observer = w.HANDLE()
            _check(kernel.DuplicateHandle(
                process, raw, process, ctypes.byref(observer), FILE_READ_ATTRIBUTES, False, 0,
            ))
            cleanup.callback(lambda: _check(kernel.CloseHandle(observer)))
            mapping = kernel.CreateFileMappingW(raw, None, PAGE_READWRITE, 0, SIZE, None)
            _check(mapping)
            cleanup.callback(lambda: _check(kernel.CloseHandle(mapping)))
            require(not os.get_handle_inheritable(mapping))
            require(not os.get_handle_inheritable(observer.value))
            address = kernel.MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0, SIZE)
            _check(address)
            cleanup.callback(lambda: _check(kernel.UnmapViewOfFile(address)))
        finally:
            _check(kernel.CloseHandle(raw))
        require(ctypes.string_at(address, SIZE) == initial)
        _deny_growth(kernel, mapping, observer.value)
        _verify(kernel, observer.value)

        def transfer(data: bytes) -> bytes:
            if data:
                ctypes.memmove(address, data, len(data))
            _check(kernel.FlushViewOfFile(address, SIZE))
            _verify(kernel, observer.value)
            return ctypes.string_at(address, len(data))

        with single_delivery(transfer) as send:
            yield send
            _verify(kernel, observer.value)
