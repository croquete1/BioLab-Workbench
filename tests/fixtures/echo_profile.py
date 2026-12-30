"""Custódia do perfil descartável da sonda. Nunca adotar um perfil existente."""
from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import f01_sandbox as sandbox
from tests.fixtures.echo_limits import ObservationError, read_control, require

NONCE_BYTES = 16
END = b"E"
REMOVED = b"D"


def _api():
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    userenv.CreateAppContainerProfile.argtypes = [
        w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, ctypes.POINTER(w.LPVOID),
    ]
    userenv.CreateAppContainerProfile.restype = ctypes.c_long
    userenv.DeriveAppContainerSidFromAppContainerName.argtypes = [
        w.LPCWSTR, ctypes.POINTER(w.LPVOID),
    ]
    userenv.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
    userenv.GetAppContainerFolderPath.argtypes = [w.LPCWSTR, ctypes.POINTER(w.LPWSTR)]
    userenv.GetAppContainerFolderPath.restype = ctypes.c_long
    return userenv


def _name(nonce: bytes) -> str:
    require(len(nonce) == NONCE_BYTES)
    return "BioLab.TestEcho." + nonce.hex()


def _container_folder(userenv, sid) -> Path:
    text = sandbox._windows_sid_text(sid.value)
    path = w.LPWSTR()
    ole = ctypes.WinDLL("ole32", use_last_error=True)
    ole.CoTaskMemFree.argtypes = [w.LPVOID]
    ole.CoTaskMemFree.restype = None
    status = userenv.GetAppContainerFolderPath(text, ctypes.byref(path))
    try:
        require(status == 0 and path.value)
        folder = Path(path.value)
        require(folder.is_absolute() and folder.name.lower() == "ac" and folder.parent.is_dir())
        return folder
    finally:
        if path:
            ole.CoTaskMemFree(path)


def _profile_directory(userenv, sid, name: str) -> Path:
    folder = _container_folder(userenv, sid)
    require(folder.parent.name.casefold() == name.casefold())
    return folder


def disposable_root(sid) -> Path:
    """Conferir a identidade pela segunda vez a partir do token real, sem remover o perfil."""
    folder = _container_folder(_api(), sid)
    name = folder.parent.name.casefold()
    prefix = "biolab.testecho."
    require(name.startswith(prefix) and len(name) == len(prefix) + 2 * NONCE_BYTES)
    nonce = bytes.fromhex(name[len(prefix):])
    with observe(nonce) as (derived, confirmed):
        require(confirmed == folder)
        require(sandbox._windows_sid_text(derived.value) == sandbox._windows_sid_text(sid.value))
    return folder.parent


def _require_removed(root: Path) -> None:
    for _ in range(50):
        try:
            root.lstat()
        except FileNotFoundError:
            return
        time.sleep(0.05)
    raise ObservationError("profile cleanup not observed")


@contextmanager
def _identity(userenv, nonce: bytes):
    # Uma criação falhada nunca confere direitos sobre um perfil preexistente.
    # Não atribuir capacidades nem conceder acesso a caminhos do projeto.
    name = _name(nonce)
    sid = w.LPVOID()
    result = userenv.CreateAppContainerProfile(
        name, "BioLab F02 test", "Temporary, no capabilities", None, 0, ctypes.byref(sid),
    )
    if result != 0:
        if sid.value:
            sandbox._free_windows_appcontainer_sid(sid.value)
        raise ObservationError(f"disposable profile unavailable {result & 0xFFFFFFFF:08X}")
    root = None
    try:
        require(sid.value)
        folder = _profile_directory(userenv, sid, name)
        root = folder.parent
        yield sid, folder
    finally:
        try:
            if sid.value:
                sandbox._free_windows_appcontainer_sid(sid.value)
        finally:
            sandbox._delete_windows_appcontainer_profile(name)
            if root is not None:
                _require_removed(root)


@contextmanager
def observe(nonce: bytes):
    """Só observar. A autoridade para remover fica no processo que criou."""
    userenv = _api()
    sid = w.LPVOID()
    name = _name(nonce)
    require(userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid)) == 0)
    try:
        require(sid.value)
        folder = _profile_directory(userenv, sid, name)
        yield sid, folder
    finally:
        if sid.value:
            sandbox._free_windows_appcontainer_sid(sid.value)


def _receive(stream, size: int, timeout: int) -> bytes:
    deadline = time.monotonic() + timeout
    data = bytearray()
    while len(data) < size:
        require(time.monotonic() < deadline)
        chunk = read_control(size - len(data), source=stream)
        if chunk is None:
            time.sleep(0.01)
            continue
        if not chunk:
            break
        data.extend(chunk)
    return bytes(data)


def hold() -> None:
    require(sys.argv[1:] == ["own"] and _receive(sys.stdin, 1, 5) == b"P")
    nonce = os.urandom(NONCE_BYTES)
    with _identity(_api(), nonce):
        require(sys.stdout.buffer.write(nonce) == NONCE_BYTES)
        sys.stdout.buffer.flush()
        # Só o supervisor tem a outra extremidade. A perda sem destrutores
        # também produz EOF. Nunca aceitar um nome em stdin.
        value = _receive(sys.stdin, 2, 30)
        require(value in (END, b""))
    if value == END:
        sys.stdout.buffer.write(REMOVED)
        sys.stdout.buffer.flush()


def _finish_owner(owner: subprocess.Popen, ready: bool) -> None:
    # Sem confirmação inicial, o EOF pede a limpeza sem escrever
    # num canal já fechado nem mascarar a recusa de criação.
    try:
        with closing(owner.stdin) as control:
            if ready:
                require(control.write(END) == len(END))
    finally:
        status = owner.wait(timeout=8)
    if ready:
        require(status == 0)
        require(_receive(owner.stdout, 2, 1) == REMOVED)


@contextmanager
def disposable():
    env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
    with subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), "own"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=env, close_fds=True, bufsize=0,
    ) as owner:
        root = None
        ready = False
        try:
            require(owner.stdin.write(b"P") == 1)
            nonce = _receive(owner.stdout, NONCE_BYTES, 7)
            if len(nonce) != NONCE_BYTES or owner.poll() is not None:
                raise ObservationError("profile owner unavailable before readiness")
            ready = True
            with observe(nonce) as (sid, folder):
                root = folder.parent
                yield sid, folder, owner.pid, nonce
        finally:
            try:
                _finish_owner(owner, ready)
            finally:
                if root is not None:
                    _require_removed(root)


if __name__ == "__main__":
    try:
        hold()
    except (OSError, RuntimeError, ValueError):
        raise SystemExit(24) from None
