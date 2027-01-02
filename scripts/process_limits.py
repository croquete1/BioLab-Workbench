"""Tetos visíveis do grupo do processo. Não deduz capacidade livre nem autoriza execução."""
from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import struct
import sys
from typing import Literal

MAX_LEVELS = 32
MAX_MOUNTINFO = 1024 * 1024
CGROUP_ROOT = b'/sys/fs/cgroup'
MAX_U64 = (1 << 64) - 1
Number = int | Literal['max']
Values = dict[str, int | str | None]


@dataclass(frozen=True)
class Sample:
    status: str
    values: Values | None = None
    # Esta identidade serve apenas para comparar duas leituras do mesmo processo.
    identity: tuple[int, ...] = ()


def _read_proc(name: str, limit: int) -> bytes:
    with Path('/proc/self', name).open('rb') as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit or not raw.endswith(b'\n'):
        raise ValueError('leitura procfs incompleta')
    return raw


def _membership(raw: bytes) -> list[bytes]:
    if not raw.startswith(b'0::/') or raw.count(b'\n') != 1 or not raw.endswith(b'\n'):
        raise ValueError('hierarquia v2 ambígua')
    if raw == b'0::/\n':
        return []
    parts = raw[4:-1].split(b'/')
    # A barra invertida só é aceite nas sequências \xHH que o systemd escreve nos nomes das unidades.
    if len(parts) > MAX_LEVELS or any(
        name in (b'.', b'..') or len(name) > 255
        or not re.fullmatch(rb'(?:[A-Za-z0-9._@:+-]|\\x[0-9a-f]{2})+', name) for name in parts
    ):
        raise ValueError('grupo não identificável')
    return parts


def _check_mount(raw: bytes, major: int, minor: int) -> int:
    entries = [line.split(b' ') for line in raw.splitlines() if CGROUP_ROOT in line]
    # Uma submontagem pode expor outro grupo no mesmo dispositivo.
    if any(len(fields) >= 5 and fields[4].startswith(CGROUP_ROOT + b'/') for fields in entries):
        raise ValueError('submontagem de cgroup inesperada')
    rows = [fields for fields in entries if len(fields) >= 5 and fields[4] == CGROUP_ROOT]
    if len(rows) != 1:
        raise ValueError('montagem ambígua')
    row = rows[0]
    dev = f'{major}:{minor}'.encode('ascii')
    if (not re.fullmatch(rb'[1-9][0-9]{0,19}', row[0])
            or row[2] != dev or row[3] != b'/' or len(row) < 10
            or row[-4:-2] != [b'-', b'cgroup2']):
        raise ValueError('montagem cgroup v2 não confirmada')
    return int(row[0])


def _number(raw: bytes) -> Number:
    if raw == b'max':
        return 'max'
    if not re.fullmatch(rb'0|[1-9][0-9]{0,19}', raw) or int(raw) > MAX_U64:
        raise ValueError('limite inválido')
    return int(raw)


def _linux_values(cpu: bytes | None, memory: bytes | None, pids: bytes | None) -> Values:
    quota = period = None
    if cpu is not None:
        match = re.fullmatch(rb'(max|[1-9][0-9]{0,19}) ([1-9][0-9]{0,19})\n', cpu)
        if not match:
            raise ValueError('quota inválida')
        quota, period = _number(match[1]), _number(match[2])

    def ceiling(value: bytes | None) -> Number | None:
        if value is None:
            return None
        if not value.endswith(b'\n'):
            raise ValueError('limite incompleto')
        return _number(value[:-1])

    return dict(cpu_quota_us=quota, cpu_period_us=period,
                memory_max_bytes=ceiling(memory), pids_max=ceiling(pids))


def _limit_file(parent: int, name: str, device: int) -> bytes | None:
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb', buffering=0) as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_dev != device:
            raise ValueError('ficheiro de controlo inesperado')
        raw = stream.read(65)
        if raw is None or not 0 < len(raw) <= 64 or stream.read(1) != b'':
            raise ValueError('limite truncado')
        return raw


def _linux(*, physical: bool = False) -> Sample:
    parts = _membership(_read_proc('cgroup', 4096))
    if physical and parts:
        raise ValueError("O escritor exige a raiz privada do cgroup.")
    with ExitStack() as stack:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        current = os.open(CGROUP_ROOT, flags)
        stack.callback(os.close, current)
        device = os.fstat(current).st_dev
        major, minor = os.major(device), os.minor(device)
        raw = _read_proc('mountinfo', MAX_MOUNTINFO)
        mount = _check_mount(raw, major, minor)
        if physical:
            rows = [line.split() for line in raw.splitlines() if b' - cgroup2 ' in line]
            if (len(rows) != 1 or len(rows[0]) != 10 or rows[0][4] != CGROUP_ROOT
                    or b'ro' not in rows[0][5].split(b',')):
                raise ValueError("Montagem de controlo não exclusiva ou gravável.")
        for part in parts:
            current = os.open(part, flags, dir_fd=current)
            stack.callback(os.close, current)
            if os.fstat(current).st_dev != device:
                raise ValueError('mudança de montagem')
        values = _linux_values(*(_limit_file(current, name, device)
                                 for name in ('cpu.max', 'memory.max', 'pids.max')))
        if physical and _limit_file(current, 'memory.swap.max', device) != b'0\n':
            raise ValueError("Swap não excluído.")
        identity = (device, os.fstat(current).st_ino, mount)
        # Os descritores podem continuar válidos depois de o processo mudar
        # de grupo. Não associar os tetos do grupo anterior ao inventário.
        if _membership(_read_proc('cgroup', 4096)) != parts:
            return Sample('unstable')
        after = _read_proc('mountinfo', MAX_MOUNTINFO)
        if _check_mount(after, major, minor) != mount or (physical and raw != after):
            return Sample('unstable')
    if all(value is None for value in values.values()):
        return Sample('unavailable', identity=identity)
    return Sample('partial' if None in values.values() else 'observed', values, identity)


# Layout Win64 de JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Os dados de uso e picos
# não são limites e podem variar entre as duas consultas.
BASIC = struct.Struct('<qqI4xQQI4xQII')
IO_COUNTERS = struct.Struct('<6Q')
MEMORY = struct.Struct('<4Q')
EXTENDED_SIZE = BASIC.size + IO_COUNTERS.size + MEMORY.size
CPU_RATE = struct.Struct('<II')
JOB_EXTENDED, JOB_CPU_RATE = 9, 15
ACTIVE_PROCESS, PROCESS_MEMORY, JOB_MEMORY = 0x8, 0x100, 0x200
CPU_ENABLED, CPU_HARD_CAP = 1, 4


def _windows_values(extended: bytes, rate: bytes) -> Values:
    if len(extended) != EXTENDED_SIZE or len(rate) != CPU_RATE.size:
        raise ValueError('resposta incompleta')
    basic = BASIC.unpack_from(extended)
    flags, active = basic[2], basic[5]
    process, job, _, _ = MEMORY.unpack_from(extended, BASIC.size + IO_COUNTERS.size)
    control, value = CPU_RATE.unpack(rate)
    mode = 'disabled' if not control else 'other'
    # Peso e intervalo min/max não são uma taxa fixa.
    if control == (CPU_ENABLED | CPU_HARD_CAP):
        if not 1 <= value <= 10_000:
            raise ValueError('taxa inválida')
        mode = 'hard_cap'
    return dict(cpu_mode=mode, cpu_rate_per_10000=value if mode == 'hard_cap' else None,
                process_memory_bytes=process if flags & PROCESS_MEMORY else None,
                job_memory_bytes=job if flags & JOB_MEMORY else None,
                active_process_limit=active if flags & ACTIVE_PROCESS else None)


def _windows_job() -> tuple[bytes, bytes] | Sample:
    import ctypes
    from ctypes import wintypes as wt

    if ctypes.sizeof(ctypes.c_void_p) != 8:
        return Sample('unsupported')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    process = kernel.GetCurrentProcess
    process.argtypes, process.restype = [], wt.HANDLE
    member = kernel.IsProcessInJob
    member.argtypes, member.restype = [wt.HANDLE, wt.HANDLE, ctypes.POINTER(wt.BOOL)], wt.BOOL
    belongs = wt.BOOL()
    if not member(process(), None, ctypes.byref(belongs)):
        raise OSError('consulta indisponível')
    if not belongs.value:
        return Sample('no_job')
    query = kernel.QueryInformationJobObject
    query.argtypes = [wt.HANDLE, wt.INT, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    query.restype = wt.BOOL

    def read(kind: int, size: int) -> bytes:
        buffer = ctypes.create_string_buffer(size)
        used = wt.DWORD()
        if not query(None, kind, buffer, size, ctypes.byref(used)):
            raise OSError('consulta indisponível')
        if used.value != size:
            raise ValueError('comprimento inesperado')
        return buffer.raw

    return read(JOB_EXTENDED, EXTENDED_SIZE), read(JOB_CPU_RATE, CPU_RATE.size)


def _windows() -> Sample:
    observed = _windows_job()
    if isinstance(observed, Sample):
        return observed
    values = _windows_values(*observed)
    return Sample('partial' if values['cpu_mode'] == 'other' else 'observed', values)


def _sample() -> Sample:
    try:
        if sys.platform == 'linux':
            return _linux()
        if sys.platform == 'win32':
            return _windows()
        return Sample('unsupported')
    except (OSError, ImportError, NotImplementedError):
        return Sample('unavailable')
    except (ValueError, OverflowError):
        return Sample('invalid')


def _report(before: Sample, snapshot: dict, after: Sample) -> dict:
    sample = before if before == after else Sample('unstable')
    source = {'linux': 'cgroup_v2_current', 'win32': 'windows_job_current'}.get(sys.platform)
    return dict(schema_version=1, scope='local_process_observation', inventory=deepcopy(snapshot),
                limits=dict(source=source, status=sample.status,
                            values=None if sample.values is None else sample.values.copy()),
                parent_limits_verified=False, effective_capacity_verified=False,
                resources_reserved=False, execution_authorized=False)


def collect(inventory: Callable[[], dict]) -> dict:
    before = _sample()
    snapshot = inventory()
    return _report(before, snapshot, _sample())
