"""Prova exterior da F02. Só a bateria Rust do projeto ou o controlo sintético."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import TYPE_CHECKING

FILE = Path(__file__).resolve()
ROOT = FILE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.cli_exit import exit_cli, report_error, write_complete
from tests.fixtures import echo_limits as limits, process_tree
from tests.fixtures.echo_limits import require

if TYPE_CHECKING:
    from tests.fixtures.echo_job import JobView

PYTHON = (sys.executable, "-I", "-S", "-B", "-X", "utf8", str(FILE))
CONTROL_SECONDS = 20
SUITE_SECONDS = 1200
VERIFIED = 43


def _control() -> None:
    # O neto conserva apenas o pipe de controlo. O processo intermédio
    # desaparece sem passar pelo wait ou pelo destrutor de Popen.
    held = subprocess.Popen([*PYTHON, "held"], stdin=0, stdout=subprocess.PIPE, close_fds=True)
    ready = limits.take_control(1, time.monotonic() + CONTROL_SECONDS, source=held.stdout)
    require(ready == b"R" and held.poll() is None)
    os._exit(0)


def _entry(role: str) -> int:
    deadline = time.monotonic() + CONTROL_SECONDS
    if role == "held":
        write_complete(sys.stdout.buffer, b"R")
        require(limits.take_control(1, deadline) == b"S")
        limits.require_end(deadline)
        return 0
    require(limits.take_control(1, deadline) == b"G")
    if role == "leader":
        _control()
    require(role == "rust" and Path.cwd().resolve() == ROOT)
    limits.require_end(deadline)
    from scripts import run_ci_rust

    # Mesmo executor, verificação por nome e limites de log do CI.
    os.environ.update(CARGO_NET_OFFLINE="true", RUSTUP_AUTO_INSTALL="0")
    return VERIFIED if run_ci_rust.main([]) == 0 else 1


def _linux_start() -> None:
    from scripts.run_ci_rust import _linux_ci_identity_supported

    require(sys.platform == "linux" and _linux_ci_identity_supported())
    require(len(os.listdir("/proc/self/task")) == 1)
    process_tree.require_no_children()
    process_tree.become_subreaper()
    current = ctypes.c_int()
    get_child_subreaper = 37
    require(ctypes.CDLL(None).prctl(get_child_subreaper, ctypes.byref(current), 0, 0, 0) == 0)
    require(current.value == 1)


def _linux_release() -> None:
    deadline = time.monotonic() + CONTROL_SECONDS
    while True:
        pid, status = os.waitpid(-1, os.WNOHANG)
        if pid:
            require(pid > 1 and os.waitstatus_to_exitcode(status) == 0)
            return
        limits.remaining(deadline)
        time.sleep(0.01)


@contextmanager
def _windows_job() -> Iterator[JobView]:
    from tests.fixtures.echo_job import JobView, _api

    kernel = _api()
    handle = kernel.CreateJobObjectW(None, None)
    require(handle)
    try:
        require(not os.get_handle_inheritable(handle))
        yield JobView(kernel, handle)
    finally:
        require(kernel.CloseHandle(handle))


def _counts(view: JobView) -> tuple[int, int]:
    from scripts import process_limits

    # Sem terminação automática, limite de concorrência ou autorização de
    # saída do Job exterior. Conferir os contadores antes de fechar o handle.
    require(process_limits.BASIC.unpack_from(view.limits())[2] == 0)
    _, total, active = view.usage()
    return total, active


def _attach(view: JobView, child: subprocess.Popen) -> None:
    require(view.kernel.AssignProcessToJobObject(view.job, int(child._handle)))
    require(_counts(view) == (1, 1))


def _wait_empty(view: JobView, seconds: int) -> None:
    deadline = time.monotonic() + seconds
    while _counts(view)[1]:
        limits.remaining(deadline)
        time.sleep(0.01)


def _emergency(view: JobView | None) -> None:
    # Apenas no erro e só para os descendentes desta execução exclusiva.
    # Uma limpeza de recurso nunca transforma a prova falhada em aprovação.
    if view is None:
        process_tree.reap_after_failure()
        return
    try:
        _wait_empty(view, CONTROL_SECONDS)
    except limits.ObservationError:
        from ctypes import wintypes

        terminate = view.kernel.TerminateJobObject
        terminate.argtypes = [wintypes.HANDLE, wintypes.UINT]
        require(terminate(view.job, 1))
        _wait_empty(view, CONTROL_SECONDS)


def _finish_control(view: JobView | None, child: subprocess.Popen) -> None:
    if view is None:
        require(os.waitpid(-1, os.WNOHANG) == (0, 0))
    else:
        require(_counts(view) == (2, 1))
    write_complete(child.stdin, b"S")
    child.stdin.close()
    if view is None:
        _linux_release()
    else:
        _wait_empty(view, CONTROL_SECONDS)
        require(_counts(view) == (2, 0))


def _run(view: JobView | None, *, control: bool) -> str:
    role = "leader" if control else "rust"
    with subprocess.Popen([*PYTHON, role], stdin=subprocess.PIPE, close_fds=True) as child:
        try:
            if view is not None:
                _attach(view, child)
            write_complete(child.stdin, b"G")
            if not control:
                child.stdin.close()
            code = child.wait(timeout=CONTROL_SECONDS if control else SUITE_SECONDS)
            require(code == (0 if control else VERIFIED))
            if control:
                _finish_control(view, child)
            if view is None:
                process_tree.require_no_children()
                return "waitpid=ECHILD"
            total, active = _counts(view)
            require(active == 0 and total >= 2)
            return f"total={total} ativos=0"
        except BaseException:
            try:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=CONTROL_SECONDS)
            finally:
                try:
                    child.stdin.close()
                finally:
                    _emergency(view)
            raise


def _observe(*, control: bool) -> str:
    if sys.platform == "win32":
        with _windows_job() as view:
            return _run(view, control=control)
    _linux_start()
    return _run(None, control=control)


def main() -> int:
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(sys.platform in ("win32", "linux"))
    if len(sys.argv) != 2:
        return 64
    role = sys.argv[1]
    if role in ("leader", "held", "rust"):
        return _entry(role)
    if role not in ("control", "verify"):
        return 64
    require(role == "control" or Path.cwd().resolve() == ROOT)
    control = _observe(control=True)
    write_complete(sys.stdout, f"F02 controlo vivo=1 {control}\n")
    if role == "verify":
        result = _observe(control=False)
        write_complete(sys.stdout, f"F02 bateria Rust {result}\n")
    return 0


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        exit_cli(report_error("F02 sem confirmação da bateria e da saída da árvore.", 1))
