"""Prova descartável da F02. Contrato fixo em dois pipes, sem argumentos de execução."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.local_input import read_regular_file
from tests.fixtures import echo_frame, echo_limits as limits, process_tree
from tests.fixtures.echo_limits import read_control

MAX_FRAME = echo_frame.MAX_FRAME_BYTES
MODES = {"confined", "shared", "deliver", "echo", "reject", "overflow", "exit-nonzero", "timeout", "lost", "cancel"}
DEADLINE = limits.DEADLINE
TIMED_OUT = 20
INCOMPLETE = 21
EXCEEDED = 22
FAILED = 23
REFUSED = 24
CANCELLED = 25
PREFIX = b"contract\t1\n"
BUNDLE = (
    "adapter-process.py", "echo_frame.py", "echo_limits.py", "echo_linux.py",
    "echo_loss.py", "echo_probe.py", "echo_profile.py", "echo_storage.py", "echo_windows.py",
    "extent_linux.py", "extent_windows.py", "observe_slots.py", "process_tree.py",
)


def fixture_descriptor() -> bytes:
    """Conferir as fontes próprias em LF. Não atesta o Python nem o SO."""
    digest = hashlib.sha256()
    for name in BUNDLE:
        contents = read_regular_file(Path(__file__).with_name(name), 64 * 1024).replace(b"\r\n", b"\n")
        limits.require(bool(contents) and b"\r" not in contents)
        digest.update(f"{name}\t{len(contents)}\n".encode("ascii"))
        digest.update(contents)
    return (
        f"adapter_id\tfixture-adapter\nadapter_version\t1.2.3\nbackend\tcpu\n"
        f"cpu_threads\t1\nmemory_mib\t{limits.MEMORY_BYTES // (1024 * 1024)}\n"
        f"vram_mib\t0\ndisk_mib\t1\ntimeout_s\t{DEADLINE}\nnetwork\tnone\n"
        f"artifact_sha256\t{digest.hexdigest()}\n"
    ).encode("ascii")


def require_descriptor() -> None:
    raw = read_regular_file(Path(__file__).with_name("adapter-bounded-v1.tsv"), 4096)
    limits.require(raw.replace(b"\r\n", b"\n") == fixture_descriptor())


def transfer(child: subprocess.Popen, frame: bytes, ready: threading.Event,
             cancelling: bool, deadline: float, delivery: bool = False) -> bytes | None:
    # Este diálogo fixo serve uma só mensagem. O filho não escreve o eco
    # antes de ler o pedido completo e EOF.
    control = limits.RELEASE
    if sys.platform == "linux":
        control += os.getpid().to_bytes(4, "big")
    limits.remaining(deadline)
    limits.require(child.stdin.write(control) == len(control))
    child.stdin.flush()
    limits.require(child.stdout.read(1) == limits.PROOF)
    if sys.platform == "linux":
        from tests.fixtures.echo_linux import verify_worker
        verify_worker(child)
    limits.remaining(deadline)
    ready.set()
    if delivery:
        limits.require(sys.platform == "linux" and len(frame) > 128)
        limits.require(child.stdin.write(frame[:128]) == 128)
        child.stdin.flush()
        limits.require(child.poll() is None)
        proceed = limits.confirm_delivery(frame, deadline)
        limits.require(child.poll() is None)
        if not proceed:
            return None
        frame = frame[128:]
    limits.require(child.stdin.write(frame) == len(frame))
    child.stdin.close()
    if cancelling:
        return child.stdout.read(4 + len(PREFIX))
    return child.stdout.read(MAX_FRAME + 1)


def cancel_pending(child: subprocess.Popen, partial: bytes, deadline: float) -> None:
    """Um só canal de controlo por pedido. EOF, por si só, nunca confirma."""
    identifier = partial[:4]
    limits.require(len(identifier) == 4 and any(identifier) and partial[4:] == PREFIX)
    limits.require(child.poll() is None)
    limits.require(read_control(1) is None)
    limits.require(sys.stderr.buffer.write(b"R" + identifier) == 5)
    sys.stderr.buffer.flush()
    expected = b"C" + identifier
    received = bytearray()
    while True:
        limits.require(time.monotonic() < deadline and child.poll() is None)
        part = read_control(len(expected) + 1 - len(received))
        if part is None:
            time.sleep(0.01)
            continue
        if not part:
            break
        received.extend(part)
        limits.require(expected.startswith(received))
    limits.require(received == expected and child.poll() is None)
    child.kill()
    # TerminateProcess no Popen de Windows usa 1. Em Linux exigimos SIGKILL.
    expected_exit = 1 if sys.platform == "win32" else -9
    limits.require(child.wait(timeout=3) == expected_exit)


def observe(child: subprocess.Popen, mode: str, frame: bytes,
            deadline: float) -> tuple[int, bytes]:
    ready = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as pipe:
        with limits.observe_process(child):
            result = pipe.submit(transfer, child, frame, ready, mode == "cancel", deadline, mode == "deliver")
            while not ready.wait(0.01):
                limits.require(time.monotonic() < deadline)
                if result.done():
                    result.result()
                    limits.require(ready.is_set())
                    break
            limits.require(time.monotonic() < deadline)
            if mode == "timeout":
                deadline = min(deadline, time.monotonic() + 0.1)
            try:
                reply = result.result(timeout=max(0.0, deadline - time.monotonic()))
                if reply is None:
                    limits.require(mode == "deliver" and child.poll() is None)
                    child.kill()
                    limits.require(child.wait(timeout=3) == -9 and child.stdout.read(1) == b"")
                    return CANCELLED, b""
                if mode == "cancel":
                    cancel_pending(child, reply, deadline)
                    return CANCELLED, b""
                if len(reply) > MAX_FRAME:
                    return EXCEEDED, b""
                code = child.wait(timeout=max(0.0, deadline - time.monotonic()))
            except (TimeoutError, subprocess.TimeoutExpired):
                return TIMED_OUT, b""
            if code != 0:
                return FAILED, b""
            limits.require(bool(reply))
    # Mesmo com um eco completo, nunca devolver a resposta se faltar a prova.
    if mode == "lost":
        return INCOMPLETE, b""
    limits.require(time.monotonic() < deadline)
    return 0, reply


def _confined(frame: bytes, deadline: float, *, mode: str) -> tuple[int, bytes]:
    from tests.fixtures.echo_storage import reserve, shared_delivery
    # Nunca aplicar limites permanentes ao intérprete do runner.
    limits.require(__name__ == "__main__")
    try:
        fields = echo_frame.parse_request(frame, attempt=True)
    except ValueError:
        return FAILED, b""
    payload = frame.partition(b"---\n")[2]
    expected = echo_frame.response(*fields, payload, "echo")
    delivery = mode == "deliver"
    if delivery:
        echo_frame.fixed_identifier(frame)
    with (reserve(1) if mode == "confined" else shared_delivery()) as (transfer_bytes,):
        limits.require(time.monotonic() < deadline)
        if sys.platform == "win32":
            from tests.fixtures.echo_windows import roundtrip
            observed = roundtrip(frame, deadline, delivery=delivery)
            if observed is None:
                limits.require(delivery)
                return CANCELLED, b""
            limits.require(observed == frame)
        else:
            limits.require(sys.platform == "linux")
            code, observed = _python_worker("deliver" if delivery else "echo", frame, deadline)
            if code != 0:
                return code, b""
            limits.require(observed == expected)
        limits.require(time.monotonic() < deadline)
        contents = transfer_bytes(observed.partition(b"---\n")[2])
        limits.require(contents == payload)
    limits.require(time.monotonic() < deadline)
    return 0, echo_frame.response(*fields, contents, "echo")


def supervise(mode: str, frame: bytes, deadline: float) -> tuple[int, bytes]:
    limits.require(mode in MODES and 0 < len(frame) <= MAX_FRAME)
    limits.remaining(deadline)
    require_descriptor()
    limits.remaining(deadline)
    if mode in ("confined", "shared", "deliver"):
        code, reply = _confined(frame, deadline, mode=mode)
        limits.remaining(deadline)
        return code, reply
    return _python_worker(mode, frame, deadline)


def _python_worker(mode: str, frame: bytes, deadline: float) -> tuple[int, bytes]:
    if sys.platform == "linux":
        process_tree.become_subreaper()
    fixture = Path(__file__).resolve().with_name("adapter-process.py")
    action = "echo" if mode in ("lost", "deliver") else mode
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    limits.remaining(deadline)
    with subprocess.Popen([sys.executable, "-I", "-S", "-B", str(fixture), "limited-" + action],
                          env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, close_fds=True) as child:
        try:
            return observe(child, mode, frame, deadline)
        finally:
            # Inclui falhas na associação anterior ao primeiro byte de controlo.
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)


def receive(mode: str, deadline: float) -> bytes:
    # Não adiantar a leitura do comando de paragem no buffer de stdin.
    if mode in ("cancel", "deliver"):
        size = int.from_bytes(limits.take_control(4, deadline), "big")
        limits.require(0 < size <= MAX_FRAME)
        return limits.take_control(size, deadline)
    data = bytearray()
    while len(data) <= MAX_FRAME:
        limits.remaining(deadline)
        chunk = read_control(MAX_FRAME + 1 - len(data))
        if chunk is None:
            time.sleep(0.01)
            continue
        if not chunk:
            break
        data.extend(chunk)
    return bytes(data)


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        return 64
    try:
        mode = sys.argv[1]
        # Um só orçamento para ler, conferir, reservar, arrancar e receber.
        deadline = time.monotonic() + DEADLINE
        frame = receive(mode, deadline)
        if not 0 < len(frame) <= MAX_FRAME:
            return 2
        code, reply = supervise(mode, frame, deadline)
        if code == 0:
            limits.remaining(deadline)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
        return REFUSED
    if code == 0:
        limits.require(sys.stdout.buffer.write(reply) == len(reply))
        sys.stdout.buffer.flush()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
