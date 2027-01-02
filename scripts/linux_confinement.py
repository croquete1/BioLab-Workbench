"""Confinamento do leitor fixo em Linux x86-64. Não admite comandos."""
import ctypes as c
import errno
import os
from pathlib import Path
import socket
import stat
import sys

if __package__:
    from .output_quota import UNIT, _CAPACITY
else:
    from output_quota import UNIT, _CAPACITY

MAX_VOLUME = UNIT * _CAPACITY
MOUNT_LIMIT = 1024 * 1024
WRITE_FILE, READ_FILE = 1 << 1, 1 << 2
REMOVE_DIR, REMOVE_FILE = 1 << 4, 1 << 5
MAKE_DIR, MAKE_REG = 1 << 7, 1 << 8
TRUNCATE = 1 << 14
# Todos os direitos de alteração de entradas do ABI 3, incluindo REFER.
MUTATIONS = WRITE_FILE | sum(1 << bit for bit in range(4, 15))
PREPARATION = WRITE_FILE | REMOVE_DIR | REMOVE_FILE | MAKE_DIR | MAKE_REG | TRUNCATE
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
PR_SET_DUMPABLE, PR_SET_NO_NEW_PRIVS, PR_SET_SECCOMP = 4, 38, 22


def require(condition):
    if not condition:
        raise OSError("Confinamento não confirmado.")


def mount_identity(raw: bytes, mount: Path, device: bytes) -> tuple[bytes, int]:
    require(0 < len(raw) <= MOUNT_LIMIT and raw.endswith(b"\n"))
    target = os.fsencode(mount)
    require(target.startswith(b"/") and target != b"/" and b"\\" not in target)
    found = None
    for line in raw.splitlines():
        left, sep, right = line.partition(b" - ")
        fields = left.split()
        fs = right.split()
        require(sep and len(fields) >= 6 and len(fs) == 3)
        point = fields[4]
        require(not point.startswith(target + b"/"))
        if point == target or fields[2] == device:
            require(found is None and point == target and fields[2] == device
                    and fields[3] == b"/" and len(fields) == 6)
            require({b"rw", b"noexec", b"nosuid", b"nodev"} <= set(fields[5].split(b",")))
            require(fields[0].isdigit() and 0 < len(fields[0]) <= 12 and int(fields[0]) > 0)
            found = fs[0], int(fields[0])
    require(found is not None and found[0] in (b"ext4", b"tmpfs"))
    return found


def _process_identity(fields):
    for key in (b"CapInh", b"CapPrm", b"CapEff", b"CapAmb"):
        require(fields[key] == [b"0" * 16])
    for key, value in ((b"Uid", os.geteuid()), (b"Gid", os.getegid())):
        require(value > 0 and fields[key] == [str(value).encode("ascii")] * 4)


def volume(domain, *, volatile=False):
    require(sys.platform == "linux" and domain is not None and os.geteuid() != 0)
    installation = domain.installation
    require(installation.snapshot()[0] == domain.profile)
    identity = native_volume(installation, volatile=volatile)
    require(installation.snapshot()[0] == domain.profile)
    return identity


def native_volume(installation, *, volatile=False):
    require(sys.platform == "linux" and os.uname().machine == "x86_64"
            and sys.byteorder == "little" and c.sizeof(c.c_void_p) == 8)
    _process_identity(status(os.getpid()))
    mount = installation.ledger.parent
    require(installation.root.parent == mount and mount != mount.parent)
    for path in (mount, installation.root, installation.ledger):
        entry = path.lstat()
        require(entry.st_uid == os.geteuid() and not entry.st_mode & 0o077)
    info = mount.stat()
    require(info.st_dev != mount.parent.stat().st_dev)
    dev = f"{os.major(info.st_dev)}:{os.minor(info.st_dev)}".encode("ascii")
    with open("/proc/self/mountinfo", "rb") as stream:
        kind, mount_id = mount_identity(stream.read(MOUNT_LIMIT + 1), mount, dev)
    require(kind == (b"tmpfs" if volatile else b"ext4"))
    require(volatile or os.major(info.st_dev) != 0)
    stats = os.statvfs(mount)
    total = stats.f_blocks * stats.f_frsize
    require(0 < total <= MAX_VOLUME and stats.f_frsize > 0)
    return info.st_dev, info.st_ino, total, mount_id


def status(pid):
    with open(f"/proc/{pid}/status", "rb") as source:
        raw = source.read(16385)
    require(len(raw) <= 16384 and raw.endswith(b"\n"))
    fields = {}
    for line in raw.splitlines():
        key, sep, value = line.partition(b":")
        require(sep and key not in fields)
        fields[key] = value.split()
    return fields


def verify_child(pid, inherited):
    observed = status(pid)
    for name, value in ((b"PPid", os.getpid()), (b"Threads", 1), (b"NoNewPrivs", 1),
                        (b"Seccomp", 2), (b"Seccomp_filters", inherited + 1)):
        require(observed[name] == [str(value).encode("ascii")])
    _process_identity(observed)


class _PathRule(c.Structure):
    _layout_ = "ms"
    _pack_ = 1
    _fields_ = [("rights", c.c_uint64), ("fd", c.c_int32)]


def _landlock(lib, entries, *, writer=False):
    # ABI 3 cobre TRUNCATE. A partir de ABI 5 incluir IOCTL_DEV.
    require(c.sizeof(_PathRule) == 12)
    syscall = lib.syscall
    syscall.restype = c.c_long
    abi = syscall(CREATE_RULESET, None, 0, 1)
    require(abi >= 3)
    handled = c.c_uint64(MUTATIONS if writer else (1 << (16 if abi >= 5 else 15)) - 1)
    rules = syscall(CREATE_RULESET, c.byref(handled), c.sizeof(handled), 0)
    require(rules >= 0)
    try:
        for path, rights, directory in entries:
            fd = os.open(path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                info = os.fstat(fd)
                require(os.path.samestat(info, path.lstat()))
                if directory:
                    require(stat.S_ISDIR(info.st_mode))
                else:
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                rule = _PathRule(rights, fd)
                require(syscall(ADD_RULE, rules, 1, c.byref(rule), 0) == 0)
            finally:
                os.close(fd)
        require(syscall(RESTRICT_SELF, rules, 0) == 0)
    finally:
        os.close(rules)


class _Insn(c.Structure):
    _fields_ = [("code", c.c_ushort), ("yes", c.c_ubyte),
                ("no", c.c_ubyte), ("value", c.c_uint32)]


class _Program(c.Structure):
    _fields_ = [("count", c.c_ushort), ("items", c.POINTER(_Insn))]


def _apply_filter(lib, rows):
    require(c.sizeof(_Insn) == 8 and c.sizeof(_Program) == 16)
    instructions = (_Insn * len(rows))(*rows)
    program = _Program(len(rows), instructions)
    require(lib.prctl(PR_SET_SECCOMP, 2, c.byref(program), 0, 0) == 0)


def _supervisor_filter(lib, *, leaf=False):
    # Só AF_UNIX para as reservas locais. Sem ligações, escuta ou envio.
    load, equal, ret = 0x20, 0x15, 0x06
    deny = _Insn(ret, 0, 0, 0x00050000 | errno.EPERM)
    allow = _Insn(ret, 0, 0, 0x7fff0000)
    rows = [_Insn(load, 0, 0, 4), _Insn(equal, 1, 0, 0xc000003e), deny,
            _Insn(load, 0, 0, 0), _Insn(0x35, 0, 1, 0x40000000), deny,
            _Insn(equal, 0, 4, 41), _Insn(load, 0, 0, 16),
            _Insn(equal, 0, 1, socket.AF_UNIX), allow, deny]
    # connect..recvmsg, listen, socketpair, accept4, recvmmsg, sendmmsg,
    # io_uring e obtenção de descritores de outros processos.
    # O processo terminal não inicia outros programas, processos ou threads.
    creation = (56, 57, 58, 59, 322, 435) if leaf else ()
    for number in (*range(42, 48), 50, 53, 288, 299, 307, 425, 426, 427, 438, *creation):
        rows.extend((_Insn(equal, 0, 1, number), deny))
    rows.append(allow)
    _apply_filter(lib, rows)


def _closed_descriptors(allowed):
    # A enumeração pode incluir o próprio descritor já fechado pelo listdir.
    for name in os.listdir("/proc/self/fd"):
        if int(name) not in allowed:
            try:
                os.fstat(int(name))
            except OSError as exc:
                require(exc.errno == errno.EBADF)
            else:
                raise OSError("Descritor inesperado.")


def check_channels():
    null = os.stat(os.devnull)
    for fd in (0, 1, 2):
        info = os.fstat(fd)
        require(stat.S_ISFIFO(info.st_mode) or os.isatty(fd) or os.path.samestat(info, null))


def external_limits():
    if __package__:
        from . import process_limits
    else:
        import process_limits
    first = process_limits._linux(physical=True)
    require(first.status == "observed" and first == process_limits._linux(physical=True))
    values = first.values
    require(values is not None and all(type(value) is int and value > 0
                                       for value in values.values()))
    require(values["cpu_quota_us"] <= values["cpu_period_us"]
            and values["memory_max_bytes"] <= 512 << 20 and values["pids_max"] <= 2)


def writer_limits():
    external_limits()
    _local_limits()


def _local_limits(*, apply=False):
    import resource
    if not apply:
        check_channels()
        fields = status(os.getpid())
        require(fields[b"NoNewPrivs"] == [b"1"] and fields[b"Seccomp"] == [b"2"])
    # Uma reserva nativa por unidade em simultâneo e 32 canais de controlo.
    for kind, maximum in ((resource.RLIMIT_AS, 512 << 20), (resource.RLIMIT_CPU, 90),
                          (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 32 << 20),
                          (resource.RLIMIT_NOFILE, 306 + 32)):
        soft, hard = resource.getrlimit(kind)
        if apply:
            limit = min(v for v in (maximum, soft, hard) if v != resource.RLIM_INFINITY)
            resource.setrlimit(kind, (limit, limit))
            require(resource.getrlimit(kind) == (limit, limit))
        else:
            require(0 <= soft <= hard <= maximum)


def restrict_supervisor(installation, errors):
    """Aplicar só no processo dedicado. A política persiste até à saída."""
    require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and len(os.listdir("/proc/self/task")) == 1)
    check_channels()
    _local_limits(apply=True)
    require(errors > 2 and os.path.samestat(os.fstat(errors), os.stat(os.devnull)))
    _closed_descriptors({0, 1, 2, errors})
    lib = c.CDLL(None, use_errno=True)
    require(lib.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0)
    before = int(status(os.getpid())[b"Seccomp_filters"][0])
    _landlock(lib, ((installation.ledger, WRITE_FILE, False),
                    (installation.root, PREPARATION, True)), writer=True)
    # O mesmo destino de diagnóstico abriu antes da redução de direitos.
    try:
        extra = os.open(os.devnull, os.O_WRONLY)
    except OSError as exc:
        require(exc.errno == errno.EACCES)
    else:
        os.close(extra)
        raise OSError("Escrita exterior não restringida.")
    _supervisor_filter(lib)
    _local_limits()
    fields = status(os.getpid())
    require(fields[b"NoNewPrivs"] == [b"1"] and fields[b"Seccomp"] == [b"2"]
            and fields[b"Seccomp_filters"] == [str(before + 1).encode("ascii")])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM):
            raise OSError("Rede não restringida.")
    except OSError as exc:
        require(exc.errno == errno.EPERM)


def _filter(lib):
    # Linux x86-64, asm/unistd_64.h. Só leitura, memória não executável,
    # sinais, relógio e os canais de controlo. Nenhuma criação de processos.
    load, equal, ret, bits = 0x20, 0x15, 0x06, 0x45
    deny = _Insn(ret, 0, 0, 0x00050000 | errno.EPERM)
    allow = _Insn(ret, 0, 0, 0x7fff0000)
    rows = [_Insn(load, 0, 0, 4), _Insn(equal, 1, 0, 0xc000003e), deny,
            _Insn(load, 0, 0, 0)]
    for number, mask in ((257, os.O_ACCMODE | os.O_CREAT | os.O_TRUNC | os.O_APPEND
                           | os.O_PATH | (os.O_TMPFILE & ~os.O_DIRECTORY)),
                         (9, 4), (10, 4)):
        rows.extend((_Insn(equal, 0, 4, number), _Insn(load, 0, 0, 32),
                     _Insn(bits, 0, 1, mask), deny, allow))
    for number in (0, 1, 3, 5, 8, 11, 12, 13, 14, 15, 17, 25, 28, 35, 39,
                   60, 63, 72, 110, 131, 186, 202, 219, 228, 230, 231, 262,
                   318, 332):
        rows.extend((_Insn(equal, 0, 1, number), allow))
    rows.append(deny)
    _apply_filter(lib, rows)


def bind_parent(parent):
    import resource
    import signal
    require(sys.platform == "linux" and os.uname().machine == "x86_64"
            and c.sizeof(c.c_void_p) == 8 and os.geteuid() != 0 and parent > 1
            and len(os.listdir("/proc/self/task")) == 1)
    _process_identity(status(os.getpid()))
    require(all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)))
    _closed_descriptors({0, 1, 2})
    require(os.path.samestat(os.fstat(2), os.stat("/dev/null")))
    lib = c.CDLL(None, use_errno=True)
    require(lib.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0)
    require(lib.prctl(1, signal.SIGKILL, 0, 0, 0) == 0 and os.getppid() == parent)
    observed = c.c_int()
    require(lib.prctl(2, c.byref(observed), 0, 0, 0) == 0 and observed.value == signal.SIGKILL)
    require(lib.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0)
    for kind, maximum in ((resource.RLIMIT_AS, 512 << 20), (resource.RLIMIT_CPU, 90),
                          (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0),
                          (resource.RLIMIT_NOFILE, 32)):
        soft, hard = resource.getrlimit(kind)
        limit = min(v for v in (maximum, soft, hard) if v != resource.RLIM_INFINITY)
        resource.setrlimit(kind, (limit, limit))
        require(resource.getrlimit(kind) == (limit, limit))


def confine(paths, ledger):
    lib = c.CDLL(None, use_errno=True)
    _landlock(lib, ((path, READ_FILE, False) for path in paths))
    _filter(lib)
    for call, code in ((lambda: open(__file__, "rb"), errno.EACCES),
                       (lambda: open(ledger, "rb"), errno.EACCES),
                       (lambda: open(paths[0], "r+b"), errno.EPERM),
                       (socket.socket, errno.EPERM)):
        try:
            with call():
                raise OSError("Restrição não observada.")
        except OSError as exc:
            require(exc.errno == code)
