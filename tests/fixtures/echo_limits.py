"""Restrições de uma única fixture própria. Não é uma API de execução."""
from contextlib import contextmanager, ExitStack
from functools import cache
import ctypes
import errno
import os
import socket
import subprocess
import sys
import time

MEMORY_BYTES = 128 * 1024 * 1024
CPU_SECONDS = 5
# O supervisor de entrega Linux não cria threads e partilha estes tetos
# com o único trabalhador. As demais sondas conservam os limites individuais.
SHARE_BYTES = MEMORY_BYTES // 2
SUPERVISOR_SECONDS = 2
WORKER_SECONDS = CPU_SECONDS - SUPERVISOR_SECONDS
DEADLINE = 10
PROOF = b"R"
RELEASE = b"G"


class ObservationError(RuntimeError):
    """Não é seguro entregar o eco."""


def require(condition: bool) -> None:
    if not condition:
        raise ObservationError("incomplete synthetic observation")


@cache
def _windows_peek():
    import ctypes
    from ctypes import wintypes

    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                     ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    peek.restype = wintypes.BOOL
    return peek


def read_control(count: int, *, source=None) -> bytes | None:
    """Leitor único de um pipe. Distinguir ausência de dados de fim confirmado."""
    control = (sys.stdin if source is None else source).fileno()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        import msvcrt

        # O handle entregue por Rust permite leitura, mas não permite alterar
        # os atributos do pipe para o pôr em modo não bloqueante.
        available = wintypes.DWORD()
        if not _windows_peek()(msvcrt.get_osfhandle(control), None, 0, None,
                               ctypes.byref(available), None):
            error = ctypes.get_last_error()
            if error == 109:  # ERROR_BROKEN_PIPE
                return b""
            raise ctypes.WinError(error)
        if not available.value:
            return None
        count = min(count, available.value)
    elif sys.platform == "linux":
        import select

        if not select.select([control], [], [], 0)[0]:
            return None
    else:
        raise ObservationError("unsupported platform")
    return os.read(control, count)


def remaining(deadline: float) -> float:
    available = deadline - time.monotonic()
    require(available > 0)
    return available


def take_control(size: int, deadline: float, *, source=None) -> bytes:
    data = bytearray()
    while len(data) < size:
        remaining(deadline)
        chunk = read_control(size - len(data), source=source)
        if chunk is None:
            time.sleep(0.01)
            continue
        require(chunk)
        data.extend(chunk)
    return bytes(data)


def require_end(deadline: float, *, source=None) -> None:
    while True:
        remaining(deadline)
        end = read_control(1, source=source)
        if end is not None:
            require(end == b"")
            return
        time.sleep(0.01)


def confirm_delivery(ready: bytes, deadline: float, *, observe_loss: bool = False) -> bytes:
    """Um prefixo já chegou ao processo confinado. O resto aguarda a decisão."""
    from tests.fixtures.echo_frame import SHARED_NOTICE

    require(len(ready) == SHARED_NOTICE and ready[:1] == b"D")
    identifier = ready[1:5]
    remaining(deadline)
    require(read_control(1) is None)
    require(sys.stderr.buffer.write(ready) == len(ready))
    sys.stderr.buffer.flush()
    if observe_loss:
        # Só EOF antes do primeiro byte identifica a perda. Uma decisão
        # truncada, em excesso ou invertida continua a ser uma recusa.
        while True:
            remaining(deadline)
            first = read_control(1)
            if first is not None:
                break
            time.sleep(0.01)
        if not first:
            return b"X"
        decision = first + take_control(4, deadline)
    else:
        decision = take_control(5, deadline)
    require(decision[0:1] in (b"G", b"C") and decision[1:] == identifier)
    require_end(deadline)
    return decision[:1]


def refuse_linux_memory(memory: int) -> None:
    import mmap

    # Os limites são privados deste trabalhador. A reserva não toca nas páginas.
    try:
        extra = mmap.mmap(-1, memory + 4096)
    except OSError as error:
        require(error.errno == errno.ENOMEM)
    else:
        extra.close()
        raise ObservationError("memory limit not observed")


def _linux_limits(*, guarded: bool) -> None:
    import resource
    import signal

    require(os.geteuid() != 0)
    signal.alarm(12)
    visible = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(visible)})
    require(os.sched_getaffinity(0) == {min(visible)})
    memory = SHARE_BYTES if guarded else MEMORY_BYTES
    cpu = WORKER_SECONDS if guarded else CPU_SECONDS
    if guarded:
        require(resource.getrlimit(resource.RLIMIT_AS) == (memory, memory))
        require(resource.getrlimit(resource.RLIMIT_CPU) == (cpu, cpu))
    for kind, limit in (
        (resource.RLIMIT_AS, memory),
        (resource.RLIMIT_CPU, cpu),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_NPROC, 0),
    ):
        # Uma política exterior mais restrita impede esta prova. Não a alargar.
        original = resource.getrlimit(kind)
        require(all(value == resource.RLIM_INFINITY or value >= limit for value in original))
        resource.setrlimit(kind, (limit, limit))
        require(resource.getrlimit(kind) == (limit, limit))

    refuse_linux_memory(memory)
    try:
        child = os.fork()
    except OSError as error:
        require(error.errno == errno.EAGAIN)
    else:
        if child == 0:
            os._exit(1)
        os.waitpid(child, 0)
        raise ObservationError("process limit not observed")

    # O processo usa só stdin/stdout/stderr já abertos. Este limite não
    # impede, por si só, operações sobre nomes ou descritores herdados.
    resource.setrlimit(resource.RLIMIT_NOFILE, (0, 0))
    require(resource.getrlimit(resource.RLIMIT_NOFILE) == (0, 0))
    for create in (lambda: open(__file__, "rb"), socket.socket):
        try:
            resource_handle = create()
        except OSError as error:
            require(error.errno == errno.EMFILE)
        else:
            resource_handle.close()
            raise ObservationError("descriptor unexpectedly available")


def _windows_affinity(kernel, process: int | None = None) -> None:
    from ctypes import wintypes

    if process is None:
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        process = kernel.GetCurrentProcess()
    mask = ctypes.c_size_t()
    system = ctypes.c_size_t()
    pointer = ctypes.POINTER(ctypes.c_size_t)
    kernel.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, pointer, pointer]
    kernel.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]

    def available() -> int:
        require(kernel.GetProcessAffinityMask(process, ctypes.byref(mask), ctypes.byref(system)))
        require(mask.value and mask.value & system.value == mask.value)
        return mask.value

    current = available()
    selected = current & -current
    require(kernel.SetProcessAffinityMask(process, selected))
    require(available() == selected)


def verify_windows_limits(processes: int) -> None:
    from scripts import process_limits

    sample = process_limits._windows()
    require(sample.status == "observed" and sample.values is not None)
    require(sample.values["active_process_limit"] == processes
            and sample.values["job_memory_bytes"] == MEMORY_BYTES)


def refuse_windows_memory(processes: int, *, amount: int = MEMORY_BYTES + 4096) -> None:
    from ctypes import wintypes

    verify_windows_limits(processes)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
    kernel.VirtualAlloc.restype = ctypes.c_void_p
    kernel.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
    # MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE. Não tocar na região caso
    # a alocação seja inesperadamente aceite.
    require(amount in (MEMORY_BYTES + 4096, SHARE_BYTES + 4096))
    allocation = kernel.VirtualAlloc(None, amount, 0x3000, 0x04)
    if allocation:
        kernel.VirtualFree(allocation, 0, 0x8000)
        raise ObservationError("memory limit not observed")
    require(ctypes.get_last_error() in (8, 1455, 1816))


def _windows_denials() -> None:
    from scripts import f01_sandbox as sandbox

    _windows_affinity(ctypes.WinDLL("kernel32", use_last_error=True))
    refuse_windows_memory(1)
    # Único processo adicional de teste possível. O modo termina sem trabalho.
    try:
        with subprocess.Popen([sys.executable, "-I", "-S", "-B", __file__, "exit"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as child:
            child.kill()
            child.wait(timeout=3)
    except OSError as error:
        require(error.winerror == sandbox.WINDOWS_PROCESS_LIMIT_ERROR_CODE)
    else:
        raise ObservationError("process limit not observed")


def _deny_io(event: str, _args: tuple) -> None:
    # Controlo adicional ao nível de Python, nunca prova de isolamento do SO.
    if event == "open" or event.startswith(("socket.", "subprocess.", "ctypes.", "os.")):
        raise PermissionError("operation outside fixture protocol")


def worker_ready(*, guarded: bool = False) -> None:
    if sys.stdin.buffer.read(1) != RELEASE:
        raise ObservationError("missing release")
    if sys.platform == "linux":
        from tests.fixtures import echo_linux
        binding = sys.stdin.buffer.read(4)
        require(len(binding) == 4)
        echo_linux.bind_parent(int.from_bytes(binding, "big"))
        _linux_limits(guarded=guarded)
        echo_linux.confine()
    elif sys.platform == "win32":
        require(not guarded)
        _windows_denials()
    else:
        raise ObservationError("unsupported platform")
    sys.addaudithook(_deny_io)
    for create in (lambda: open(__file__, "rb"), socket.socket):
        try:
            resource_handle = create()
        except PermissionError:
            continue
        else:
            resource_handle.close()
            raise ObservationError("Python guard unavailable")
    sys.stdout.buffer.write(PROOF)
    sys.stdout.buffer.flush()


def _restrict_job(job: int, kernel, rate: int, *, seconds: int = CPU_SECONDS) -> None:
    from ctypes import wintypes
    from scripts import f01_sandbox as sandbox, process_limits as limits

    require(ctypes.sizeof(ctypes.c_void_p) == 8)

    def query(kind: int, size: int) -> bytes:
        destination = ctypes.create_string_buffer(size)
        used = wintypes.DWORD()
        require(kernel.QueryInformationJobObject(job, kind, destination, size, ctypes.byref(used)))
        require(used.value == size)
        return destination.raw

    # Mesma disposição Win64 do inventário. Só reduzir limites neste Job
    # novo, antes de associar o único processo.
    current = query(limits.JOB_EXTENDED, limits.EXTENDED_SIZE)
    basic = list(limits.BASIC.unpack_from(current))
    required = (sandbox.JOB_OBJECT_LIMIT_PROCESS_TIME | limits.ACTIVE_PROCESS
                | limits.JOB_MEMORY | sandbox.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
    require(basic[2] & required == required)
    require(0 < MEMORY_BYTES <= sandbox.MEMORY_LIMIT_BYTES)
    require(seconds in (SUPERVISOR_SECONDS, WORKER_SECONDS, CPU_SECONDS))
    require(basic[0] >= seconds * 10_000_000)
    basic[0] = seconds * 10_000_000
    basic[5] = 1
    data = (limits.BASIC.pack(*basic) + bytes(limits.IO_COUNTERS.size)
            + limits.MEMORY.pack(0, MEMORY_BYTES, 0, 0))
    require(kernel.SetInformationJobObject(job, limits.JOB_EXTENDED, data, len(data)))
    after = query(limits.JOB_EXTENDED, limits.EXTENDED_SIZE)
    cpu = query(limits.JOB_CPU_RATE, limits.CPU_RATE.size)
    actual = limits._windows_values(after, cpu)
    observed = limits.BASIC.unpack_from(after)
    require(observed[0] == basic[0] and observed[2] & required == required)
    require(actual["active_process_limit"] == 1 and actual["job_memory_bytes"] == MEMORY_BYTES)
    require(actual["cpu_mode"] == "hard_cap" and actual["cpu_rate_per_10000"] == rate)


@contextmanager
def observe_process(child: subprocess.Popen):
    """Só autorizar o sinal inicial depois de estabelecer a observação nativa."""
    if sys.platform == "linux":
        from tests.fixtures import process_tree

        with ExitStack() as stack:
            from select import POLLIN, poll

            descriptor = os.pidfd_open(child.pid)
            stack.callback(os.close, descriptor)
            watched = poll()
            watched.register(descriptor, POLLIN)
            require(not watched.poll(0))
            try:
                yield
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=3)
                require(any(event & POLLIN for _, event in watched.poll(1000)))
                process_tree.require_no_children()
    elif sys.platform == "win32":
        from scripts import f01_sandbox as sandbox

        job, kernel, rate = sandbox._windows_job()
        try:
            _restrict_job(job, kernel, rate)
            handle = int(child._handle)
            require(kernel.AssignProcessToJobObject(job, handle))
            require(sandbox._windows_job_active_processes(job, kernel) == 1)
            require(kernel.WaitForSingleObject(handle, 0) == 258)
            try:
                yield
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=3)
                require(kernel.WaitForSingleObject(handle, 0) == 0)
                deadline = time.monotonic() + 2
                while sandbox._windows_job_active_processes(job, kernel):
                    require(time.monotonic() < deadline)
                    time.sleep(0.01)
        finally:
            require(kernel.CloseHandle(job))
    else:
        raise ObservationError("unsupported platform")


if __name__ == "__main__":
    raise SystemExit(0 if sys.argv[1:] == ["exit"] else 64)
