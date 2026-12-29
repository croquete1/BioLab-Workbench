"""Redução de privilégios do filho de eco, apenas em Linux x86-64."""
import ctypes
import errno
import fcntl
import os
import signal
import socket
import stat
import sys

from tests.fixtures.echo_limits import ObservationError, require

# Linux UAPI, linux/prctl.h, linux/seccomp.h e asm/unistd_64.h.
PR_SET_PDEATHSIG = 1
PR_GET_PDEATHSIG = 2
PR_GET_SECCOMP = 21
PR_SET_SECCOMP = 22
PR_SET_NO_NEW_PRIVS = 38
PR_GET_NO_NEW_PRIVS = 39
FILTER = 2
AUDIT_ARCH_X86_64 = 0xC000003E
LOAD_WORD_ABSOLUTE = 0x20
JEQ = 0x15
RETURN = 0x06
ALLOW = 0x7FFF0000
DENY = 0x00050000 | errno.EPERM
NUMBER_OFFSET = 0
ARCH_OFFSET = 4
ARG0_OFFSET = 16
PR_GET_DUMPABLE = 3
PR_SET_DUMPABLE = 4
STATUS_LIMIT = 16 * 1024
CAPABILITIES = (b"CapInh", b"CapPrm", b"CapEff", b"CapAmb")


def _parse_status(raw: bytes) -> dict[bytes, tuple[bytes, ...]]:
    require(0 < len(raw) <= STATUS_LIMIT and raw.endswith(b"\n"))
    fields: dict[bytes, tuple[bytes, ...]] = {}
    for row in raw.splitlines():
        key, separator, data = row.partition(b":")
        require(separator and key and key not in fields)
        fields[key] = tuple(data.split())
    return fields


def _check_status(raw: bytes, pid: int, inherited: int, *, parent: int | None = None) -> None:
    fields = _parse_status(raw)
    expected = {
        b"Pid": pid, b"Tgid": pid, b"PPid": os.getpid() if parent is None else parent, b"Threads": 1,
        b"NoNewPrivs": 1, b"Seccomp": FILTER, b"Seccomp_filters": inherited + 1,
    }
    for key, value in expected.items():
        require(fields.get(key) == (str(value).encode("ascii"),))
    for key in CAPABILITIES:
        require(fields.get(key) == (b"0" * 16,))
    for key, number in ((b"Uid", os.geteuid()), (b"Gid", os.getegid())):
        require(number > 0 and fields.get(key) == (str(number).encode("ascii"),) * 4)


def verify_worker(child) -> None:
    """Verificação pelo próprio pai enquanto o trabalhador espera no pipe."""
    require(sys.platform == "linux" and child.pid > 1 and child.poll() is None)
    observe_worker(os.getpid(), child.pid)
    require(child.poll() is None)


def observe_worker(parent: int, worker: int) -> None:
    require(parent > 1 and worker > 1 and parent != worker)
    with open(f"/proc/{parent}/status", "rb") as source:
        count = _parse_status(source.read(STATUS_LIMIT + 1)).get(b"Seccomp_filters", ())
    require(len(count) == 1 and count[0].isdigit() and len(count[0]) <= 6)
    with open(f"/proc/{worker}/status", "rb") as source:
        _check_status(source.read(STATUS_LIMIT + 1), worker, int(count[0]), parent=parent)


class _Instruction(ctypes.Structure):
    _fields_ = (("code", ctypes.c_ushort), ("yes", ctypes.c_ubyte),
                ("no", ctypes.c_ubyte), ("value", ctypes.c_uint32))


class _Filter(ctypes.Structure):
    _fields_ = (("count", ctypes.c_ushort), ("items", ctypes.POINTER(_Instruction)))


def _prctl(option: int, value: int = 0, pointer=None) -> int:
    libc = ctypes.CDLL(None, use_errno=True)
    function = libc.prctl
    function.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p,
                         ctypes.c_ulong, ctypes.c_ulong]
    function.restype = ctypes.c_int
    return function(option, value, pointer, 0, 0)


def bind_parent(parent: int) -> None:
    require(sys.platform == "linux" and os.uname().machine == "x86_64"
            and sys.byteorder == "little" and ctypes.sizeof(ctypes.c_void_p) == 8)
    require(parent > 1 and os.getppid() == parent and os.geteuid() != 0)
    require(_prctl(PR_SET_DUMPABLE, 0) == 0 and _prctl(PR_GET_DUMPABLE) == 0)
    require(_prctl(PR_SET_PDEATHSIG, signal.SIGKILL) == 0)
    observed = ctypes.c_int()
    require(_prctl(PR_GET_PDEATHSIG, ctypes.addressof(observed)) == 0)
    # O pai pode terminar entre a leitura do controlo e a associação.
    require(observed.value == signal.SIGKILL and os.getppid() == parent)
    require(_prctl(PR_SET_NO_NEW_PRIVS, 1) == 0 and _prctl(PR_GET_NO_NEW_PRIVS) == 1)
    require(len(os.listdir("/proc/self/task")) == 1)
    require(all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)))
    for fd, access in ((0, os.O_RDONLY), (1, os.O_WRONLY)):
        require(fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == access)
    # O iterador de /proc abre um descritor durante a própria leitura.
    for name in os.listdir("/proc/self/fd"):
        fd = int(name)
        if fd > 2:
            try:
                os.fstat(fd)
            except OSError as error:
                require(error.errno == errno.EBADF)
            else:
                raise ObservationError("unexpected worker descriptor")
    require(stat.S_ISREG(os.stat(__file__).st_mode))


def _fixed_filter():
    # A primeira decisão confere a ABI. Sem permissões genéricas para
    # ficheiros, rede, criação de processos, código novo ou novos descritores.
    stop = _Instruction(RETURN, 0, 0, DENY)
    accept = _Instruction(RETURN, 0, 0, ALLOW)
    rows = [
        _Instruction(LOAD_WORD_ABSOLUTE, 0, 0, ARCH_OFFSET),
        _Instruction(JEQ, 1, 0, AUDIT_ARCH_X86_64), stop,
        _Instruction(LOAD_WORD_ABSOLUTE, 0, 0, NUMBER_OFFSET),
    ]
    # read(stdin), write(stdout) e a consulta prctl(PR_GET_SECCOMP).
    # Os argumentos destas três chamadas são inteiros de 32 bits no kernel.
    for number, argument in ((0, 0), (1, 1), (157, PR_GET_SECCOMP)):
        rows.extend((
            _Instruction(JEQ, 0, 4, number),
            _Instruction(LOAD_WORD_ABSOLUTE, 0, 0, ARG0_OFFSET),
            _Instruction(JEQ, 0, 1, argument), accept, stop,
        ))
    for number in (
        3, 11, 12, 28,          # close, munmap, brk, madvise
        13, 14, 15, 131,        # gestão e retorno de sinais
        35, 228, 230,           # nanosleep, clock_gettime, clock_nanosleep
        202, 219,               # futex e reinício de espera interrompida
        60, 231,                # exit e exit_group
    ):
        rows.extend((_Instruction(JEQ, 0, 1, number), accept))
    rows.append(stop)
    return (_Instruction * len(rows))(*rows)


def confine() -> None:
    require(ctypes.sizeof(_Instruction) == 8 and ctypes.sizeof(_Filter) == 16)
    instructions = _fixed_filter()
    program = _Filter(len(instructions), instructions)
    require(_prctl(PR_SET_SECCOMP, FILTER, ctypes.byref(program)) == 0)
    require(_prctl(PR_GET_SECCOMP) == FILTER)
    # A leitura dos metadados do próprio módulo funcionou antes da restrição.
    # Agora é obrigatório observar EPERM do kernel, inclusive com NOFILE=0.
    for call in (lambda: os.stat(__file__), lambda: open(__file__, "rb"),
                 socket.socket, lambda: os.read(1, 1), lambda: os.write(2, b"")):
        try:
            result = call()
        except OSError as error:
            require(error.errno == errno.EPERM)
        else:
            if hasattr(result, "close"):
                result.close()
            raise ObservationError("kernel restriction not observed")
