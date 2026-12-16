"""Projeção declarativa NVIDIA v1 sem identidade de dispositivos nem execução."""
import json
from collections import Counter

if __package__:
    from .hardware_summary import (NVIDIA_MAX_INPUT, NVIDIA_MIB_BYTES, MAX_UINT64,
                                   reject_constant, unique_object, validate_nvidia)
    from .panel_contract import count, fields, require
else:
    from hardware_summary import (NVIDIA_MAX_INPUT, NVIDIA_MIB_BYTES, MAX_UINT64,
                                  reject_constant, unique_object, validate_nvidia)
    from panel_contract import count, fields, require

MAX_DEVICES = 256
AVAILABLE = ('observed', 'partial')
STATUSES = (*AVAILABLE, 'unavailable', 'unsupported', 'invalid')
COUNTS = ('received_records', 'vram_known_records', 'driver_known_records')
SUMMARY_FIELDS = {'schema_version', 'source', 'status', *COUNTS, 'vram_distribution',
                  'device_identity_verified', 'compute_capabilities_verified'}


def project(data):
    """Validar a consulta guardada antes de remover endereços, versões e ordem."""
    validated = validate_nvidia(data)
    records = validated['records']
    status = validated['status']
    observed = status in AVAILABLE
    distribution = Counter(row['vram_total_bytes'] for row in records
                           if row['vram_total_bytes'] is not None)
    summary = {
        'schema_version': 1, 'source': 'nvidia-smi', 'status': status,
        'received_records': len(records) if observed else None,
        'vram_known_records': sum(distribution.values()) if observed else None,
        'driver_known_records': sum(row['driver_known'] for row in records) if observed else None,
        'vram_distribution': [{'vram_total_bytes': size, 'records': total}
                              for size, total in sorted(distribution.items())],
        'device_identity_verified': False, 'compute_capabilities_verified': False,
    }
    validate_summary(summary)
    return summary


def validate_summary(data):
    """Confirmar a projeção disponível, não a verdade da observação de origem."""
    fields(data, SUMMARY_FIELDS)
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['source'] == 'nvidia-smi')
    status = data['status']
    require(type(status) is str and status in STATUSES)
    require(data['device_identity_verified'] is False
            and data['compute_capabilities_verified'] is False)
    distribution = data['vram_distribution']
    require(type(distribution) is list and len(distribution) <= MAX_DEVICES)
    if status not in AVAILABLE:
        require(all(data[key] is None for key in COUNTS) and not distribution)
        return
    received = data['received_records']
    count(received, MAX_DEVICES)
    known, driver = data['vram_known_records'], data['driver_known_records']
    count(known, received)
    count(driver, received)
    last = total = 0
    for row in distribution:
        fields(row, {'vram_total_bytes', 'records'})
        size = row['vram_total_bytes']
        require(type(size) is int and last < size <= MAX_UINT64
                and size % NVIDIA_MIB_BYTES == 0)
        records = row['records']
        count(records, received)
        require(records > 0)
        total += records
        last = size
    require(total == known)
    require((status == 'observed') == (known == driver == received))


def decode_projection(payload):
    require(len(payload) <= NVIDIA_MAX_INPUT)
    return project(json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                              parse_constant=reject_constant))
