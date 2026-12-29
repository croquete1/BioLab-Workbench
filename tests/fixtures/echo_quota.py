"""Contraprova da quota de memória sem tocar nas páginas nem aceitar entregas."""
from contextlib import contextmanager, ExitStack
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_limits as limits, process_tree
from tests.fixtures.echo_limits import require

# Um pedido isolado tem de caber. Dois excedem a memória da entrega.
AMOUNT = limits.SHARE_BYTES + 4096


@contextmanager
def _reserve():
    if sys.platform == "linux":
        import mmap
        with mmap.mmap(-1, AMOUNT):
            yield
    else:
        from tests.fixtures.echo_job import ACTIVE

        limits.verify_windows_limits(ACTIVE)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]
        kernel.VirtualAlloc.restype = ctypes.c_void_p
        kernel.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32]
        address = kernel.VirtualAlloc(None, AMOUNT, 0x3000, 0x04)
        require(address)
        try:
            yield
        finally:
            require(kernel.VirtualFree(address, 0, 0x8000))


@contextmanager
def _process(role: str, deadline: float, family=None):
    require(role in ("group", "member"))
    with subprocess.Popen(
        [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), role],
        env={k: os.environ[k] for k in ("WINDIR", "SystemRoot") if k in os.environ},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, close_fds=True,
    ) as child:
        try:
            if family is not None:
                family.attach(child)
            child.stdin.write(b"P")
            child.stdin.flush()
            require(limits.take_control(1, deadline, source=child.stdout) == b"R")
            require(child.poll() is None)
            yield child
            child.stdin.close()
            require(child.wait(timeout=limits.remaining(deadline)) == 0)
            require(child.stdout.read(1) == b"")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)


def _hold(deadline: float) -> None:
    require(sys.stdout.buffer.write(b"R") == 1)
    sys.stdout.buffer.flush()
    limits.require_end(deadline)


def _member(deadline: float) -> None:
    if sys.platform == "linux":
        from tests.fixtures.echo_family_linux import _reduce
        import resource

        _reduce(resource.RLIMIT_AS, limits.SHARE_BYTES)
        limits.refuse_linux_memory(limits.SHARE_BYTES)
        _hold(deadline)
    else:
        with _reserve():
            _hold(deadline)


def _group(deadline: float) -> None:
    if sys.platform == "linux":
        from tests.fixtures.echo_family_linux import _reduce
        import resource

        _reduce(resource.RLIMIT_AS, limits.MEMORY_BYTES)
    with _reserve():
        pass
    with _process("member", deadline) as child:
        if sys.platform == "linux":
            _reduce(resource.RLIMIT_AS, limits.SHARE_BYTES)
            require(resource.prlimit(child.pid, resource.RLIMIT_AS) == (limits.SHARE_BYTES,) * 2)
            limits.refuse_linux_memory(limits.SHARE_BYTES)
        else:
            from tests.fixtures.echo_job import ACTIVE

            limits.refuse_windows_memory(ACTIVE, amount=AMOUNT)
        require(child.poll() is None)
        _hold(deadline)
    if sys.platform == "win32":
        # Depois de libertar o outro compromisso, o primeiro volta a caber.
        with _reserve():
            pass


def _prove(deadline: float) -> None:
    with ExitStack() as stack:
        family = None
        if sys.platform == "linux":
            require(os.geteuid() and len(os.listdir("/proc/self/task")) == 1)
            process_tree.require_no_children()
            process_tree.become_subreaper()
        else:
            from tests.fixtures.echo_job import observe_family

            family = stack.enter_context(observe_family())
        try:
            with _process("group", deadline, family) as group:
                if family is not None:
                    require(family._account() == (2, 2))
                else:
                    from tests.fixtures.echo_family_linux import _members
                    import resource

                    worker, = _members(group.pid)
                    for pid in (group.pid, worker):
                        require(resource.prlimit(pid, resource.RLIMIT_AS) == (limits.SHARE_BYTES,) * 2)
        finally:
            if family is None and sys.exc_info()[0] is not None:
                process_tree.reap_after_failure()
        if family is None:
            process_tree.require_no_children()
        else:
            family.await_cleanup()
            require(family._account() == (2, 0))
            # Uma reserva recusada também pode subir o pico do Job. Esta
            # contraprova nunca pode emitir um recibo de entrega.
            family.check_limits(final=False)


if __name__ == "__main__":
    try:
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        require(sys.platform in ("win32", "linux"))
        expiry = time.monotonic() + limits.DEADLINE
        if sys.argv[1:] == ["prove"]:
            _prove(expiry)
        elif sys.argv[1:] in (["group"], ["member"]):
            require(limits.take_control(1, expiry) == b"P")
            (_group if sys.argv[1] == "group" else _member)(expiry)
        else:
            raise SystemExit(64)
        limits.remaining(expiry)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit(24) from None
