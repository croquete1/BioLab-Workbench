"""Fixed F02.2 test tree. No command, executable or PID supplied by the caller."""

from contextlib import contextmanager, ExitStack
import errno
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

# -I -S omits even the directory of this fixture. Import only the checked-in helpers.
SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parent))
import process_tree as tree


def command(role: str) -> list[str]:
    return [sys.executable, "-I", "-S", str(SCRIPT), role]


def wait_marker(name: str, supervisor: subprocess.Popen, timeout: float = tree.TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if supervisor.poll() is not None:
            raise RuntimeError("supervisor exited before the test")
        if Path(name).exists():
            return
        time.sleep(0.01)
    raise TimeoutError("missing test marker")


def held_leader() -> None:
    if sys.platform == "linux" and sys.stdin.buffer.read(1) != b"1":
        raise SystemExit(43)
    Path("entered").touch(exist_ok=False)
    worker = tree.child("worker")
    # Both processes must still be alive when the supervisor is killed.
    worker.stdin.close()
    worker.wait(timeout=35)
    raise RuntimeError("worker expired without supervision")


def supervised(pid: int) -> None:
    with Path("leader.pid").open("x", encoding="ascii") as output:
        output.write(str(pid))
    Path("supervised").touch(exist_ok=False)
    time.sleep(25)
    raise TimeoutError("supervisor was not stopped")


def linux_supervisor(abort: bool) -> None:
    tree.become_subreaper()
    leader = subprocess.Popen(command("leader"), stdin=subprocess.PIPE)
    try:
        if not abort:
            leader.stdin.write(b"1")
        leader.stdin.close()
        if abort:
            if leader.wait(timeout=tree.TIMEOUT) != 43:
                raise RuntimeError("leader did not stop at the start gate")
            tree.require_no_children()
            return
        tree.wait_ready()
        if leader.poll() is not None:
            raise RuntimeError("leader unavailable")
        supervised(leader.pid)
    finally:
        if leader.poll() is None:
            leader.kill()
            leader.wait(timeout=tree.TIMEOUT)


def stop_supervisor(supervisor: subprocess.Popen) -> None:
    if supervisor.poll() is not None:
        raise RuntimeError("supervisor already gone")
    supervisor.kill()
    expected = -signal.SIGKILL if sys.platform == "linux" else 1
    if supervisor.wait(timeout=tree.TIMEOUT) != expected:
        raise RuntimeError("unexpected supervisor exit")


@contextmanager
def linux_handles(pids: tuple[int, int], lost: bool):
    import select

    with ExitStack() as stack:
        descriptors = []
        exits = select.poll()
        for pid in pids:
            descriptor = os.pidfd_open(pid)
            stack.callback(os.close, descriptor)
            exits.register(descriptor, select.POLLIN)
            descriptors.append(descriptor)
            # Before adoption neither process belongs to the outer guard.
            try:
                os.waitid(os.P_PIDFD, descriptor, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            except ChildProcessError:
                continue
            raise RuntimeError("premature adoption")
        def require_live() -> None:
            if exits.poll(0):
                raise RuntimeError("tree lost a process before supervisor loss")

        require_live()
        yield require_live
        # Reaping the adopted leader makes the worker a direct child in turn.
        tree.kill_and_reap(pids[0], descriptors[0], ignores_term=False)
        worker = descriptors[1]
        if lost:
            # Invalidate the observation descriptor before waitid. The emergency
            # path still owns the child, but cannot issue a success receipt.
            worker = os.dup(worker)
            os.close(worker)
        try:
            tree.kill_and_reap(pids[1], worker, ignores_term=True)
        except OSError as error:
            if error.errno == errno.EBADF:
                raise tree.ObservationLost from error
            raise
        tree.require_no_children()


def reap_after_failure() -> None:
    # Only this single-threaded disposable guard's own children. No success
    # receipt is possible on this path, even if emergency cleanup succeeds.
    deadline = time.monotonic() + tree.TIMEOUT
    while time.monotonic() < deadline:
        children = Path("/proc/thread-self/children").read_text(encoding="ascii").split()
        if not children:
            tree.require_no_children()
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


def wait_for_stop(supervisor: subprocess.Popen, *, timeout: bool) -> None:
    Path("observed").touch(exist_ok=False)
    if not timeout:
        wait_marker("release", supervisor)
        return
    try:
        wait_marker("release", supervisor, timeout=0.25)
    except TimeoutError:
        return
    raise RuntimeError("unexpected external stop in timeout test")


def guard(mode: str) -> None:
    if sys.platform == "linux":
        tree.become_subreaper()
    role = "abort" if mode == "capture-failure" else "supervisor"
    supervisor = subprocess.Popen(command(role), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL)
    try:
        if role == "abort":
            if supervisor.wait(timeout=tree.TIMEOUT) or Path("entered").exists():
                raise RuntimeError("capture failure did not prevent entry")
            if sys.platform == "linux":
                tree.require_no_children()
            print("stopped-before-entry-v1")
            return
        wait_marker("supervised", supervisor)
        pids = (int(Path("leader.pid").read_text(encoding="ascii")), tree.wait_ready())
        if min(pids) <= 1 or len(set(pids)) != 2 or supervisor.pid in pids:
            raise RuntimeError("invalid test identities")
        lost = mode == "observation-failure"
        handles = linux_handles if sys.platform == "linux" else windows.handles
        expired = mode == "timeout"
        with handles(pids, lost) as require_live:
            wait_for_stop(supervisor, timeout=expired)
            require_live()
            stop_supervisor(supervisor)
        sys.stdout.buffer.write(b"timeout-empty-v1\n" if expired else b"empty-v1\n")
    finally:
        if supervisor.poll() is None:
            stop_supervisor(supervisor)
        if sys.platform == "linux" and sys.exc_info()[0] is not None:
            reap_after_failure()


if __name__ == "__main__":
    if sys.platform == "win32":
        import windows_supervision as windows
    elif sys.platform != "linux":
        raise SystemExit(2)
    if sys.argv[1:] == ["leader"]:
        held_leader()
    elif sys.argv[1:] in (["supervisor"], ["abort"]):
        if sys.platform == "win32":
            windows.supervise(sys.argv[1] == "abort", supervised)
        else:
            linux_supervisor(sys.argv[1] == "abort")
    elif sys.argv[1:] in (["observe"], ["timeout"], ["capture-failure"], ["observation-failure"]):
        try:
            guard(sys.argv[1])
        except tree.ObservationLost:
            raise SystemExit(3) from None
    else:
        raise SystemExit(2)
