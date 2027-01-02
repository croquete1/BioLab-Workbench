"""Débito durável compatível com o registo Rust, em instalação protegida."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
from threading import Lock
import stat
import sys
from typing import Iterator

if __package__:
    from .output_quota import UNIT, _CAPACITY, _temporary, _units, Reservation
else:
    from output_quota import UNIT, _CAPACITY, _temporary, _units, Reservation

_PROFILE = Path(__file__).absolute().with_name("output_profile.json")
_MAX_PROFILE = 16384
_PROFILE_LOCK = Lock()


@dataclass
class _ProcessBalance:
    profile: bytes
    owned: int = 0
    blocked: bool = False


_pinned: _ProcessBalance | None = None
_FREE = b"Z"
_USED = b"\xa5"


def _require(valid: bool) -> None:
    if not valid:
        raise OSError("Domínio de publicação não confirmado.")


def _identity(info: os.stat_result) -> tuple[int, int]:
    _require(bool(info.st_ino))
    return info.st_dev, info.st_ino


def _check(info: os.stat_result, folder: bool = False) -> None:
    _require(not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))
    if folder:
        _require(stat.S_ISDIR(info.st_mode))
    else:
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def _folder(path: Path) -> os.stat_result:
    _require(path.is_absolute() and ".." not in path.parts)
    if os.name == "nt":
        _require(len(path.drive) == 2 and path.drive[1] == ":")
    for ancestor in reversed(path.parents):
        _check(ancestor.lstat(), True)
    info = path.lstat()
    _check(info, True)
    return info


def _header_id(info: os.stat_result) -> str:
    # Rust usa o número de série de 32 bits de GetFileInformationByHandle.
    dev, ino = _identity(info)
    if os.name == "nt":
        dev &= 0xffffffff
    _require(0 <= dev < 1 << 64 and 0 < ino < 1 << 64)
    return f"{dev:016x} {ino:016x}"


def _policy():
    if sys.platform == "win32":
        if __package__:
            from . import windows_volume as policy
        else:
            import windows_volume as policy
    elif sys.platform == "linux":
        if __package__:
            from . import linux_confinement as policy
        else:
            import linux_confinement as policy
    else:
        raise OSError("Sistema sem política de volume.")
    return policy


# Pastas exclusivas dos lotes fixos. A dívida é sempre anterior ao mkdir.
_BATCHES = ("workspace-demo", "queue-reports", "hardware-reports")


def _retained_floor(root: Path) -> int:
    total = 0
    reservation = Reservation(0)
    volume = _identity(_folder(root))[0]

    def count(folder: Path, batch: bool) -> None:
        nonlocal total
        identity = _identity(_folder(folder))
        _require(identity[0] == volume)
        with os.scandir(folder) as entries:
            for index, entry in enumerate(entries):
                _require(index < 10_000)
                path = folder / entry.name
                info = path.lstat()
                if not batch and entry.name in _BATCHES:
                    total += 1
                    count(path, True)
                elif not batch and stat.S_ISDIR(info.st_mode):
                    _check(info, True)
                    _require(entry.name.lower() not in _BATCHES)
                else:
                    _check(info)
                    _require(_identity(info)[0] == volume)
                    size = reservation._occupied(path, info)
                    _require(size >= 0)
                    total += _units(max(info.st_size, size))
                    current = path.lstat()
                    _check(current)
                    _require(os.path.samestat(info, current) and info.st_size == current.st_size)
                _require(total <= _CAPACITY)
        _require(_identity(_folder(folder)) == identity)

    count(root, False)
    return total


@dataclass(frozen=True)
class Installation:
    ledger: Path
    root: Path
    physical: bool = False
    minimum: int = 0

    def snapshot(self) -> tuple[bytes, bytes]:
        _require(self.ledger.name == "biolab-quota-v1.blq")
        parent = _folder(self.ledger.parent)
        root = _folder(self.root)
        file = self.ledger.lstat()
        _check(file)
        _require(parent.st_dev == root.st_dev == file.st_dev)
        _require(not os.path.samestat(parent, root))
        _require(self.root not in self.ledger.parents and self.root not in _PROFILE.parents)
        if os.name != "nt":
            _require(not (parent.st_mode | root.st_mode) & 0o022)
        if os.name != "nt":
            _require(not file.st_mode & 0o077)
        header = f"biolab-quota-v1 {_header_id(parent)} {_header_id(file)}\n".encode("ascii")
        binding = ["quota-v1", str(self.ledger), str(self.root),
                   _identity(parent), _identity(file), _identity(root)]
        if self.physical:
            _require(type(self.minimum) is int and 0 <= self.minimum <= _CAPACITY)
            binding[0] = "quota-v3"
            binding.extend((_policy().native_volume(self), self.minimum))
        profile = json.dumps(binding, separators=(",", ":")).encode("ascii")
        _require(len(profile) <= _MAX_PROFILE)
        return profile, header

    @contextmanager
    def locked(self, profile: bytes, *, readonly: bool = False) -> Iterator[tuple[int, bytes, int]]:
        expected, header = self.snapshot()
        _require(profile == expected)
        flags = (os.O_RDONLY if readonly else os.O_RDWR) | getattr(os, "O_BINARY", 0)
        if sys.platform == "linux":
            flags |= os.O_NOFOLLOW | os.O_NONBLOCK
        else:
            _require(sys.platform == "win32")
        fd = os.open(self.ledger, flags)
        try:
            # Exclusão não bloqueante. O fecho liberta também após falha.
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, len(header) + _CAPACITY)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            used = self.read(fd, profile, header)
            yield fd, header, used
        finally:
            os.close(fd)

    def read(self, fd: int, profile: bytes, header: bytes) -> int:
        _require(self.snapshot() == (profile, header))
        info = os.fstat(fd)
        _check(info)
        _require(os.path.samestat(info, self.ledger.lstat()) and not os.get_inheritable(fd))
        _require(info.st_size == len(header) + _CAPACITY)
        os.lseek(fd, 0, os.SEEK_SET)
        raw = os.read(fd, info.st_size + 1)
        cells = raw[len(header):]
        used = len(cells) - len(cells.lstrip(_USED))
        _require(self.minimum <= used <= _CAPACITY and raw == header + _USED * used + _FREE * (_CAPACITY - used))
        if self.physical:
            _require(used >= _retained_floor(self.root))
            _require(self.snapshot() == (profile, header))
        return used


def rust_build_environment(ledger: Path, root: Path) -> dict[str, str]:
    return _build_environment(Installation(ledger, root, physical=True))


def _build_environment(installation: Installation) -> dict[str, str]:
    """Valores de compilação locais. Nunca aceitar uma identidade fornecida pelo cliente."""
    ledger, root = installation.ledger, installation.root
    profile, _ = installation.snapshot()
    with installation.locked(profile) as (fd, header, used):
        pin = "fixture-v1"
        if installation.physical:
            measure = json.loads(profile)[6]
            identity = measure[0] if sys.platform == "win32" else f"ext4:{measure[3]}"
            pin = f"{identity}|{measure[2]}"
        values = {
            "BIOLAB_QUOTA_VOLUME": pin,
            "BIOLAB_QUOTA_MINIMUM": str(used),
            "BIOLAB_QUOTA_LEDGER_PATH": str(ledger),
            "BIOLAB_QUOTA_LEDGER_ID": header.decode("ascii").removeprefix("biolab-quota-v1 ").rstrip("\n"),
            "BIOLAB_QUOTA_ROOT_PATH": str(root),
            "BIOLAB_QUOTA_ROOT_ID": _header_id(root.lstat()),
        }
        _require(installation.read(fd, profile, header) == used)
        return values


def prepare_profile(ledger: Path, root: Path, *, physical: bool = False) -> bytes:
    installation = Installation(ledger, root, physical)
    profile, _ = installation.snapshot()
    with installation.locked(profile) as (fd, header, used):
        if not physical:
            return profile
        data = json.loads(profile)
        data[7] = used
        fixed = Installation(ledger, root, True, used)
        pinned = json.dumps(data, separators=(",", ":")).encode("ascii")
        _require(fixed.read(fd, pinned, header) == used)
        return pinned


@dataclass(frozen=True)
class Binding:
    installation: Installation
    profile: bytes

    def _balance(self, used: int) -> _ProcessBalance:
        # Rust pode libertar parcelas temporárias. Só os débitos próprios
        # deste processo Python constituem um mínimo permanente conhecido.
        current = _pinned
        if current is None or current.profile != self.profile or current.blocked:
            raise OSError("Perfil de publicação indisponível.")
        if used < self.installation.minimum + current.owned:
            current.blocked = True
            raise OSError("Saldo incompatível com as publicações.")
        return current

    def debit(self, charge: int) -> int:
        _require(charge > 0 and charge % UNIT == 0)
        if self.installation.physical:
            _policy().writer_limits()
        count = charge // UNIT
        with self.installation.locked(self.profile) as (fd, header, used):
            with _PROFILE_LOCK:
                current = self._balance(used)
                _require(used + count <= _CAPACITY)
                os.lseek(fd, len(header) + used, os.SEEK_SET)
                # Uma escrita incerta exige reconciliação antes de continuar.
                current.blocked = True
                _require(os.write(fd, _USED * count) == count)
                os.fsync(fd)
                _require(self.installation.read(fd, self.profile, header) == used + count)
                current.owned += count
                current.blocked = False
                return count

    def confirm(self, count: int) -> None:
        if self.installation.physical:
            _policy().writer_limits()
        with self.installation.locked(self.profile) as (_, _, used):
            with _PROFILE_LOCK:
                _require(0 < count <= self._balance(used).owned)


def _load_profile() -> bytes:
    global _pinned
    info = _PROFILE.lstat()
    _check(info)
    _require(info.st_size <= _MAX_PROFILE)
    with _PROFILE.open("rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())))
        raw = stream.read(_MAX_PROFILE + 1)
    _require(len(raw) == info.st_size and os.path.samestat(info, _PROFILE.lstat()))
    profile = raw.removesuffix(b"\n").removesuffix(b"\r")
    with _PROFILE_LOCK:
        if _pinned is None:
            _pinned = _ProcessBalance(profile)
        _require(_pinned.profile == profile and not _pinned.blocked)
    return profile


def configured_binding(destination: Path | None = None) -> Binding | None:
    profile = _load_profile()
    if profile == b'"development-v1"':
        return None
    try:
        data = json.loads(profile)
    except RecursionError as exc:
        raise ValueError("Perfil inválido.") from exc
    _require(type(data) is list and ((len(data) == 6 and data[0] == "quota-v1")
                                     or (len(data) == 8 and data[0] == "quota-v3"))
             and type(data[1]) is str and type(data[2]) is str)
    if destination is not None:
        _require(data[2] == str(destination.parent))
        _require(destination.name not in ("", ".", ".."))
        name = destination.name.lower()
        _require(not name.startswith(".biolab-") and name != "biolab-quota-v1.blq"
                 and not _temporary(name))
    installation = Installation(Path(data[1]), Path(data[2]), data[0] == "quota-v3",
                                data[7] if len(data) == 8 else 0)
    _require(installation.snapshot()[0] == profile)
    return Binding(installation, profile)


def binding(destination: Path) -> Binding | None:
    return configured_binding(destination)


if __name__ == "__main__":
    try:
        _require(len(sys.argv) == 3)
        if __package__:
            from .cli_exit import write_complete
        else:
            from cli_exit import write_complete
        write_complete(sys.stdout.buffer, prepare_profile(Path(sys.argv[1]), Path(sys.argv[2]), physical=True) + b"\n")
    except (OSError, ValueError, ImportError, KeyError):
        sys.exit("Não foi possível preparar o perfil.")
