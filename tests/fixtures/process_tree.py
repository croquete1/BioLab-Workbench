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


class ObservationLost(RuntimeError):
    """The observer no longer has a usable process handle."""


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


def read_pid(marker: Path) -> int:
    with marker.open("rb") as stream:
        raw = stream.read(11)
    if not raw.isdigit() or len(raw) > 10 or raw.startswith(b"0") or not 1 < int(raw) < 2**31:
        raise RuntimeError("invalid test identity")
    return int(raw)


def wait_ready(directory: Path = Path(".")) -> int:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        if (directory / "ready").exists():
            return read_pid(directory / "worker.pid")
        time.sleep(0.01)
    raise TimeoutError("worker not ready")


def become_subreaper() -> None:
    # Confine subreaper status to this disposable interpreter, never the test runner.
    pr_set_child_subreaper = 36
    if ctypes.CDLL(None).prctl(pr_set_child_subreaper, 1, 0, 0, 0) != 0:
        raise RuntimeError("subreaper unavailable")


def require_no_children() -> None:
    try:
        os.waitpid(-1, os.WNOHANG)
    except ChildProcessError:
        return
    raise RuntimeError("unexpected remaining child")


def kill_and_reap(pid: int, descriptor: int, *, ignores_term: bool) -> None:
    # Both the descriptor and the child relationship must still identify this
    # process. Never send a signal using a numeric PID read from a marker.
    flags = os.WEXITED | os.WNOHANG | os.WNOWAIT
    if os.waitid(os.P_PIDFD, descriptor, flags) is not None:
        raise RuntimeError("child did not survive its parent")
    if ignores_term:
        signal.pidfd_send_signal(descriptor, signal.SIGTERM)
        time.sleep(0.05)
        if os.waitid(os.P_PIDFD, descriptor, flags) is not None:
            raise RuntimeError("expected worker to ignore TERM")
    signal.pidfd_send_signal(descriptor, signal.SIGKILL)
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        ended, status = os.waitpid(pid, os.WNOHANG)
        if ended:
            if ended != pid or os.waitstatus_to_exitcode(status) != -signal.SIGKILL:
                raise RuntimeError("wrong exit status")
            return
        time.sleep(0.01)
    raise TimeoutError("child still active")


def reap_after_failure() -> None:
    # Only this single-threaded disposable guard's own children. No success
    # receipt is possible here, even if emergency cleanup succeeds.
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        children = Path("/proc/thread-self/children").read_text(encoding="ascii").split()
        if not children:
            require_no_children()
            return
        for pid in map(int, children):
            if os.waitpid(pid, os.WNOHANG) != (0, 0):
                continue
            descriptor = os.pidfd_open(pid)
            try:
                if os.waitid(os.P_PIDFD, descriptor, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
                    signal.pidfd_send_signal(descriptor, signal.SIGKILL)
            finally:
                os.close(descriptor)
        time.sleep(0.01)
    raise TimeoutError("emergency cleanup incomplete")


def linux_observer() -> None:
    become_subreaper()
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
            kill_and_reap(pid, descriptor, ignores_term=True)
            require_no_children()
        finally:
            os.close(descriptor)
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=TIMEOUT)
        if sys.exc_info()[0] is not None:
            reap_after_failure()


if __name__ == "__main__":
    if sys.argv[1:] == ["leader"]:
        leader()
    elif sys.argv[1:] == ["worker"]:
        worker()
    elif sys.argv[1:] == ["linux-observer"] and sys.platform == "linux":
        linux_observer()
    else:
        raise SystemExit(2)
