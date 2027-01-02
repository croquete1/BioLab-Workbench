"""Prova opcional num volume NTFS de ensaio já preparado. Nunca montar ou preencher."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
import sys
import tempfile

from tests.fixtures.echo_limits import ObservationError, require
from tests.fixtures.echo_storage import CAPACITY, SIZE

MAX_VOLUME = 128 * 1024 * 1024
DRIVE_FIXED = 3
ERROR_DISK_FULL = 112
WRITE_THROUGH = 0x80000000
ROOT = "BioLab-F02"


class SpaceMismatch(ObservationError):
    """Contadores do volume de ensaio, sem caminhos ou dados externos."""

    def __init__(self, expected: int, observed: int):
        super().__init__("unexpected free space")
        self.expected = expected
        self.observed = observed


class Unavailable(ObservationError):
    """O ambiente não fornece o volume pedido."""

    stage = "unidade"


class _Information(ctypes.Structure):
    # DISK_SPACE_INFORMATION, fileapi.h. Os primeiros três contadores
    # referem-se ao volume mesmo que o utilizador tenha uma quota inferior.
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "total", "free", "pool_unavailable", "caller_total", "caller_free",
        "caller_pool_unavailable", "used", "reserved", "storage_reserve",
        "committed", "pool",
    )] + [("sectors", ctypes.c_uint32), ("bytes_per_sector", ctypes.c_uint32)]


def _space(info: _Information) -> tuple[int, int, int]:
    cluster = info.sectors * info.bytes_per_sector
    total, free = info.total * cluster, info.free * cluster
    if not (info.bytes_per_sector >= 512
            and 512 <= cluster <= SIZE and SIZE % cluster == 0
            and CAPACITY < total <= MAX_VOLUME and 0 <= free <= min(total, CAPACITY + SIZE)
            and info.free == info.caller_free and info.total == info.caller_total
            and not (info.pool_unavailable or info.caller_pool_unavailable or info.pool)):
        raise Unavailable("dedicated volume required")
    return total, free, cluster


def _ordinary() -> tuple[Path, ...]:
    return (Path.cwd(), Path.home(), Path(tempfile.gettempdir()),
            Path(sys.executable).parent, Path(os.environ["SystemRoot"]))


def _drive(letter: str) -> Path:
    if sys.platform != "win32" or len(letter) != 1 or not "A" <= letter <= "Z":
        raise Unavailable("dedicated drive required")
    root = Path(letter + ":\\")
    if any(item.drive.upper() == root.drive for item in _ordinary()):
        raise Unavailable("ordinary drive refused")
    return root


def _query(volume: str) -> tuple[int, int, int]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    query = getattr(kernel, "GetDiskSpaceInformationW", None)
    if query is None:
        raise Unavailable("volume counters unavailable")
    query.argtypes = [w.LPCWSTR, ctypes.POINTER(_Information)]
    query.restype = ctypes.c_int32
    info = _Information()
    if ctypes.sizeof(info) != 96 or query(volume, ctypes.byref(info)) != 0:
        raise Unavailable("volume counters unavailable")
    return _space(info)


def _overflow(kernel, handle: int, cluster: int) -> None:
    from tests.fixtures import extent_windows as files

    # Um byte pode caber no próprio registo NTFS. Exigir uma alocação
    # não residente, num objeto distinto já aberto antes de ocupar o volume.
    request = bytes(max(cluster, 4096))
    written = w.DWORD()
    ctypes.set_last_error(0)
    accepted = kernel.WriteFile(handle, request, len(request), ctypes.byref(written), None)
    error = ctypes.get_last_error()
    require(not accepted and error == ERROR_DISK_FULL and written.value == 0)
    files._verify(kernel, handle, 0)


@dataclass(frozen=True)
class Volume:
    folder: Path
    native: str
    total: int
    cluster: int
    extra: int
    identity: tuple[int, int]

    def _confirm(self, site) -> None:
        require(self.native == "\\\\?\\Volume{" + site.guid + "}\\")
        require((site.serial, site.index) == self.identity)

    def check_folder(self) -> None:
        from tests.fixtures import volume_windows

        with volume_windows.directory(self.folder) as site:
            self._confirm(site)

    def check(self, *, expected_free: int) -> None:
        from tests.fixtures import extent_windows as files, volume_windows

        with volume_windows.directory(self.folder) as site:
            self._confirm(site)
            total, free, cluster = _query(self.native)
            require((total, cluster) == (self.total, self.cluster))
            require(expected_free in (0, SIZE, CAPACITY))
            if expected_free in (0, SIZE) and free != expected_free:
                raise SpaceMismatch(expected_free, free)
            if expected_free == 0:
                _overflow(files._api(), self.extra, cluster)
                require(_query(self.native) == (total, 0, cluster))
            elif expected_free == CAPACITY and free < CAPACITY:
                raise Unavailable("insufficient free storage")
            with volume_windows.directory(self.folder) as current:
                require(current == site)


@dataclass(frozen=True)
class _Candidate:
    folder: Path
    native: str
    total: int
    cluster: int
    identity: tuple[int, int]


@contextmanager
def _candidate(letter: str) -> Iterator[_Candidate]:
    drive = _drive(letter)
    from tests.fixtures import extent_windows as files, volume_windows

    folder = drive / ROOT
    kernel = files._api()
    kernel.GetDriveTypeW.argtypes = [w.LPCWSTR]
    kernel.GetVolumeNameForVolumeMountPointW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD]
    mount = ctypes.create_unicode_buffer(64)
    with ExitStack() as stack:
        stage = "tipo de unidade"
        try:
            if kernel.GetDriveTypeW(str(drive)) != DRIVE_FIXED:
                raise Unavailable("local fixed drive required")
            stage = "identidade NTFS"
            files._check(kernel.GetVolumeNameForVolumeMountPointW(str(drive), mount, len(mount)))
            root = stack.enter_context(volume_windows.directory(drive))
            site = stack.enter_context(volume_windows.directory(folder))
            require(root.guid == site.guid and root.serial == site.serial and root.index != site.index)
            native = "\\\\?\\Volume{" + site.guid + "}\\"
            require(mount.value.casefold() == native.casefold())
            stage = "pasta vazia"
            require(not os.listdir(folder))
            stage = "separação das unidades de uso corrente"
            # Duas letras podem identificar o mesmo volume de uso corrente.
            for path in _ordinary():
                with volume_windows.directory(path.resolve(strict=True)) as other:
                    require(other.guid != site.guid)
            stage = "capacidade e espaço livre"
            total, free, cluster = _query(native)
            require(free >= CAPACITY)
            stage = "permissões de criação na pasta de ensaio"
            with volume_windows.directory(folder, check_creation=True) as writable:
                require(writable == site)
        except (OSError, RuntimeError) as error:
            blocked = Unavailable("dedicated volume unavailable")
            blocked.stage = stage
            raise blocked from error

        yield _Candidate(folder, native, total, cluster, (site.serial, site.index))


def check_preparation(letter: str) -> None:
    """Conferir as condições iniciais sem criar o ficheiro de prova."""
    with _candidate(letter):
        pass


@contextmanager
def prepared(letter: str) -> Iterator[Volume]:
    from tests.fixtures import extent_windows as files

    # Uma consulta anterior não transfere a identidade nem a autorização.
    with _candidate(letter) as candidate:
        folder = candidate.folder
        kernel = files._api()
        # Não preencher espaço livre nem mudar permissões, formato ou quota.
        path = folder / ("proof-" + secrets.token_hex(16))
        flags = files.DELETE_ON_CLOSE | files.OPEN_REPARSE_POINT | files.FILE_ATTRIBUTE_NORMAL | WRITE_THROUGH
        handle = kernel.CreateFileW(str(path), files.GENERIC_READ_WRITE, 0, None, files.CREATE_NEW, flags, None)
        if not handle or handle == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            require(not os.get_handle_inheritable(handle))
            files._verify(kernel, handle, 0)
            volume = Volume(folder, candidate.native, candidate.total, candidate.cluster,
                            handle, candidate.identity)
            volume.check(expected_free=CAPACITY)
            try:
                yield volume
                volume.check(expected_free=CAPACITY)
            except Unavailable as error:
                # A preparação já terminou. Perder os contadores durante
                # o ensaio invalida a prova em vez de a dar como não iniciada.
                raise ObservationError("volume observation lost") from error
        finally:
            files._check(kernel.CloseHandle(handle))
            files._closed(path)
        require(not os.listdir(folder))
        # Com CAPACITY só consultamos o volume e a pasta, sem usar o
        # identificador já fechado da escrita adicional.
        try:
            volume.check(expected_free=CAPACITY)
        except Unavailable as error:
            raise ObservationError("volume observation lost after cleanup") from error
