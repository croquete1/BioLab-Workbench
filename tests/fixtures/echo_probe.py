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
from tests.fixtures import echo_limits as limits, process_tree

MAX_FRAME = 1024 + 65536
MODES = {"echo", "reject", "overflow", "exit-nonzero", "timeout", "lost"}
DEADLINE = 10
TIMED_OUT = 20
INCOMPLETE = 21
EXCEEDED = 22
FAILED = 23
REFUSED = 24
BUNDLE = ("adapter-process.py", "echo_limits.py", "echo_probe.py")


def fixture_descriptor() -> bytes:
    """Conferir as três fontes próprias em LF. Não atesta o Python nem o SO."""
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


def transfer(child: subprocess.Popen, frame: bytes, ready: threading.Event) -> bytes:
    # Este diálogo fixo serve uma só mensagem. O filho não escreve o eco
    # antes de ler o pedido completo e EOF.
    child.stdin.write(limits.RELEASE)
    child.stdin.flush()
    limits.require(child.stdout.read(1) == limits.PROOF)
    ready.set()
    child.stdin.write(frame)
    child.stdin.close()
    return child.stdout.read(MAX_FRAME + 1)


def observe(child: subprocess.Popen, mode: str, frame: bytes) -> tuple[int, bytes]:
    deadline = time.monotonic() + DEADLINE
    ready = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as pipe:
        with limits.observe_process(child):
            result = pipe.submit(transfer, child, frame, ready)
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
    return 0, reply


def supervise(mode: str, frame: bytes) -> tuple[int, bytes]:
    limits.require(mode in MODES and 0 < len(frame) <= MAX_FRAME)
    require_descriptor()
    if sys.platform == "linux":
        process_tree.become_subreaper()
    fixture = Path(__file__).resolve().with_name("adapter-process.py")
    action = "echo" if mode == "lost" else mode
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    with subprocess.Popen([sys.executable, "-I", "-S", "-B", str(fixture), "limited-" + action],
                          env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, close_fds=True) as child:
        try:
            return observe(child, mode, frame)
        finally:
            # Inclui falhas na associação anterior ao primeiro byte de controlo.
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        return 64
    frame = sys.stdin.buffer.read(MAX_FRAME + 1)
    if not 0 < len(frame) <= MAX_FRAME:
        return 2
    try:
        code, reply = supervise(sys.argv[1], frame)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
        return REFUSED
    if code == 0:
        limits.require(sys.stdout.buffer.write(reply) == len(reply))
        sys.stdout.buffer.flush()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
