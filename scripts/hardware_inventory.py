"""Inventário local de hardware; exclusivamente de leitura, sem cargas de cálculo."""
import argparse
from itertools import islice
import os
import platform
import re
import shutil
import sys
from pathlib import Path

if __package__:
    from . import cpu_topology, graphics_inventory
    from .cli_exit import exit_cli, write_inventory_json
    from .sysfs_text import scalar_token
else:
    import cpu_topology
    from cli_exit import exit_cli, write_inventory_json
    import graphics_inventory
    from sysfs_text import scalar_token


SCHEMA_VERSION = 6
MAX_BYTES = (1 << 64) - 1
MAX_MEMINFO_TEXT = 65536
MAX_PCI_ATTRIBUTE_TEXT = 64
MAX_PCI_ENTRIES = 65536
MAX_DISPLAY_DEVICES = 256


def read_bounded_ascii(path, limit):
    """Limita a leitura antes de normalizar ou interpretar valores do kernel."""
    with path.open('r', encoding='ascii', newline='') as stream:
        text = stream.read(limit + 1)
    if len(text) > limit:
        raise ValueError('resposta de inventário demasiado extensa')
    return text


def parse_meminfo(text):
    if len(text) > MAX_MEMINFO_TEXT:
        raise ValueError('inventário de memória demasiado extenso')
    # Só LF/CRLF são separadores válidos; splitlines() também aceita controlos.
    text = text.replace('\r\n', '\n')
    if re.search(r'[^\x20-\x7e\t\n]', text):
        raise ValueError('separador ou carácter de memória inválido')
    values = {}
    for line in text.split('\n'):
        key, separator, raw = line.partition(':')
        if key not in ('MemTotal', 'MemAvailable'):
            # Reconhecer a fronteira do nome antes do delimitador, mesmo quando
            # este é inválido (por exemplo, '='). Não confundir nomes distintos
            # do kernel, que podem incluir letras, números, '_' ou parênteses.
            if re.match(r'[ \t]*(?:MemTotal|MemAvailable)(?=[^A-Za-z0-9_()]|$)', line):
                raise ValueError('campo de memória malformado')
            continue
        match = re.fullmatch(r'[ \t]+([0-9]{1,20}) kB[ \t]*', raw)
        if not separator or not match or key in values:
            raise ValueError('malformed or duplicate memory field')
        value = int(match[1]) * 1024
        if value > MAX_BYTES:
            raise ValueError('memory value exceeds uint64')
        values[key] = value
    total = values.get('MemTotal')
    available = values.get('MemAvailable')
    if not total or (available is not None and available > total):
        raise ValueError('invalid memory inventory')
    return {'total_bytes': total, 'available_bytes': available}


def windows_memory():
    import ctypes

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
    if not query(ctypes.byref(status)):
        raise OSError('consulta de memória indisponível')
    # Uma resposta bem-sucedida mas incoerente é inválida, não indisponível.
    if not status.total_phys or status.avail_phys > status.total_phys:
        raise ValueError('inventário de memória inválido')
    return {'total_bytes': status.total_phys, 'available_bytes': status.avail_phys}


def linux_display_devices(root):
    """Lista dispositivos PCI de visualização, não aceleradores de cálculo verificados."""
    devices = []
    seen_addresses = set()
    incomplete = False
    try:
        # Concluir e limitar a enumeração antes de ler atributos. No sysfs,
        # todos os caminhos partilham a raiz: ordenar strings preserva a
        # ordem POSIX sem manter um objeto Path por entrada.
        with os.scandir(root) as iterator:
            entries = [entry.path for entry in islice(iterator, MAX_PCI_ENTRIES + 1)]
        if len(entries) > MAX_PCI_ENTRIES:
            return {'status': 'invalid', 'devices': []}
        # Preservar a ordenação Path nas fixtures Windows (case-insensitive).
        entries.sort(key=Path if os.name == 'nt' else None)
    except OSError:
        return {'status': 'unavailable', 'devices': []}
    for path in entries:
        entry = Path(path)
        try:
            kind = scalar_token(read_bounded_ascii(entry / 'class', MAX_PCI_ATTRIBUTE_TEXT))
            if not re.fullmatch(r'0x[0-9a-fA-F]{6}', kind):
                raise ValueError('invalid PCI class')
            if not kind.lower().startswith('0x03'):
                continue
            vendor = scalar_token(read_bounded_ascii(entry / 'vendor', MAX_PCI_ATTRIBUTE_TEXT)).lower()
            device = scalar_token(read_bounded_ascii(entry / 'device', MAX_PCI_ATTRIBUTE_TEXT)).lower()
            if not all(re.fullmatch(r'0x[0-9a-f]{4}', value) for value in (vendor, device)):
                raise ValueError('invalid PCI identifier')
            # O campo de dispositivo PCI tem cinco bits (00–1f); não publicar endereços impossíveis.
            address = entry.name.lower()
            if not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]', address):
                address = None
                incomplete = True
            elif address in seen_addresses:
                # Não contar duas vezes a mesma identidade PCI normalizada.
                return {'status': 'invalid', 'devices': []}
            else:
                seen_addresses.add(address)
            driver = None
            try:
                name = (entry / 'driver').readlink().name
                if re.fullmatch(r'[A-Za-z0-9_-]{1,128}', name):
                    driver = name
            except OSError:
                pass
            # Não devolver uma seleção arbitrária de dispositivos se a resposta exceder o limite.
            if len(devices) >= MAX_DISPLAY_DEVICES:
                return {'status': 'invalid', 'devices': []}
            devices.append({'vendor_id': vendor, 'device_id': device,
                            'pci_address': address, 'driver': driver})
        except (OSError, ValueError):
            incomplete = True
    return {'status': 'partial' if incomplete else 'observed', 'devices': devices}


def positive_count(value):
    # O resumo v1 aceita apenas contagens positivas representáveis em uint64.
    return value if type(value) is int and 0 < value <= MAX_BYTES else None


def cpu_count_override_possible():
    """Deteta configuração visível que pode substituir as contagens do interpretador."""
    if sys.version_info < (3, 13):
        return False
    options = getattr(sys, '_xoptions', {})
    # -X cpu_count tem precedência. 'default' não substitui a contagem.
    # Não publicar o valor configurado nem confundi-lo com hardware observado.
    if 'cpu_count' in options:
        return options['cpu_count'] != 'default'
    if sys.flags.ignore_environment:
        return False
    return os.environ.get('PYTHON_CPU_COUNT', '') not in ('', 'default')


def cpu_inventory():
    logical = None
    override = cpu_count_override_possible()
    if not override:
        try:
            logical = positive_count(os.cpu_count())
        except (OSError, NotImplementedError):
            pass
    usable = None
    source = None
    # Ambas as APIs Python podem devolver o mesmo valor imposto. A afinidade
    # consultada diretamente é independente dessa substituição.
    process_count = getattr(os, 'process_cpu_count', None) if not override else None
    if process_count is not None:
        try:
            usable = positive_count(process_count())
        except (OSError, NotImplementedError):
            pass
        if usable is not None:
            source = 'os.process_cpu_count'
    if usable is None and hasattr(os, 'sched_getaffinity'):
        try:
            usable = positive_count(len(os.sched_getaffinity(0)))
        except (OSError, NotImplementedError):
            pass
        if usable is not None:
            source = 'os.sched_getaffinity'
    # As consultas não são atómicas. Uma contagem utilizável superior à total
    # não permite identificar qual das duas observações ficou desatualizada.
    if logical is not None and usable is not None and usable > logical:
        logical = usable = source = None
    return {'logical_count': logical, 'process_logical_count': usable,
            'process_count_source': source}


def storage_inventory():
    """Observa o sistema de ficheiros de trabalho sem divulgar o caminho local."""
    result = {'scope': 'working_directory', 'status': 'unavailable',
              'total_bytes': None, 'used_bytes': None, 'available_bytes': None}
    try:
        usage = shutil.disk_usage(Path.cwd())
    except (OSError, NotImplementedError):
        return result
    values = (usage.total, usage.used, usage.free)
    if (any(type(value) is not int or not 0 <= value <= MAX_BYTES for value in values)
            or not usage.total or usage.used + usage.free > usage.total):
        return {**result, 'status': 'invalid'}
    return {**result, 'status': 'observed', 'total_bytes': usage.total,
            'used_bytes': usage.used, 'available_bytes': usage.free}


def inventory():
    system = platform.system()
    memory = {'total_bytes': None, 'available_bytes': None}
    memory_status = 'unavailable' if system in ('Linux', 'Windows') else 'unsupported'
    try:
        if system == 'Linux':
            memory = parse_meminfo(read_bounded_ascii(Path('/proc/meminfo'), MAX_MEMINFO_TEXT))
        elif system == 'Windows':
            memory = windows_memory()
        if memory['total_bytes'] is not None:
            memory_status = 'observed' if memory['available_bytes'] is not None else 'partial'
    except ValueError:
        memory_status = 'invalid'
    except (OSError, AttributeError):
        pass
    displays = linux_display_devices(Path('/sys/bus/pci/devices')) if system == 'Linux' else {
        'status': 'unsupported', 'devices': []}
    if system == 'Linux':
        graphics = graphics_inventory.linux_graphics(displays, Path('/sys/bus/pci/devices'))
    elif system == 'Windows':
        graphics = graphics_inventory.windows_displays()
    else:
        graphics = {'status': 'unsupported', 'devices': []}
    return {
        'schema_version': SCHEMA_VERSION,
        'os': system,
        'architecture': platform.machine(),
        'cpu': cpu_inventory(),
        'cpu_topology': cpu_topology.inventory(system),
        'memory': {'status': memory_status, **memory},
        'pci_display': displays,
        'graphics': graphics,
        'storage': storage_inventory(),
        'compute_capabilities_verified': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--process-limits', action='store_true',
                        help='Envolver o inventário v6 com os limites visíveis do grupo do processo.')
    args = parser.parse_args()
    if args.process_limits:
        if __package__:
            from . import process_limits
        else:
            import process_limits
        return write_inventory_json(process_limits.collect(inventory))
    return write_inventory_json(inventory())


if __name__ == '__main__':
    exit_cli(main())
