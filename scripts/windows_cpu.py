"""Topologia Windows de leitura, com validação dos registos nativos de 64 bits."""
import ctypes
import struct

MAX_BUFFER = 1048576
RELATION_CORE = 0
ALL_GROUPS = 0xffff
INSUFFICIENT_BUFFER = 122
CORE_RECORD = struct.Struct('<II22xHQH6x')


def result(status, online=None, groups=None):
    return {'status': status, 'source': 'windows_native',
            'online_logical_count': online, 'reported_core_group_count': groups}


def parse_core_records(data):
    """Cada registo RelationProcessorCore tem uma GROUP_AFFINITY em ABI de 64 bits."""
    if not data or len(data) > MAX_BUFFER or len(data) % CORE_RECORD.size:
        raise ValueError('comprimento de topologia inválido')
    masks = {}
    cores = 0
    for relation, size, count, mask, group in CORE_RECORD.iter_unpack(data):
        if relation != RELATION_CORE or size != CORE_RECORD.size or count != 1 or not mask or group == ALL_GROUPS:
            raise ValueError('registo de núcleo inválido')
        previous = masks.get(group, 0)
        if previous & mask:
            raise ValueError('processadores lógicos duplicados')
        masks[group] = previous | mask
        cores += 1
    return sum(mask.bit_count() for mask in masks.values()), cores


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
            return buffer.raw[:length.value]
        if last_error() != INSUFFICIENT_BUFFER or length.value <= capacity:
            raise OSError('leitura da topologia indisponível')
    raise OSError('topologia em alteração')


def observe(active_count, read_records):
    """Não publica contagens de fotografias discordantes ou incompletas."""
    try:
        before = active_count(ALL_GROUPS)
        if not before:
            return result('unavailable')
        logical, cores = parse_core_records(read_records())
        after = active_count(ALL_GROUPS)
        if not after:
            return result('unavailable')
        if before != after or logical != after:
            return result('unstable')
        return result('observed', logical, cores)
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
        query = kernel.GetLogicalProcessorInformationEx
        query.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        query.restype = ctypes.c_int
        return observe(active, lambda: read_core_records(query, ctypes.get_last_error))
    except (OSError, AttributeError):
        return result('unavailable')
