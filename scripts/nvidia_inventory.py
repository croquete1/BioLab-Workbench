"""Consulta opcional de inventário NVIDIA, sem iniciar cargas de cálculo."""
import argparse
import csv
from pathlib import Path
import platform
import re
import subprocess

if __package__:
    from .cli_exit import exit_cli, write_inventory_json
    from .probe_capture import capture_probe
else:
    from cli_exit import exit_cli, write_inventory_json
    from probe_capture import capture_probe

MAX_OUTPUT = 65536
MAX_DEVICES = 256
# Valor ausente. Os drivers mais antigos escrevem [Not Supported] em vez de [N/A].
UNKNOWN = ('N/A', '[N/A]', '[Not Supported]')
MAX_MIB = ((1 << 64) - 1) // (1024 ** 2)
QUERY = ('--query-gpu=pci.bus_id,memory.total,driver_version',
         '--format=csv,noheader,nounits')


def result(status, devices=None):
    return {'schema_version': 1, 'source': 'nvidia-smi', 'status': status,
            'devices': [] if devices is None else devices,
            'compute_capabilities_verified': False}


def parse_inventory(payload):
    """Interpreta valores reportados pelo driver, sem estimar memória utilizável."""
    if len(payload) > MAX_OUTPUT:
        raise ValueError('resposta demasiado extensa')
    devices = []
    seen = set()
    partial = False
    try:
        # A consulta fixa devolve um dispositivo por linha física. Não permitir
        # que o leitor CSV una linhas citadas ou que strip() oculte controlos.
        text = payload.decode('ascii').replace('\r\n', '\n')
        if re.search(r'[^\x20-\x7e\t\n]', text):
            raise ValueError('carácter inválido na resposta NVIDIA')
        lines = text.split('\n')
        if lines[-1] == '':
            lines.pop()
        for line in lines:
            row = next(csv.reader([line], strict=True))
            if len(row) != 3 or len(devices) >= MAX_DEVICES:
                raise ValueError('registo NVIDIA inválido')
            address, memory, driver = (field.strip(' \t') for field in row)
            match = re.fullmatch(r'([0-9a-fA-F]{4}|[0-9a-fA-F]{8}):([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\.([0-7])', address)
            if not match or int(match[3], 16) > 31:
                raise ValueError('endereço PCI inválido')
            address = f'{int(match[1], 16):08x}:{match[2].lower()}:{match[3].lower()}.{match[4]}'
            if address in seen:
                raise ValueError('endereço PCI duplicado')
            seen.add(address)
            if memory in UNKNOWN:
                total = None
                partial = True
            elif re.fullmatch(r'[0-9]{1,20}', memory) and 0 < int(memory) <= MAX_MIB:
                total = int(memory) * 1024 ** 2
            else:
                raise ValueError('memória NVIDIA inválida')
            if driver in UNKNOWN:
                driver = None
                partial = True
            elif not re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,5}', driver) or len(driver) > 64:
                raise ValueError('versão de driver inválida')
            devices.append({'pci_address': address, 'vram_total_bytes': total,
                            'driver_version': driver})
    except (csv.Error, UnicodeError) as error:
        raise ValueError('resposta NVIDIA inválida') from error
    return result('partial' if partial else 'observed', devices)


def system_executable(system):
    # Não procurar executáveis no PATH nem aceitar comandos fornecidos pelo utilizador.
    if system == 'Linux':
        return Path('/usr/bin/nvidia-smi')
    if system == 'Windows':
        if __package__:
            from .graphics_inventory import windows_system_directory
        else:
            from graphics_inventory import windows_system_directory
        return windows_system_directory() / 'nvidia-smi.exe'
    return None


def inventory():
    try:
        executable = system_executable(platform.system())
        if executable is None:
            return result('unsupported')
        if not executable.is_absolute() or not executable.is_file():
            return result('unavailable')
        # Consulta fixa de leitura; sem shell, sem instalação e sem alterar configurações.
        payload = capture_probe([str(executable), *QUERY], cwd=executable.parent,
                                timeout=10, max_bytes=MAX_OUTPUT)
        return parse_inventory(payload)
    except (OSError, AttributeError, subprocess.SubprocessError):
        return result('unavailable')
    except ValueError:
        return result('invalid')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    return write_inventory_json(inventory())


if __name__ == '__main__':
    exit_cli(main())
