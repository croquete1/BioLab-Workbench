"""Orçamento único para o eco integrado. A identidade do volume vem do kernel."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_job, extent_windows as files
from tests.fixtures.echo_limits import ObservationError, require
from tests.fixtures.observe_slots import _identity

VOLUME_NAME_GUID = 1
BACKUP_SEMANTICS = 0x02000000
SHARE_READ_WRITE = 3
OPEN_EXISTING = 3
JOB_OBJECT_QUERY = 4
ALREADY_EXISTS = 183
GUID = re.compile(r"\\\\\?\\Volume\{([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\}\\", re.ASCII | re.I)


class Occupied(ObservationError):
    """Outra abertura já detém as 32 reservas neste volume."""


class OutsideJob(ObservationError):
    """O processo não pertence ao Job deste volume."""


class Directory(NamedTuple):
    guid: str
    serial: int
    index: int

    @property
    def name(self) -> str:
        # Não variar por utilizador, sessão, caminho, unidade ou versão da sonda.
        return "Global\\BioLab.F02.Scratch." + self.guid


def _api():
    require(sys.platform == "win32" and ctypes.sizeof(w.HANDLE) == 8)
    kernel = files._api()
    kernel.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD]
    kernel.GetFinalPathNameByHandleW.restype = w.DWORD
    kernel.GetVolumeInformationByHandleW.argtypes = [
        w.HANDLE, w.LPWSTR, w.DWORD, w.LPVOID, w.LPVOID, w.LPVOID, w.LPWSTR, w.DWORD,
    ]
    return kernel


@contextmanager
def directory(root: Path, *, check_creation: bool = False) -> Iterator[Directory]:
    require(root.is_absolute() and not root.drive.startswith(("\\", "/")))
    kernel = _api()
    access = files.FILE_READ_ATTRIBUTES
    if check_creation:
        # FILE_ADD_FILE e FILE_ADD_SUBDIRECTORY no diretório já existente.
        # OPEN_EXISTING não cria objetos nem altera as permissões.
        access |= 0x0002 | 0x0004
    handle = kernel.CreateFileW(
        str(root), access, SHARE_READ_WRITE, None, OPEN_EXISTING,
        files.OPEN_REPARSE_POINT | BACKUP_SEMANTICS, None,
    )
    if not handle or handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(not os.get_handle_inheritable(handle))
        serial, index = _identity(kernel, handle, directory=True)
        volume = ctypes.create_unicode_buffer(32768)
        size = kernel.GetFinalPathNameByHandleW(handle, volume, len(volume), VOLUME_NAME_GUID)
        require(0 < size < len(volume))
        prefix = GUID.match(volume.value)
        require(prefix is not None)
        filesystem = ctypes.create_unicode_buffer(32)
        files._check(kernel.GetVolumeInformationByHandleW(
            handle, None, 0, None, None, None, filesystem, len(filesystem),
        ))
        require(filesystem.value == "NTFS")
        yield Directory(prefix[1].lower(), serial, index)
    finally:
        files._check(kernel.CloseHandle(handle))


@contextmanager
def layout(root: Path) -> Iterator[Directory]:
    with ExitStack() as stack:
        paths = (root, root / "slots", root / "delivery")
        initial = [stack.enter_context(directory(path)) for path in paths]
        require(len({(item.guid, item.serial) for item in initial}) == 1)
        require(len({item.index for item in initial}) == len(initial))
        yield initial[0]
        for path, expected in zip(paths, initial, strict=True):
            with directory(path) as current:
                require(current == expected)


@contextmanager
def _claim(root: Path) -> Iterator[echo_job.JobView]:
    """Reservar o lote inteiro antes de abrir a fila. Nunca aderir a um Job alheio."""
    with layout(root) as site:
        kernel = echo_job._api()
        ctypes.set_last_error(0)
        handle = kernel.CreateJobObjectW(None, site.name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        try:
            if error == ALREADY_EXISTS:
                raise Occupied("volume occupied")
            require(not error and not os.get_handle_inheritable(handle))
            view = echo_job.JobView(kernel, handle)
            require(view.usage() == (0, 0, 0))
            yield view
        finally:
            files._check(kernel.CloseHandle(handle))


def _attach_owner(view: echo_job.JobView, owner: subprocess.Popen) -> None:
    from tests.fixtures.echo_suite_guard import _attach

    _attach(view, owner)
    # O dono ainda aguarda o primeiro byte. Mesmo na perda do controlador,
    # o processo retém uma referência só de consulta, não herdável. O SO
    # fecha-a no fim do processo. Nunca aceitar um PID vindo do exterior.
    kernel = files._api()
    local = kernel.GetCurrentProcess()
    reference = w.HANDLE()
    files._check(kernel.DuplicateHandle(
        local, view.job, int(owner._handle), ctypes.byref(reference), JOB_OBJECT_QUERY, False, 0,
    ))
    require(reference.value and owner.poll() is None)


def admit(root: Path, owner: subprocess.Popen) -> None:
    with _claim(root) as view:
        _attach_owner(view, owner)
        require(view.passive_counts() == (1, 1) and view.active_ids(1) == {owner.pid})
    # Fechar de propósito o último handle do controlador antes de permitir
    # a primeira reserva. Só os escritores conservam o Job nomeado.


@contextmanager
def member(root: Path) -> Iterator[None]:
    """Cada escritor confirma o volume do seu diretório e a pertença ao Job original."""
    kernel = echo_job._api()
    kernel.OpenJobObjectW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
    kernel.OpenJobObjectW.restype = w.HANDLE
    kernel.GetCurrentProcess.restype = w.HANDLE
    with directory(root) as site:
        handle = kernel.OpenJobObjectW(JOB_OBJECT_QUERY, False, site.name)
        files._check(handle)
        try:
            require(not os.get_handle_inheritable(handle))
            view = echo_job.JobView(kernel, handle)

            def verify() -> None:
                attached = w.BOOL()
                files._check(kernel.IsProcessInJob(kernel.GetCurrentProcess(), handle, ctypes.byref(attached)))
                if not attached.value:
                    raise OutsideJob("volume not assigned")
                require(view.passive_counts()[1] > 0)

            verify()
            yield
            verify()
        finally:
            files._check(kernel.CloseHandle(handle))


def _compete() -> int:
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(sys.argv[1:] == ["compete"])
    root = Path.cwd()
    require(root.name == "shared" and root.parent.name == "contender")
    try:
        with _claim(root) as job:
            require(job.passive_counts() == (0, 0))
    except Occupied:
        # Nem a identificação correta do volume concede pertença ao Job.
        try:
            with member(root):
                return 1
        except OutsideJob:
            return 32
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(_compete())
    except (OSError, ValueError, RuntimeError):
        raise SystemExit(24) from None
