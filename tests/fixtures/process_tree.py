"""Fixed synthetic processes only. No user-supplied command or process identifier."""

import ctypes
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

SCRIPT = str(Path(__file__).resolve())
TIMEOUT = 10


def child(role: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-I", "-S", SCRIPT, role],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def leader() -> None:
    # The observer establishes ownership before allowing any descendant to start.
    if sys.stdin.buffer.read(1) != b"1":
        raise RuntimeError("missing start signal")
    worker = child("worker")
    # Simulate the abrupt loss of the owner, bypassing normal Python cleanup.
    os._exit(37 if worker.pid else 38)


def worker() -> None:
    if sys.platform == "linux":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with Path("worker.pid").open("x", encoding="ascii") as output:
        output.write(str(os.getpid()))
    Path("ready").touch(exist_ok=False)
    # Deliberately survive EOF. Bound lifetime even if the outer test dies.
    time.sleep(30)


def wait_ready() -> int:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        if Path("ready").exists():
            pid = int(Path("worker.pid").read_text(encoding="ascii"))
            if pid <= 1:
                raise RuntimeError("invalid worker identity")
            return pid
        time.sleep(0.01)
    raise TimeoutError("worker not ready")


def linux_observer() -> None:
    # Confine subreaper status to this disposable interpreter, never the CI runner.
    pr_set_child_subreaper = 36
    if ctypes.CDLL(None).prctl(pr_set_child_subreaper, 1, 0, 0, 0) != 0:
        raise RuntimeError("subreaper unavailable")
    owner = child("leader")
    try:
        owner.stdin.write(b"1")
        owner.stdin.close()
        if owner.wait(timeout=TIMEOUT) != 37:
            raise RuntimeError("unexpected owner exit")
        pid = wait_ready()
        # Only signal a live child adopted by this observer. It cannot be reused
        # while unreaped. The pidfd also binds both signals to the same process.
        if os.waitpid(pid, os.WNOHANG) != (0, 0):
            raise RuntimeError("worker did not survive owner")
        descriptor = os.pidfd_open(pid)
        try:
            signal.pidfd_send_signal(descriptor, signal.SIGTERM)
            time.sleep(0.05)
            if os.waitpid(pid, os.WNOHANG) != (0, 0):
                raise RuntimeError("expected worker to ignore TERM")
            signal.pidfd_send_signal(descriptor, signal.SIGKILL)
            deadline = time.monotonic() + TIMEOUT
            while time.monotonic() < deadline:
                ended, status = os.waitpid(pid, os.WNOHANG)
                if ended:
                    if ended != pid or os.waitstatus_to_exitcode(status) != -signal.SIGKILL:
                        raise RuntimeError("wrong exit status")
                    try:
                        os.waitpid(-1, os.WNOHANG)
                    except ChildProcessError:
                        return
                    raise RuntimeError("unexpected remaining child")
                time.sleep(0.01)
            raise TimeoutError("worker still active")
        finally:
            os.close(descriptor)
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=TIMEOUT)


if __name__ == "__main__":
    if sys.argv[1:] == ["leader"]:
        leader()
    elif sys.argv[1:] == ["worker"]:
        worker()
    elif sys.argv[1:] == ["linux-observer"] and sys.platform == "linux":
        linux_observer()
    else:
        raise SystemExit(2)
