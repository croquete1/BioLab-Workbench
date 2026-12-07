"""Read-only display inventory; never infer compute support from a device name."""
import ctypes
import json
from pathlib import Path
import re
import subprocess

MAX_BYTES = (1 << 64) - 1
MAX_OUTPUT = 1_048_576
WINDOWS_QUERY = (
    "$ErrorActionPreference='Stop'; "
    "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
    "$rows=@(Get-CimInstance -ClassName Win32_VideoController "
    "-Property Name,DriverVersion,PNPDeviceID | "
    "Select-Object Name,DriverVersion,PNPDeviceID); "
    "ConvertTo-Json -InputObject $rows -Compress -Depth 2"
)


def clean_text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        return None
    if not value.isprintable() or not value.strip():
        return None
    return value.strip()


def parse_windows_displays(payload):
    if len(payload) > MAX_OUTPUT:
        raise ValueError('display inventory exceeds output limit')
    rows = json.loads(payload.decode('utf-8-sig'))
    if not isinstance(rows, list) or len(rows) > 256:
        raise ValueError('invalid display inventory')
    devices = []
    incomplete = False
    for ordinal, row in enumerate(rows):
        if not isinstance(row, dict):
            incomplete = True
            continue
        name = clean_text(row.get('Name'))
        driver = clean_text(row.get('DriverVersion'))
        if name is None:
            incomplete = True
        pnp = row.get('PNPDeviceID')
        ids = re.match(r'^PCI\\VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})(?:&|\\|$)',
                       pnp, flags=re.IGNORECASE) if isinstance(pnp, str) else None
        devices.append({'ordinal': ordinal, 'name': name, 'driver_version': driver,
                        'vendor_id': '0x' + ids[1].lower() if ids else None,
                        'device_id': '0x' + ids[2].lower() if ids else None,
                        'vram_total_bytes': None, 'vram_status': 'unsupported'})
    return {'status': 'partial' if incomplete else 'observed', 'devices': devices}


def windows_system_directory():
    # Resolve the system executable without trusting PATH or the working directory.
    buffer = ctypes.create_unicode_buffer(32768)
    query = ctypes.WinDLL('kernel32', use_last_error=True).GetSystemDirectoryW
    query.argtypes = [ctypes.POINTER(ctypes.c_wchar), ctypes.c_uint32]
    query.restype = ctypes.c_uint32
    length = query(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise OSError('system directory unavailable')
    path = Path(buffer.value)
    if not path.is_absolute():
        raise OSError('invalid system directory')
    return path


def windows_displays():
    try:
        executable = windows_system_directory() / 'WindowsPowerShell/v1.0/powershell.exe'
        result = subprocess.run([str(executable), '-NoProfile', '-NonInteractive',
                                 '-Command', WINDOWS_QUERY], capture_output=True,
                                timeout=15, check=True, shell=False)
        return parse_windows_displays(result.stdout)
    except (OSError, AttributeError, subprocess.SubprocessError):
        return {'status': 'unavailable', 'devices': []}
    except (ValueError, RecursionError):
        return {'status': 'invalid', 'devices': []}


def linux_vram(device, root):
    """Only use the documented amdgpu sysfs counter; no guessed VRAM."""
    address = device.get('pci_address')
    if device.get('vendor_id') != '0x1002' or device.get('driver') != 'amdgpu':
        return {'vram_status': 'unsupported', 'vram_total_bytes': None}
    if not isinstance(address, str) or not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]', address):
        return {'vram_status': 'invalid', 'vram_total_bytes': None}
    try:
        value = (root / address / 'mem_info_vram_total').read_text(encoding='ascii').strip()
    except OSError:
        return {'vram_status': 'unavailable', 'vram_total_bytes': None}
    except UnicodeError:
        return {'vram_status': 'invalid', 'vram_total_bytes': None}
    if not re.fullmatch(r'[0-9]{1,20}', value) or not 0 < int(value) <= MAX_BYTES:
        return {'vram_status': 'invalid', 'vram_total_bytes': None}
    return {'vram_status': 'observed', 'vram_total_bytes': int(value)}


def linux_graphics(pci, root):
    return {'status': pci['status'], 'devices': [
        {**device, **linux_vram(device, root)} for device in pci['devices']]}
