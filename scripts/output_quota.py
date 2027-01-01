"""Parcelas de publicação compatíveis com src/native-quota, sem serviço externo."""
from contextlib import ExitStack, contextmanager
import ctypes as c
import errno
import os
import stat
from pathlib import Path
import sys

UNIT = 64 * 1024
MAX_BYTES = 32 * 1024 * 1024
_CAPACITY = 640
_MAX_ENTRIES = 10_000
_PREFIX = "biolab.quota.v1.publication."


def _linux_claim(stack, name):
    import socket
    handle = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        handle.bind(b"\0" + name.encode("ascii"))
    except OSError as exc:
        handle.close()
        if exc.errno == errno.EADDRINUSE:
            return False
        raise
    stack.callback(handle.close)
    return True


def _linux_prepare(fd, charge):
    try:
        allocate = c.CDLL(None, use_errno=True).fallocate
    except AttributeError as exc:
        raise OSError("Pré-alocação indisponível.") from exc
    allocate.argtypes = [c.c_int, c.c_int, c.c_int64, c.c_int64]
    allocate.restype = c.c_int
    if allocate(fd, 1, 0, charge):  # FALLOC_FL_KEEP_SIZE
        raise OSError(c.get_errno(), "Pré-alocação recusada.")


class _Standard(c.Structure):
    _fields_ = [("allocated", c.c_int64), ("eof", c.c_int64), ("links", c.c_uint32),
                ("pending", c.c_ubyte), ("directory", c.c_ubyte)]


class _Windows:
    def __init__(self):
        kernel = c.WinDLL("kernel32", use_last_error=True)
        self.create = kernel.CreateEventW
        self.create.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_wchar_p]
        self.create.restype = c.c_void_p
        self.close = kernel.CloseHandle
        self.close.argtypes = [c.c_void_p]
        self.close.restype = c.c_int
        self.set = kernel.SetFileInformationByHandle
        self.get = kernel.GetFileInformationByHandleEx
        for function in (self.get, self.set):
            function.argtypes = [c.c_void_p, c.c_int, c.c_void_p, c.c_uint32]
            function.restype = c.c_int

    def release(self, handle):
        if not self.close(handle):
            raise c.WinError(c.get_last_error())

    def claim(self, stack, name):
        c.set_last_error(0)
        handle = self.create(None, 0, 0, "Global\\" + name)
        status = c.get_last_error()
        if not handle:
            raise c.WinError(status)
        if status:
            self.release(handle)
            if status == 183:  # ERROR_ALREADY_EXISTS
                return False
            raise c.WinError(status)
        stack.callback(self.release, handle)
        return True

    def prepare(self, fd, charge):
        import msvcrt
        amount = c.c_int64(charge)
        if not self.set(msvcrt.get_osfhandle(fd), 5, c.byref(amount), c.sizeof(amount)):
            raise c.WinError(c.get_last_error())

    def allocated(self, fd, length):
        import msvcrt
        handle = msvcrt.get_osfhandle(fd)
        info = _Standard()
        attributes = (c.c_uint32 * 2)()
        # FileStandardInfo e FileAttributeTagInfo no mesmo identificador.
        for kind, data in ((1, info), (9, attributes)):
            if not self.get(handle, kind, c.byref(data), c.sizeof(data)):
                raise c.WinError(c.get_last_error())
        forbidden = (stat.FILE_ATTRIBUTE_COMPRESSED | stat.FILE_ATTRIBUTE_SPARSE_FILE
                     | stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if (info.directory or info.pending or info.links != 1 or info.eof != length
                or attributes[0] & forbidden):
            raise OSError("Estado do temporário recusado.")
        return info.allocated


def _temporary(name):
    if name.startswith((".biolab-output-", ".biolab-history-")) and name.endswith(".tmp"):
        return True
    _, separator, suffix = name.rpartition(".tmp-")
    parts = suffix.split("-")
    return bool(separator) and len(parts) <= 2 and all(
        part.isascii() and part.isdecimal() for part in parts)


def _units(size):
    return max(1, (size + UNIT - 1) // UNIT)


class Reservation:
    def __init__(self, length):
        if type(length) is not int or not 0 <= length <= MAX_BYTES:
            raise ValueError("Tamanho de publicação inválido.")
        self.length = length
        self.charge = _units(length) * UNIT
        self.previous = 0
        self.windows = None
        if sys.platform == "win32":
            self.windows = _Windows()
        elif sys.platform != "linux" or os.uname().machine != "x86_64":
            raise OSError("Perfil de publicação indisponível.")

    def _occupied(self, path, info):
        if not self.windows:
            return info.st_blocks * 512
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("Resíduo não confirmado.")
        fd = os.open(path, os.O_RDONLY | os.O_BINARY)
        try:
            if not os.path.samestat(info, os.fstat(fd)):
                raise OSError("Resíduo substituído.")
            return self.windows.allocated(fd, info.st_size)
        finally:
            os.close(fd)

    def measure(self, directory, own=None):
        total = 0
        with os.scandir(directory) as entries:
            for index, entry in enumerate(entries):
                if index >= _MAX_ENTRIES:
                    raise OSError("Inventário de publicações excedido.")
                if own == entry.name or not _temporary(entry.name):
                    continue
                path = Path(entry.path)
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode):
                    continue
                size = self._occupied(path, info)
                if size < 0:
                    raise OSError("Ocupação inválida.")
                total += _units(max(info.st_size, size))
                if total + self.charge // UNIT > _CAPACITY:
                    raise OSError("Quota de publicação excedida.")
        return total

    def claim(self, stack, directory):
        if directory is not None:
            self.previous = self.measure(directory)
        remaining = self.charge // UNIT + self.previous
        claim = self.windows.claim if self.windows else _linux_claim
        for index in range(_CAPACITY):
            if claim(stack, _PREFIX + str(index)):
                remaining -= 1
                if remaining == 0:
                    return
        raise OSError("Quota de publicação indisponível.")

    def _physical_size(self, fd, info):
        if self.windows:
            return self.windows.allocated(fd, info.st_size)
        return info.st_blocks * 512

    def _allocation(self, fd, length):
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != length
                or os.get_inheritable(fd) or os.lseek(fd, 0, os.SEEK_CUR) != length):
            raise OSError("Temporário incompatível com a reserva.")
        size = self._physical_size(fd, info)
        if not 0 <= size <= self.charge:
            raise OSError("Ocupação superior à reserva.")
        return size

    def prepare(self, fd):
        if self._allocation(fd, 0):
            raise OSError("Temporário já ocupado.")
        prepare = self.windows.prepare if self.windows else _linux_prepare
        prepare(fd, self.charge)
        if self._allocation(fd, 0) != self.charge:
            raise OSError("Pré-alocação não confirmada.")

    def verify(self, fd):
        self._allocation(fd, self.length)


@contextmanager
def reserve(length, directory=None):
    reservation = Reservation(length)
    with ExitStack() as stack:
        reservation.claim(stack, directory)
        yield reservation
