"""Windows-only helpers for the fixed F02.2 supervisor loss fixture."""

import _winapi
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys

import process_tree as tree

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import f01_sandbox as sandbox

WAIT_TIMEOUT = 258
WAIT_OBJECT_0 = 0
WAIT_FAILED = 0xFFFFFFFF
ERROR_INVALID_HANDLE = 6
SYNCHRONIZE = 0x00100000


def check(ok: int) -> None:
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def wait(kernel, handle: int, *, stopped: bool) -> None:
    expected = WAIT_OBJECT_0 if stopped else WAIT_TIMEOUT
    result = kernel.WaitForSingleObject(handle, tree.TIMEOUT * 1000 if stopped else 0)
    if result == WAIT_FAILED and ctypes.get_last_error() == ERROR_INVALID_HANDLE:
        raise tree.ObservationLost
    if result != expected:
        raise RuntimeError("unexpected process state")


@contextmanager
def observe_handle(kernel, pid: int, *, query: bool = False):
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    rights = SYNCHRONIZE | (0x1000 if query else 0)
    handle = kernel.OpenProcess(rights, False, pid)
    check(handle)
    try:
        wait(kernel, handle, stopped=False)
        yield handle
    finally:
        check(kernel.CloseHandle(handle))


def require_member(kernel, job: int, handle: int) -> None:
    kernel.IsProcessInJob.argtypes = [
        wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL),
    ]
    member = wintypes.BOOL()
    check(kernel.IsProcessInJob(handle, job, ctypes.byref(member)))
    if not member.value:
        raise RuntimeError("process not associated with the expected job")


def supervise(abort: bool, supervised) -> None:
    job, kernel, _ = sandbox._windows_job()
    leader = Path(__file__).resolve().with_name("supervisor_loss.py")
    args = [sys.executable, "-I", "-S", str(leader), "leader"]
    try:
        # Keep the primary thread handle, which Popen would close. No child
        # inherits the controlling job handle, including during creation.
        process, thread, pid, _ = _winapi.CreateProcess(
            sys.executable, subprocess.list2cmdline(args), None, None, False,
            sandbox.CREATE_SUSPENDED, None, None, subprocess.STARTUPINFO(),
        )
        with ExitStack() as stack:
            stack.callback(kernel.CloseHandle, process)
            stack.callback(kernel.CloseHandle, thread)
            try:
                if abort:
                    if kernel.AssignProcessToJobObject(None, process):
                        raise RuntimeError("unexpected assignment to invalid job")
                    if ctypes.get_last_error() != ERROR_INVALID_HANDLE:
                        raise ctypes.WinError(ctypes.get_last_error())
                    return
                check(kernel.AssignProcessToJobObject(job, process))
                require_member(kernel, job, process)
                if sandbox._windows_job_active_processes(job, kernel) != 1:
                    raise RuntimeError("unexpected job before resume")
                if kernel.ResumeThread(thread) != 1:
                    raise RuntimeError("unexpected suspend count")
                with observe_handle(kernel, tree.wait_ready(), query=True) as worker:
                    require_member(kernel, job, worker)
                    if sandbox._windows_job_active_processes(job, kernel) != 2:
                        raise RuntimeError("missing member before supervisor loss")
                    supervised(pid)
            finally:
                # The normal loss test kills this interpreter without finally.
                # A failed assignment must also reap the still suspended leader.
                if kernel.WaitForSingleObject(process, 0) == WAIT_TIMEOUT:
                    check(kernel.TerminateProcess(process, 1))
                wait(kernel, process, stopped=True)
                sandbox._wait_for_empty_windows_job(job, kernel)
    finally:
        check(kernel.CloseHandle(job))


def observe(supervisor: subprocess.Popen, pids: tuple[int, int],
            wait_marker, stop_supervisor, lost: bool) -> None:
    # Only SYNCHRONIZE handles here. A second job handle would invalidate
    # the KILL_ON_JOB_CLOSE test when the supervisor is killed.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    with observe_handle(kernel, pids[0]) as leader, observe_handle(kernel, pids[1]) as worker:
        Path("observed").touch(exist_ok=False)
        wait_marker("release", supervisor)
        wait(kernel, leader, stopped=False)
        wait(kernel, worker, stopped=False)
        stop_supervisor(supervisor)
        wait(kernel, leader, stopped=True)
        try:
            wait(kernel, 0 if lost else worker, stopped=True)
        finally:
            if lost:
                # The test keeps a separate observation for emergency cleanup.
                wait(kernel, worker, stopped=True)
