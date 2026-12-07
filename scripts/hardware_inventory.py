"""Read-only hardware inventory for software validation; no compute workloads."""
import argparse
import ctypes
import json
import os
import platform
import re
from pathlib import Path


SCHEMA_VERSION = 1


def parse_meminfo(text):
    values = {}
    for line in text.splitlines():
        match = re.fullmatch(r'(MemTotal|MemAvailable):\s+(\d+) kB', line)
        if match:
            key, value = match.groups()
            if key in values:
                raise ValueError('duplicate memory field')
            values[key] = int(value) * 1024
    total = values.get('MemTotal')
    available = values.get('MemAvailable')
    if not total or (available is not None and available > total):
        raise ValueError('invalid memory inventory')
    return {'total_bytes': total, 'available_bytes': available}


def windows_memory():
    class MemoryStatus(ctypes.Structure):
        _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32)] + [
            (name, ctypes.c_uint64) for name in (
                'total_phys', 'avail_phys', 'total_page', 'avail_page',
                'total_virtual', 'avail_virtual', 'avail_extended')]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    query = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
    query.argtypes = [ctypes.POINTER(MemoryStatus)]
    query.restype = ctypes.c_int
    if not query(ctypes.byref(status)) or not status.total_phys or status.avail_phys > status.total_phys:
        raise OSError('memory inventory unavailable')
    return {'total_bytes': status.total_phys, 'available_bytes': status.avail_phys}


def linux_display_devices(root):
    """List PCI display-class devices, not verified compute accelerators."""
    devices = []
    incomplete = False
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return {'status': 'unavailable', 'devices': []}
    for entry in entries:
        try:
            kind = (entry / 'class').read_text(encoding='ascii').strip()
            if not re.fullmatch(r'0x[0-9a-fA-F]{6}', kind):
                raise ValueError('invalid PCI class')
            if not kind.lower().startswith('0x03'):
                continue
            vendor = (entry / 'vendor').read_text(encoding='ascii').strip().lower()
            device = (entry / 'device').read_text(encoding='ascii').strip().lower()
            if not all(re.fullmatch(r'0x[0-9a-f]{4}', value) for value in (vendor, device)):
                raise ValueError('invalid PCI identifier')
            devices.append({'vendor_id': vendor, 'device_id': device})
        except (OSError, ValueError):
            incomplete = True
    return {'status': 'partial' if incomplete else 'observed', 'devices': devices}


def inventory():
    system = platform.system()
    logical = os.cpu_count()
    usable = None
    try:
        process_count = getattr(os, 'process_cpu_count', None)
        if process_count is not None:
            usable = process_count()
        elif hasattr(os, 'sched_getaffinity'):
            usable = len(os.sched_getaffinity(0))
    except OSError:
        pass
    if not isinstance(usable, int) or usable < 1:
        usable = None
    memory = {'total_bytes': None, 'available_bytes': None}
    memory_status = 'unavailable'
    try:
        if system == 'Linux':
            memory = parse_meminfo(Path('/proc/meminfo').read_text(encoding='ascii'))
        elif system == 'Windows':
            memory = windows_memory()
        if memory['total_bytes'] is not None:
            memory_status = 'observed' if memory['available_bytes'] is not None else 'partial'
    except (OSError, ValueError, AttributeError):
        pass
    displays = linux_display_devices(Path('/sys/bus/pci/devices')) if system == 'Linux' else {
        'status': 'unsupported', 'devices': []}
    return {
        'schema_version': SCHEMA_VERSION,
        'os': system,
        'architecture': platform.machine(),
        'cpu': {'logical_count': logical, 'process_logical_count': usable},
        'memory': {'status': memory_status, **memory},
        'pci_display': displays,
        'compute_capabilities_verified': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(inventory(), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
