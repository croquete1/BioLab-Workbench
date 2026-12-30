"""Inventário gráfico de leitura; a identificação não comprova capacidade de cálculo."""
import json
from pathlib import Path
import re
import subprocess

if __package__:
    from .probe_capture import capture_probe
    from .sysfs_text import scalar_token
else:
    from probe_capture import capture_probe
    from sysfs_text import scalar_token

MAX_BYTES = (1 << 64) - 1
MAX_OUTPUT = 1_048_576
MAX_VRAM_TEXT = 64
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


def clean_pnp_identity(value):
    """Valida a identidade separadamente do texto apresentado ao utilizador."""
    identity = clean_text(value)
    # Preservar a normalização de padding do transporte; o identificador
    # resultante deve respeitar MAX_DEVICE_ID_LEN (200, incluindo NUL).
    # Apenas ASCII imprimível, sem espaço interno nem vírgula.
    if identity is None or not re.fullmatch(r'[\x21-\x2b\x2d-\x7e]{1,199}', identity):
        return None
    return identity


def unique_json_object(pairs):
    """Rejeita campos repetidos em vez de aceitar silenciosamente o último valor."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def reject_json_constant(value):
    raise ValueError('invalid JSON constant: ' + value)


def parse_windows_displays(payload):
    if len(payload) > MAX_OUTPUT:
        raise ValueError('display inventory exceeds output limit')
    rows = json.loads(payload.decode('utf-8-sig'), object_pairs_hook=unique_json_object,
                      parse_constant=reject_json_constant)
    if not isinstance(rows, list) or len(rows) > 256:
        raise ValueError('invalid display inventory')
    devices = []
    seen_instances = set()
    incomplete = False
    for ordinal, row in enumerate(rows):
        if not isinstance(row, dict):
            incomplete = True
            continue
        name = clean_text(row.get('Name'))
        driver = clean_text(row.get('DriverVersion'))
        pnp = clean_pnp_identity(row.get('PNPDeviceID'))
        # A identidade integral é usada apenas para detetar duplicados; nunca é publicada.
        if pnp is not None:
            identity = pnp.lower()
            if identity in seen_instances:
                raise ValueError('identificador de instância gráfica repetido')
            seen_instances.add(identity)
        # A ausência de metadados consultados não equivale a uma observação completa.
        if name is None or driver is None or pnp is None:
            incomplete = True
        # Validar todo o identificador antes de publicar o par VEN/DEV.
        # A instância é opaca e pode conter '&' sem introduzir outro atributo.
        ids = re.fullmatch(
            r'PCI\\VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})'
            r'(?:&(?!(?:VEN|DEV)_)[^&\\]+)*(?:\\[^\\]+)?',
            pnp, flags=re.IGNORECASE,
        ) if pnp is not None else None
        # Dispositivos não PCI são legítimos; um identificador PCI malformado não é.
        if isinstance(pnp, str) and pnp.upper().startswith('PCI\\') and ids is None:
            incomplete = True
        # AdapterRAM é uint32 e pode truncar a capacidade de placas com mais de 4 GiB.
        devices.append({'ordinal': ordinal, 'name': name, 'driver_version': driver,
                        'vendor_id': '0x' + ids[1].lower() if ids else None,
                        'device_id': '0x' + ids[2].lower() if ids else None,
                        'vram_total_bytes': None, 'vram_status': 'unsupported'})
    return {'status': 'partial' if incomplete else 'observed', 'devices': devices}


def windows_system_directory():
    import ctypes

    # Usa o diretório do sistema para não executar um binário encontrado no PATH ou no diretório de trabalho.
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
        payload = capture_probe([str(executable), '-NoProfile', '-NonInteractive',
                                 '-Command', WINDOWS_QUERY], cwd=executable.parent,
                                timeout=15, max_bytes=MAX_OUTPUT)
        return parse_windows_displays(payload)
    except (OSError, AttributeError, subprocess.SubprocessError):
        return {'status': 'unavailable', 'devices': []}
    except (ValueError, RecursionError):
        return {'status': 'invalid', 'devices': []}


def linux_vram(device, root):
    """Lê apenas o contador sysfs do amdgpu; não estima VRAM de outros dispositivos."""
    address = device.get('pci_address')
    if device.get('vendor_id') != '0x1002':
        return {'vram_status': 'unsupported', 'vram_total_bytes': None}
    driver = device.get('driver')
    # Sem identificação do driver não se pode concluir que o contador é
    # incompatível. Não tentar lê-lo até o amdgpu estar identificado.
    if driver is None:
        return {'vram_status': 'unavailable', 'vram_total_bytes': None}
    if driver != 'amdgpu':
        return {'vram_status': 'unsupported', 'vram_total_bytes': None}
    # Validar também o intervalo do dispositivo antes de construir o caminho sysfs.
    if not isinstance(address, str) or not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]', address):
        return {'vram_status': 'invalid', 'vram_total_bytes': None}
    try:
        # Limitar a leitura antes de normalizar espaços ou interpretar o contador.
        with (root / address / 'mem_info_vram_total').open('r', encoding='ascii', newline='') as stream:
            raw = stream.read(MAX_VRAM_TEXT + 1)
        if len(raw) > MAX_VRAM_TEXT:
            return {'vram_status': 'invalid', 'vram_total_bytes': None}
        value = scalar_token(raw)
    except OSError:
        return {'vram_status': 'unavailable', 'vram_total_bytes': None}
    except ValueError:
        return {'vram_status': 'invalid', 'vram_total_bytes': None}
    if not re.fullmatch(r'[0-9]{1,20}', value) or not 0 < int(value) <= MAX_BYTES:
        return {'vram_status': 'invalid', 'vram_total_bytes': None}
    return {'vram_status': 'observed', 'vram_total_bytes': int(value)}


def linux_graphics(pci, root):
    devices = [{**device, **linux_vram(device, root)} for device in pci['devices']]
    status = pci['status']
    # Uma leitura VRAM que falhou não torna toda a enumeração inválida,
    # mas impede classificar a fotografia gráfica como completa.
    if status == 'observed' and any(d['vram_status'] in ('invalid', 'unavailable') for d in devices):
        status = 'partial'
    return {'status': status, 'devices': devices}
