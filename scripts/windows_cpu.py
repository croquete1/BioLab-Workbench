"""Topologia Windows de leitura, com validação dos registos nativos de 64 bits."""
import ctypes
import struct

MAX_BUFFER = 1048576
MAX_GROUPS = 1024
MAX_GROUP_CPUS = 64
RELATION_CORE = 0
ALL_GROUPS = 0xffff
INSUFFICIENT_BUFFER = 122
CORE_RECORD = struct.Struct('<II22xHQH6x')


def result(status, online=None, groups=None):
    return {'status': status, 'source': 'windows_native',
            'online_logical_count': online, 'reported_core_group_count': groups}


def parse_core_groups(data):
    """Cada registo RelationProcessorCore tem uma GROUP_AFFINITY em ABI de 64 bits."""
    if not data or len(data) > MAX_BUFFER or len(data) % CORE_RECORD.size:
        raise ValueError('comprimento de topologia inválido')
    masks = {}
    cores = 0
    for relation, size, count, mask, group in CORE_RECORD.iter_unpack(data):
        # O limite do índice deve coincidir com o limite da consulta ativa.
        if (relation != RELATION_CORE or size != CORE_RECORD.size or count != 1
                or not mask or group >= MAX_GROUPS):
            raise ValueError('registo de núcleo inválido')
        previous = masks.get(group, 0)
        if previous & mask:
            raise ValueError('processadores lógicos duplicados')
        masks[group] = previous | mask
        cores += 1
    return {group: mask.bit_count() for group, mask in masks.items()}, cores


def parse_core_records(data):
    groups, cores = parse_core_groups(data)
    return sum(groups.values()), cores


def read_core_records(query, last_error):
    """Dimensiona o buffer e repete apenas perante crescimento confirmado."""
    length = ctypes.c_uint32(0)
    if query(RELATION_CORE, None, ctypes.byref(length)) or last_error() != INSUFFICIENT_BUFFER:
        raise OSError('dimensionamento da topologia indisponível')
    for _ in range(3):
        capacity = length.value
        if not 0 < capacity <= MAX_BUFFER:
            raise ValueError('buffer de topologia fora dos limites')
        buffer = ctypes.create_string_buffer(capacity)
        if query(RELATION_CORE, buffer, ctypes.byref(length)):
            if not 0 < length.value <= capacity:
                raise ValueError('comprimento devolvido inválido')
            # Preservar a cópia rápida quando a capacidade está preenchida.
            # Caso contrário, não materializar a cauda que a API não devolveu.
            if length.value == capacity:
                return buffer.raw
            return ctypes.string_at(buffer, length.value)
        if last_error() != INSUFFICIENT_BUFFER or length.value <= capacity:
            raise OSError('leitura da topologia indisponível')
        # Verificar o excesso também na última tentativa, antes de desistir.
        if length.value > MAX_BUFFER:
            raise ValueError('buffer de topologia fora dos limites')
    raise OSError('topologia em alteração')


def active_snapshot(active_count, group_count):
    """Lê a distribuição ativa e confirma a coerência com o total do sistema."""
    groups = group_count()
    if not groups:
        raise OSError('grupos de processadores indisponíveis')
    if not 0 < groups <= MAX_GROUPS:
        raise ValueError('número de grupos de processadores fora dos limites')
    counts = {}
    for group in range(groups):
        count = active_count(group)
        if not count:
            raise OSError('contagem de processadores indisponível')
        if not 0 < count <= MAX_GROUP_CPUS:
            raise ValueError('contagem de processadores por grupo inválida')
        counts[group] = count
    total = active_count(ALL_GROUPS)
    if not total:
        raise OSError('total de processadores indisponível')
    if not 0 < total <= MAX_GROUPS * MAX_GROUP_CPUS:
        raise ValueError('total de processadores fora dos limites')
    # O sistema pode mudar entre chamadas; não publicar uma fotografia incoerente.
    if sum(counts.values()) != total:
        return None
    return counts


def observe(active_count, group_count, read_records):
    """Compara a distribuição por grupo, não apenas a soma dos processadores."""
    try:
        before = active_snapshot(active_count, group_count)
        if before is None:
            return result('unstable')
        groups, cores = parse_core_groups(read_records())
        after = active_snapshot(active_count, group_count)
        if before != after or groups != after:
            return result('unstable')
        return result('observed', sum(groups.values()), cores)
    except ValueError:
        return result('invalid')
    except OSError:
        return result('unavailable')


def inventory():
    # WOW64 pode duplicar máscaras de afinidade em sistemas com mais de 64 CPUs.
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        return result('unsupported')
    try:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        active = kernel.GetActiveProcessorCount
        active.argtypes = [ctypes.c_uint16]
        active.restype = ctypes.c_uint32
        group_count = kernel.GetActiveProcessorGroupCount
        group_count.argtypes = []
        group_count.restype = ctypes.c_uint16
        query = kernel.GetLogicalProcessorInformationEx
        query.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        query.restype = ctypes.c_int
        return observe(active, group_count, lambda: read_core_records(query, ctypes.get_last_error))
    except (OSError, AttributeError):
        return result('unavailable')
