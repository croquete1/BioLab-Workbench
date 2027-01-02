"""Áreas próprias da integração e prova de ocupação pelos dois escritores."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import errno
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile

from scripts.local_input import read_regular_file
from tests.fixtures.echo_limits import ObservationError, require
from tests.fixtures.echo_storage import CAPACITY, MAX_SLOTS, SIZE
from tests.fixtures.ntfs_probe import Volume

TMPFS = Path("/scratch")
RECORDS = ("state", "state.checkpoint.lock", "state.lock")
MAX_RECORD = 65536
Identity = tuple[int, int]


def _identity(path: Path, *, directory: bool) -> Identity:
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require(info.st_ino > 0)
    return info.st_dev, info.st_ino


@dataclass(frozen=True)
class Snapshot:
    root: Identity
    ids: tuple[Identity, ...]
    contents: tuple[bytes, bytes, bytes]
    allocated: tuple[int, ...]

    @property
    def pair(self) -> bytes:
        return self.contents[0] + b"===\n" + self.contents[1]


def snapshot(folder: Path) -> Snapshot:
    root = _identity(folder, directory=True)
    files = [folder / name for name in RECORDS]
    ids = tuple(_identity(path, directory=False) for path in files)
    require(all(volume == root[0] for volume, _ in ids))
    with ExitStack() as stack:
        meters = tuple(stack.enter_context(_retain_file(path, identity))
                       for path, identity in zip(files, ids, strict=True))
        before = tuple(meter() for meter in meters)
        state, record, marker = (read_regular_file(path, MAX_RECORD) for path in files)
        require(tuple(meter() for meter in meters) == before)
        allocated = _check_records(before, (state, record, marker))
    require(len(set(ids)) == len(files) and marker == b"biolab-queue-lock\t2\n")
    require(ids == tuple(_identity(path, directory=False) for path in files))
    require(b"===\n" not in state and b"===\n" not in record)
    require(_identity(folder, directory=True) == root)
    return Snapshot(root, ids, (state, record, marker), allocated)


def _check_records(samples: tuple[tuple[int, int], ...], contents: tuple[bytes, ...]) -> tuple[int, ...]:
    require(len(samples) == len(contents) == len(RECORDS))
    for (length, allocated), data in zip(samples, contents, strict=True):
        require(type(length) is int and length == len(data) <= MAX_RECORD)
        require(type(allocated) is int and 0 <= allocated <= MAX_RECORD)
    return tuple(size for _, size in samples)


@contextmanager
def _retain_file(
    path: Path, expected: Identity, *, retained: bool = False,
) -> Iterator[Callable[[], tuple[int, int]]]:
    if sys.platform == "linux":
        handle = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            def measure(*, replaced: bool = False) -> tuple[int, int]:
                info = os.fstat(handle)
                require(stat.S_ISREG(info.st_mode) and (info.st_nlink == 1 or (replaced and info.st_nlink == 0)))
                require((info.st_dev, info.st_ino) == expected)
                return info.st_size, info.st_blocks * 512

            measure()
            yield lambda: measure(replaced=retained)
        finally:
            os.close(handle)
    else:
        import ctypes
        from ctypes import wintypes as w
        from tests.fixtures import extent_windows as files, observe_slots

        kernel = files._api()
        handle = kernel.CreateFileW(
            str(path), files.FILE_READ_ATTRIBUTES, observe_slots.SHARE_READ_WRITE_DELETE,
            None, observe_slots.OPEN_EXISTING, files.OPEN_REPARSE_POINT, None,
        )
        if not handle or handle == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            require(not os.get_handle_inheritable(handle))

            def measure_windows() -> tuple[int, int]:
                require(observe_slots._identity(kernel, handle, directory=False, full_serial=True) == expected)
                return files.publication_size(kernel, handle)

            measure_windows()

            def measure_retained() -> tuple[int, int]:
                # O mesmo identificador continua aberto após a remoção do nome.
                info = files._standard(kernel, handle, retained=True)
                return info.length, info.allocation

            yield measure_retained if retained else measure_windows
        finally:
            files._check(kernel.CloseHandle(handle))


@contextmanager
def retain(folder: Path, original: Snapshot) -> Iterator[None]:
    # Impedir a reutilização dos índices durante as duas substituições
    # atómicas do registo. O marcador de exclusão fica para o dono.
    with ExitStack() as stack:
        meters = tuple(
            stack.enter_context(_retain_file(folder / RECORDS[i], original.ids[i], retained=True))
            for i in (0, 1)
        )
        require(original == snapshot(folder))
        yield
        current = snapshot(folder)
        require(current.root == original.root)
        require(current.allocated[2] == original.allocated[2])
        # Os dois nomes substituídos continuam retidos. Contar o marcador uma vez.
        retained = tuple(meter() for meter in meters)
        for i, (length, allocated) in enumerate(retained):
            require(length == len(original.contents[i]) and allocated == original.allocated[i])
        require(sum(size for _, size in retained) + sum(current.allocated) <= 5 * MAX_RECORD)
        require(not set(original.ids[:2]) & set(current.ids[:2]) and original.ids[2] == current.ids[2])


def _check_mount(records: bytes, volume: int) -> None:
    # O tamanho sozinho não distingue um tmpfs exclusivo de uma fatia de
    # outra árvore. Exigir a raiz do sistema de ficheiros, sem submontagens.
    expected = f"{os.major(volume)}:{os.minor(volume)}".encode("ascii")
    found = False
    for line in records.splitlines():
        fixed, separator, metadata = line.partition(b" - ")
        fields = fixed.split()
        require(separator and len(fields) >= 6)
        path = fields[4]
        require(not path.startswith(b"/scratch/"))
        if path == b"/scratch":
            require(not found and fields[2] == expected and fields[3] == b"/")
            require(metadata.partition(b" ")[0] == b"tmpfs")
            require({b"rw", b"noexec", b"nosuid", b"nodev"} <= set(fields[5].split(b",")))
            found = True
    require(found)


def _tmpfs(expected: int) -> None:
    require(sys.platform == "linux" and os.geteuid() != 0 and TMPFS.is_mount())
    root = TMPFS.lstat()
    require(stat.S_ISDIR(root.st_mode) and root.st_uid == os.geteuid() and stat.S_IMODE(root.st_mode) == 0o700)
    volume = root.st_dev
    with open("/proc/self/mountinfo", "rb") as source:
        records = source.read(1024 * 1024 + 1)
    require(len(records) <= 1024 * 1024)
    _check_mount(records, volume)
    for folder in ("shared", "shared/slots", "shared/delivery"):
        path = TMPFS / folder
        require(_identity(path, directory=True)[0] == volume)
    info = os.statvfs(TMPFS)
    protection = os.ST_NOEXEC | os.ST_NOSUID | os.ST_NODEV
    require(info.f_flag & protection == protection and not info.f_flag & os.ST_RDONLY)
    require(info.f_frsize * info.f_blocks == CAPACITY)
    require(info.f_frsize * info.f_bavail == info.f_frsize * info.f_bfree == expected)
    if expected:
        return
    handle = os.open(TMPFS, os.O_TMPFILE | os.O_RDWR | os.O_CLOEXEC, 0o600)
    try:
        try:
            os.write(handle, b"*")
        except OSError as error:
            require(error.errno == errno.ENOSPC)
        else:
            raise ObservationError("extra allocation accepted")
        require(os.fstat(handle).st_size == 0)
    finally:
        os.close(handle)


@dataclass(frozen=True)
class Occupancy:
    slots: frozenset[Identity]
    delivery: Identity | None


def _measure(storage: Path, *, delivery: int = 1) -> Occupancy:
    from tests.fixtures.observe_slots import measure

    rows = []
    for name, count in (("slots", MAX_SLOTS - 1), ("delivery", delivery)):
        if count == 0:
            require(not os.listdir(storage / name))
            continue
        data = measure(storage / name)
        require(data[:5] == b"BLQ1" + bytes([count]) and len(data) == 5 + count * 20)
        rows.extend(struct.iter_unpack(">IQQ", data[5:]))
    require(len({serial for serial, _, _ in rows}) == 1)
    count = MAX_SLOTS - 1 + delivery
    require(len({index for _, index, _ in rows}) == count)
    require(all(size == SIZE for _, _, size in rows) and sum(row[2] for row in rows) == count * SIZE)
    slots = frozenset((serial, index) for serial, index, _ in rows[:MAX_SLOTS - 1])
    return Occupancy(slots, (rows[-1][0], rows[-1][1]) if delivery else None)


def _compete(root: Path, *, occupied: bool) -> None:
    from tests.fixtures import volume_windows

    env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot")}
    probe = Path(volume_windows.__file__).resolve()
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(probe), "compete"], cwd=root,
        stdin=subprocess.DEVNULL, capture_output=True, timeout=5, close_fds=True, env=env,
    )
    require(result.returncode == (32 if occupied else 0) and result.stdout == result.stderr == b"")


@dataclass
class Site:
    folder: Path
    storage: Path
    contender: Path | None
    volume: Volume | None
    root: Identity
    check_trees: Callable[[], None]
    approved: Snapshot | None = None
    occupied: Occupancy | None = None

    @contextmanager
    def _storage_volume(self, expected_free: int) -> Iterator[None]:
        if self.volume is None:
            yield
            return
        from tests.fixtures import volume_windows

        with volume_windows.layout(self.storage) as current:
            require(self.volume.native == "\\\\?\\Volume{" + current.guid + "}\\")
            require(current.serial == self.volume.identity[0])
            yield
            self.volume.check(expected_free=expected_free)

    def _measure(self, delivery: int) -> Occupancy:
        result = _measure(self.storage, delivery=delivery)
        if self.volume:
            require(all(serial == self.volume.identity[0] for serial, _ in result.slots))
        return result

    def full(self) -> None:
        self.check_trees()
        if self.contender is not None:
            with self._storage_volume(0):
                before = self._measure(1)
                require(self.occupied is None or self.occupied == before)
                self.check_trees()
                _compete(self.contender, occupied=True)
            require(self._measure(1) == before)
            self.check_trees()
            self.occupied = before
        elif self.storage == TMPFS / "shared":
            _tmpfs(0)
            self.check_trees()

    def held(self) -> None:
        self.check_trees()
        # A extensão de entrega saiu com o supervisor. As 31 da fila
        # continuam reservadas até o dono sair, sem admissão concorrente.
        if self.contender is not None:
            require(self.occupied is not None)
            remaining = Occupancy(self.occupied.slots, None)
            with self._storage_volume(SIZE):
                require(self._measure(0) == remaining)
                self.check_trees()
                _compete(self.contender, occupied=True)
            require(self._measure(0) == remaining)
        elif self.storage == TMPFS / "shared":
            require(not os.listdir(self.storage / "delivery"))
            _tmpfs(SIZE)
        self.check_trees()

    def empty(self) -> None:
        self.check_trees()
        require(set(os.listdir(self.storage)) == {"slots", "delivery"})
        require(not os.listdir(self.storage / "slots") and not os.listdir(self.storage / "delivery"))
        if self.contender is not None:
            with self._storage_volume(CAPACITY):
                if self.volume:
                    self.volume.check(expected_free=CAPACITY)
                self.check_trees()
                _compete(self.contender, occupied=False)
        elif self.storage == TMPFS / "shared":
            _tmpfs(CAPACITY)
        self.check_trees()

    def confirm_records(self, expected: Snapshot) -> None:
        self.approved = None
        require(expected.root == self.root and snapshot(self.folder) == expected)
        self.approved = expected


@contextmanager
def area(*, tmpfs: bool, volume: Volume | None = None) -> Iterator[Site]:
    require(volume is None or sys.platform == "win32" and not tmpfs)
    if tmpfs:
        _tmpfs(CAPACITY)
    with ExitStack() as stack:
        owned: dict[Path, Identity] = {}

        def check_parent(path: Path) -> None:
            if path.parent in owned:
                check_chain(path.parent)
            elif volume is not None and path.parent == volume.folder:
                # A raiz externa nunca pertence à lista de remoção.
                volume.check_folder()

        def check_chain(path: Path) -> None:
            # Mover os filhos originais para outra raiz conserva os seus índices.
            # Conferir primeiro os antecessores criados por esta prova.
            check_parent(path)
            require(_identity(path, directory=True) == owned[path])

        def own(path: Path, *, new: bool = True) -> Path:
            check_parent(path)
            if new:
                path.mkdir(mode=0o700)
                check_parent(path)
            owned[path] = _identity(path, directory=True)

            def release(error_type, error, traceback) -> None:
                check_chain(path)
                # O ExitStack transmite também a falha de uma libertação
                # anterior. Não a ocultar com um erro de pasta não vazia.
                if os.listdir(path) and error_type is not None:
                    return
                check_chain(path)
                path.rmdir()

            stack.push(release)
            return path

        def tree(parent: Path, name: str) -> Path:
            path = own(parent / name)
            own(path / "slots")
            own(path / "delivery")
            return path

        folder = own(Path(tempfile.mkdtemp(prefix="bl-integrated-")).resolve(strict=True), new=False)
        parent = folder if volume is None else volume.folder
        storage = TMPFS / "shared" if tmpfs else tree(parent, "shared")
        contender = tree(own(parent / "contender"), "shared") if sys.platform == "win32" else None

        # As pastas fornecidas pelo ensaio Linux são observadas, nunca
        # adicionadas à lista de remoção. Fixar também os antecessores.
        observed = {
            path: _identity(path, directory=True)
            for path in ((TMPFS, storage, storage / "slots", storage / "delivery") if tmpfs else ())
        }

        def check_trees() -> None:
            if volume is not None:
                volume.check_folder()
            for path, expected in (*owned.items(), *observed.items()):
                require(_identity(path, directory=True) == expected)

        site = Site(folder, storage, contender, volume, owned[folder], check_trees)
        site.empty()
        try:
            yield site
        finally:
            # Não percorrer nem apagar uma árvore por nome. Só os três
            # originais que a CLI reviu após a recolha de todos os processos.
            verified = site.approved
            check_chain(folder)
            if verified is not None and (sys.exception() is None or snapshot(folder) == verified):
                require(snapshot(folder) == verified)
                for name, identity, data in zip(RECORDS, verified.ids, verified.contents, strict=True):
                    check_chain(folder)
                    path = folder / name
                    require(_identity(path, directory=False) == identity)
                    require(read_regular_file(path, MAX_RECORD) == data)
                    require(_identity(path, directory=False) == identity)
                    check_chain(folder)
                    path.unlink()
