"""Job exterior da testemunha F02. O trabalhador conserva o seu próprio Job."""
from collections.abc import Iterator
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as w
import os
import struct
import subprocess
import sys
import time

from scripts import process_limits as layout
from tests.fixtures.echo_limits import (
    CPU_SECONDS, MEMORY_BYTES, SUPERVISOR_SECONDS, _restrict_job, _windows_affinity, require,
)

ACCOUNTING = 1
PROCESS_IDS = 3
PROCESS_TIME = 0x0002
ACTIVE = 3  # supervisor, guarda do perfil e único trabalhador
LIMITS = PROCESS_TIME | layout.ACTIVE_PROCESS | layout.JOB_MEMORY
ACCOUNT = struct.Struct("<4q4I")
TICKS = 10_000_000


def _api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, w.INT, w.LPVOID, w.DWORD]
    kernel.QueryInformationJobObject.argtypes = [
        w.HANDLE, w.INT, w.LPVOID, w.DWORD, ctypes.POINTER(w.DWORD),
    ]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.WaitForSingleObject.restype = w.DWORD
    kernel.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    return kernel


class JobView:
    def __init__(self, kernel, job: int) -> None:
        self.kernel = kernel
        self.job = job

    def _query(self, kind: int, size: int) -> bytes:
        destination = ctypes.create_string_buffer(size)
        used = w.DWORD()
        require(self.kernel.QueryInformationJobObject(
            self.job, kind, destination, size, ctypes.byref(used),
        ))
        require(used.value == size)
        return destination.raw

    def limits(self) -> bytes:
        return self._query(layout.JOB_EXTENDED, layout.EXTENDED_SIZE)

    def usage(self) -> tuple[int, int, int]:
        raw = self._query(ACCOUNTING, ACCOUNT.size)
        user, _, _, _, _, total, active, exceeded = ACCOUNT.unpack(raw)
        require(exceeded == 0 and 0 <= active <= total and user >= 0)
        return user, total, active

    def passive_counts(self) -> tuple[int, int]:
        require(layout.BASIC.unpack_from(self.limits())[2] == 0)
        _, total, active = self.usage()
        return total, active

    def active_ids(self, count: int) -> set[int]:
        # O observador passivo pode incluir a testemunha, a fila e o
        # controlador. Não muda os limites configurados no Job confinado.
        require(1 <= count <= ACTIVE + 3)
        ids = struct.Struct(f"<II{count}Q")
        assigned, actual, *members = ids.unpack(self._query(PROCESS_IDS, ids.size))
        require(assigned == actual == len(set(members)) == count and min(members) > 1)
        return set(members)

    def witness(self, stack: ExitStack, pid: int) -> int:
        # Só SYNCHRONIZE e PROCESS_QUERY_LIMITED_INFORMATION. A pertença
        # ao Job é relida enquanto estes mesmos handles estão vivos.
        handle = self.kernel.OpenProcess(0x00100000 | 0x1000, False, pid)
        require(handle)
        stack.callback(lambda: require(self.kernel.CloseHandle(handle)))
        attached = w.BOOL()
        require(self.kernel.IsProcessInJob(handle, self.job, ctypes.byref(attached)))
        require(attached.value and self.kernel.WaitForSingleObject(handle, 0) == 258)
        return handle

    def exit_code(self, handle: int) -> int:
        require(self.kernel.WaitForSingleObject(handle, 10_000) == 0)
        status = w.DWORD()
        require(self.kernel.GetExitCodeProcess(handle, ctypes.byref(status)))
        return status.value


class Family(JobView):
    def __init__(self, kernel, job: int, *, include_witness: bool) -> None:
        super().__init__(kernel, job)
        self.limit = ACTIVE + int(include_witness)

    def check_limits(self, *, final: bool) -> int:
        raw = self.limits()
        basic = layout.BASIC.unpack_from(raw)
        _, memory, _, peak = layout.MEMORY.unpack_from(raw, layout.EXTENDED_SIZE - layout.MEMORY.size)
        require(basic[2] == LIMITS and basic[5] == self.limit and basic[0] == CPU_SECONDS * TICKS)
        require(memory == MEMORY_BYTES and (not final or 0 < peak <= memory))
        return memory

    def _account(self) -> tuple[int, int]:
        user, total, active = self.usage()
        require(user <= CPU_SECONDS * TICKS)
        return total, active

    def attach(self, supervisor: subprocess.Popen) -> None:
        basic = layout.BASIC.pack(CPU_SECONDS * TICKS, 0, LIMITS, 0, 0, self.limit, 0, 0, 0)
        data = basic + bytes(layout.IO_COUNTERS.size) + layout.MEMORY.pack(0, MEMORY_BYTES, 0, 0)
        require(self.kernel.SetInformationJobObject(self.job, layout.JOB_EXTENDED, data, len(data)))
        self.check_limits(final=False)
        handle = int(supervisor._handle)
        require(self.kernel.AssignProcessToJobObject(self.job, handle))
        _windows_affinity(self.kernel, handle)
        require(self._account() == (1, 1))

    @contextmanager
    def guard_supervisor(self, supervisor: subprocess.Popen) -> Iterator[None]:
        from scripts import f01_sandbox as sandbox

        # Os filhos já nasceram. Só o supervisor entra neste Job com
        # KILL_ON_JOB_CLOSE. A guarda do perfil tem de sobreviver para o remover.
        require(self.limit == ACTIVE and supervisor.poll() is None)
        handle = int(supervisor._handle)
        assigned = False
        job, _, rate = sandbox._windows_job()
        try:
            require(not os.get_handle_inheritable(job))
            _restrict_job(job, self.kernel, rate, seconds=SUPERVISOR_SECONDS)
            require(self.kernel.AssignProcessToJobObject(job, handle))
            assigned = True
            attached = w.BOOL()
            require(self.kernel.IsProcessInJob(handle, job, ctypes.byref(attached)))
            require(attached.value and sandbox._windows_job_active_processes(job, self.kernel) == 1)
            require(self.kernel.WaitForSingleObject(handle, 0) == 258)
            yield
            require(supervisor.poll() is not None)
            require(sandbox._windows_job_active_processes(job, self.kernel) == 0)
        finally:
            require(self.kernel.CloseHandle(job))
            # Em falha, esperar pelo handle antes de a limpeza exterior
            # fechar o pipe. A saída não pode depender de EOF.
            if assigned:
                require(self.kernel.WaitForSingleObject(handle, 3000) == 0)

    def members(self) -> set[int]:
        members = self.active_ids(self.limit)
        require(self._account() == (self.limit, self.limit))
        return members

    def verify_members(self, supervisor: int, worker: int, owner: int) -> None:
        require(self.limit == ACTIVE and self.members() == {supervisor, worker, owner})

    def empty(self) -> tuple[int, int, int]:
        deadline = time.monotonic() + 2
        while True:
            total, active = self._account()
            require(total == self.limit)
            if not active:
                return total, active, self.check_limits(final=True)
            require(time.monotonic() < deadline)
            time.sleep(0.01)

    def await_cleanup(self) -> None:
        # Também nas falhas antes da prontidão ou de medição parcial.
        deadline = time.monotonic() + 10
        while True:
            raw = self._query(ACCOUNTING, ACCOUNT.size)
            if ACCOUNT.unpack(raw)[-2] == 0:
                return
            require(time.monotonic() < deadline)
            time.sleep(0.01)


@contextmanager
def observe_family(*, include_witness: bool = False) -> Iterator[Family]:
    require(sys.platform == "win32" and ctypes.sizeof(w.HANDLE) == 8)
    kernel = _api()
    job = kernel.CreateJobObjectW(None, None)
    require(job)
    try:
        # Este Job apenas acrescenta limites agregados. O fecho da testemunha
        # não deve matar a guarda antes de esta remover o perfil. O Job do
        # trabalhador continua com KILL_ON_JOB_CLOSE e o limite de um processo.
        require(not os.get_handle_inheritable(job))
        family = Family(kernel, job, include_witness=include_witness)
        try:
            yield family
        finally:
            family.await_cleanup()
    finally:
        require(kernel.CloseHandle(job))
