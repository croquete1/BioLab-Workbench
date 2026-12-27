"""Terminar o supervisor durante a prova nativa, sob uma testemunha exterior."""
from contextlib import ExitStack
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_limits as limits, process_tree
from tests.fixtures.echo_limits import require
from tests.fixtures.echo_frame import fixed_identifier

TIMEOUT = 10
RECORD = 24


def _pid(value: int) -> bytes:
    require(1 < value < 2**32)
    return value.to_bytes(4, "big")


def _ready(record: bytes) -> None:
    require(len(record) == RECORD)
    require(sys.stdout.buffer.write(record) == RECORD)
    sys.stdout.buffer.flush()
    time.sleep(TIMEOUT)
    raise RuntimeError("no forced stop")


def _env() -> dict[str, str]:
    return {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}


def _handshake(identifier: bytes | None) -> bool:
    if identifier is None:
        return True
    # O observador exterior só confirma depois de perder o dono da fila.
    # Mesmo se o diálogo falhar há que terminar e recolher os processos.
    try:
        require(limits.read_control(1) is None)
        notice = b"R" + identifier
        if sys.argv[1:] == ["watch-shared"]:
            from tests.fixtures.observe_slots import delivery_identity
            notice = b"S" + identifier + delivery_identity()
        require(sys.stderr.buffer.write(notice) == len(notice))
        sys.stderr.buffer.flush()
        deadline = time.monotonic() + TIMEOUT
        require(limits.take_control(5, deadline) == b"C" + identifier)
        while time.monotonic() < deadline:
            end = limits.read_control(1)
            if end is not None:
                return end == b""
            time.sleep(0.01)
    except (OSError, limits.ObservationError):
        return False
    return False


def _supervisor(frame: bytes | None, delivery: tuple[int, int] | None = None) -> None:
    if sys.platform == "win32":
        from tests.fixtures import echo_windows

        with echo_windows._worker(time.monotonic() + TIMEOUT) as (_, process, streams, owner, nonce, _):
            if frame is not None:
                prefix = b"F" + frame[:128].hex().encode("ascii")
                require(streams[0].write(prefix) == len(prefix))
                streams[0].flush()
            _ready(_pid(process.pid) + _pid(owner) + nonce)
    elif sys.platform == "linux":
        process_tree.become_subreaper()
        path = Path(__file__).resolve().with_name("adapter-process.py")
        mode = "limited-timeout" if frame is None else "limited-echo"
        require((frame is None) == (delivery is None))
        source, target = os.pipe() if delivery is None else delivery
        with os.fdopen(target, "wb") as writer, subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", str(path), mode], env=_env(),
            stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            close_fds=True,
        ) as child, limits.observe_process(child):
            os.close(source)
            writer.write(limits.RELEASE + _pid(os.getpid()))
            writer.flush()
            from tests.fixtures.echo_linux import verify_worker

            require(child.stdout.read(1) == limits.PROOF)
            verify_worker(child)
            if frame is not None:
                require(writer.write(frame[:128]) == 128)
                # Ao terminar um processo, o kernel fecha os descritores antes de
                # enviar o sinal de morte do pai. O trabalhador podia ler EOF e
                # sair sozinho nesse intervalo. Fechar já esta cópia obriga a
                # testemunha a conservar a outra durante toda a prova.
                writer.close()
            _ready(_pid(child.pid) + bytes(20))
    else:
        raise RuntimeError("unsupported")


def _windows(supervisor: subprocess.Popen, info: bytes, identifier: bytes | None) -> None:
    import ctypes
    from ctypes import wintypes as w
    from tests.fixtures import echo_profile

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    with ExitStack() as stack:
        def witness(key: bytes):
            pid = int.from_bytes(key, "big")
            require(pid > 1)
            handle = kernel.OpenProcess(0x00100000 | 0x1000, False, pid)
            require(handle)
            stack.callback(lambda: require(kernel.CloseHandle(handle)))
            require(kernel.WaitForSingleObject(handle, 0) == 258)
            return handle

        worker = witness(info[:4])
        owner = witness(info[4:8])
        with echo_profile.observe(info[8:]) as (_, folder):
            root = folder.parent
        ready = _handshake(identifier)
        active = all(kernel.WaitForSingleObject(handle, 0) == 258 for handle in (worker, owner))
        supervisor.kill()
        require(supervisor.wait(timeout=3) == 1)
        require(kernel.WaitForSingleObject(worker, TIMEOUT * 1000) == 0)
        require(kernel.WaitForSingleObject(owner, TIMEOUT * 1000) == 0)
        status = w.DWORD()
        require(kernel.GetExitCodeProcess(owner, ctypes.byref(status)) and status.value == 0)
        echo_profile._require_removed(root)
        require(ready and active)


def _linux(supervisor: subprocess.Popen, info: bytes, identifier: bytes | None) -> None:
    pid = int.from_bytes(info[:4], "big")
    require(pid > 1 and not any(info[4:]))
    with ExitStack() as stack:
        descriptor = os.pidfd_open(pid)
        stack.callback(os.close, descriptor)
        watched = select.poll()
        watched.register(descriptor, select.POLLIN)
        require(not watched.poll(0))
        ready = _handshake(identifier)
        active = not watched.poll(0)
        supervisor.kill()
        require(supervisor.wait(timeout=3) == -signal.SIGKILL)
        require(any(event & select.POLLIN for _, event in watched.poll(3000)))
        observed, status = os.waitpid(pid, os.WNOHANG)
        require(observed == pid and os.waitstatus_to_exitcode(status) == -signal.SIGKILL)
        process_tree.require_no_children()
        require(ready and active)


def witness(*, attached: bool = False, shared: bool = False) -> None:
    from tests.fixtures.echo_frame import MAX_FRAME_BYTES
    from tests.fixtures.echo_probe import require_descriptor

    require_descriptor()
    frame = identifier = None
    if attached:
        deadline = time.monotonic() + TIMEOUT
        count = int.from_bytes(limits.take_control(4, deadline), "big")
        require(0 < count <= MAX_FRAME_BYTES)
        frame = limits.take_control(count, deadline)
        identifier = fixed_identifier(frame)
    if sys.platform == "linux":
        process_tree.become_subreaper()
    require(sys.platform in ("win32", "linux"))
    require(not shared or attached)
    mode = "hold-shared" if shared else ("hold-frame" if attached else "hold")
    # Em Linux a entrada do trabalhador pertence à testemunha. Sem EOF, só o
    # sinal do kernel pode terminar o trabalhador após a perda do supervisor.
    delivery = os.pipe() if attached and sys.platform == "linux" else ()
    with ExitStack() as stack, subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), mode,
         *map(str, delivery)],
        env=_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, close_fds=True, pass_fds=delivery,
    ) as supervisor:
        if delivery:
            os.close(delivery[0])
            stack.callback(os.close, delivery[1])
        try:
            if frame is not None:
                require(supervisor.stdin.write(frame) == len(frame))
            supervisor.stdin.close()
            info = limits.take_control(RECORD, time.monotonic() + TIMEOUT, source=supervisor.stdout)
            require(len(info) == RECORD and supervisor.poll() is None)
            observe = _windows if sys.platform == "win32" else _linux
            observe(supervisor, info, identifier)
            require(supervisor.stdout.read(1) == b"")
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait(timeout=3)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["witness"]:
            witness()
        elif sys.argv[1:] in (["watch"], ["watch-shared"]):
            witness(attached=True, shared=sys.argv[1] == "watch-shared")
        elif sys.argv[1:] == ["hold"] or sys.argv[1:2] in (["hold-frame"], ["hold-shared"]):
            from tests.fixtures.echo_frame import MAX_FRAME_BYTES
            from tests.fixtures.echo_storage import reserve, shared_delivery

            frame = delivery = None
            payload = b"proof"
            if sys.argv[1] != "hold":
                expected = 2 if sys.platform == "linux" else 0
                require(len(sys.argv) == 2 + expected)
                if expected:
                    delivery = (int(sys.argv[2]), int(sys.argv[3]))
                frame = sys.stdin.buffer.read(MAX_FRAME_BYTES + 1)
                fixed_identifier(frame)
                payload = frame.partition(b"---\n")[2]
            with (shared_delivery() if sys.argv[1] == 'hold-shared' else reserve(1)) as (ready,):
                require(ready(payload) == payload)
                _supervisor(frame, delivery)
        else:
            raise SystemExit(64)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit(24) from None
