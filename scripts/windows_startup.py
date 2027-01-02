"""Arranque Win64 exclusivo da conferência local de quota."""
from contextlib import ExitStack
import ctypes as c
from pathlib import Path
import subprocess
import sys
import time

from . import process_limits as limits
from .windows_volume import _require

HANDLE, DWORD, SIZE = c.c_void_p, c.c_uint32, c.c_size_t
JOB_LIST = 0x2000D
CREATE_SUSPENDED = 4
CREATE_NO_WINDOW = 0x08000000
EXTENDED_STARTUPINFO_PRESENT = 0x80000
CREATE_UNICODE_ENVIRONMENT = 0x400


class _Startup(c.Structure):
    # STARTUPINFOW de 104 bytes, sem canais, desktop ou título personalizados.
    _fields_ = [("cb", DWORD), ("unused", c.c_byte * 100), ("attributes", HANDLE)]


class _Process(c.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


def launch(action: str) -> None:
    from .quota_startup import ACTIONS
    _require(sys.platform == "win32" and c.sizeof(HANDLE) == 8 and type(action) is str and action in ACTIONS)
    kernel = c.WinDLL("kernel32", use_last_error=True)

    def api(name, result, *args):
        method = getattr(kernel, name)
        method.restype, method.argtypes = result, args
        return method

    close = api("CloseHandle", c.c_int, HANDLE)
    init = api("InitializeProcThreadAttributeList", c.c_int, HANDLE, DWORD, DWORD, c.POINTER(SIZE))
    update = api("UpdateProcThreadAttribute", c.c_int, HANDLE, DWORD, SIZE, HANDLE, SIZE, HANDLE, HANDLE)
    destroy = api("DeleteProcThreadAttributeList", None, HANDLE)
    create = api("CreateProcessW", c.c_int, c.c_wchar_p, c.c_wchar_p, HANDLE, HANDLE, c.c_int,
                 DWORD, HANDLE, c.c_wchar_p, c.POINTER(_Startup), c.POINTER(_Process))
    configure = api("SetInformationJobObject", c.c_int, HANDLE, c.c_int, HANDLE, DWORD)
    member = api("IsProcessInJob", c.c_int, HANDLE, HANDLE, c.POINTER(c.c_int))
    resume = api("ResumeThread", DWORD, HANDLE)
    wait = api("WaitForSingleObject", DWORD, HANDLE, DWORD)
    status = api("GetExitCodeProcess", c.c_int, HANDLE, c.POINTER(DWORD))
    stop = api("TerminateJobObject", c.c_int, HANDLE, DWORD)
    deadline = time.monotonic() + 15
    with ExitStack() as stack:
        job = HANDLE(api("CreateJobObjectW", HANDLE, HANDLE, HANDLE)(None, None))
        _require(job.value)
        stack.callback(close, job)
        basic = limits.BASIC.pack(900_000_000, 0, 0x220a, 0, 0, 1, 0, 0, 0)
        raw = basic + bytes(limits.IO_COUNTERS.size) + limits.MEMORY.pack(0, 512 << 20, 0, 0)
        for kind, data in ((limits.JOB_EXTENDED, raw), (limits.JOB_CPU_RATE, limits.CPU_RATE.pack(5, 2500))):
            _require(configure(job, kind, data, len(data)))
        size = SIZE()
        _require(not init(None, 1, 0, c.byref(size)) and c.get_last_error() == 122
                 and 0 < size.value <= 65536)
        attributes = c.create_string_buffer(size.value)
        _require(init(attributes, 1, 0, c.byref(size)))
        stack.callback(destroy, attributes)
        _require(update(attributes, 0, JOB_LIST, c.byref(job), c.sizeof(job), None, None))
        startup = _Startup(cb=c.sizeof(_Startup), attributes=c.addressof(attributes))
        child = _Process()
        script = Path(__file__).resolve().with_name("quota_startup.py")
        args = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error", str(script),
                "--child", action]
        command = c.create_unicode_buffer(subprocess.list2cmdline(args))
        flags = CREATE_SUSPENDED | CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT
        env = c.create_unicode_buffer(2)
        _require(create(sys.executable, command, None, None, False, flags, env, str(script.parent),
                        c.byref(startup), c.byref(child)))
        stack.callback(close, child.process)
        stack.callback(close, child.thread)
        try:
            inside = c.c_int()
            _require(member(child.process, job, c.byref(inside)) and inside.value)
            _require(time.monotonic() < deadline and resume(child.thread) == 1)
            _require(wait(child.process, max(0, int((deadline - time.monotonic()) * 1000))) == 0)
            code = DWORD()
            _require(status(child.process, c.byref(code)) and code.value == 0
                     and time.monotonic() <= deadline)
        finally:
            if wait(child.process, 0) != 0:
                _require(stop(job, 1) and wait(child.process, 5000) == 0)
