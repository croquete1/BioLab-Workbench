"""Catálogo de descritores declarados e matriz numérica offline, sem seleção."""
import argparse
import json
from pathlib import Path

from . import a2_process_limits as process, adapter_resources as resources, hardware_summary as hw
from . import nvidia_summary as nv, nvidia_telemetry as nt
from .cli_exit import exit_cli, report_error
from .local_input import read_regular_file
from .panel_contract import count, fields, require, validate_adapter
from .workspace_output import publish

MAX_ENTRIES = 32
MAX_CATALOG = 128 * 1024
FLAGS = ('artifact_verified', 'resources_reserved', 'execution_authorized', 'review_verified')


def key(descriptor):
    return descriptor['adapter_id'], tuple(map(int, descriptor['adapter_version'].split('.')))


def validate_catalog(data):
    fields(data, {'schema_version', 'format_valid', 'descriptor_count', 'descriptors', *FLAGS})
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['format_valid'] is True and all(data[flag] is False for flag in FLAGS))
    entries = data['descriptors']
    count(data['descriptor_count'], MAX_ENTRIES)
    require(type(entries) is list and 1 <= len(entries) == data['descriptor_count'])
    last = None
    for descriptor in entries:
        validate_adapter(descriptor)
        identity = key(descriptor)
        require(last is None or identity > last)
        last = identity
    return data


def decode_catalog(payload):
    return validate_catalog(resources.decode(payload, MAX_CATALOG))


def build(catalog, inventory, *, inventory_kind='inventory', nvidia=None, free_vram=None):
    """Comparar cada descritor isoladamente com a mesma projeção declarada."""
    validate_catalog(catalog)
    observations = resources._prepare(inventory, inventory_kind, nvidia, free_vram)
    entries = [
        {'adapter_id': item['adapter_id'], 'adapter_version': item['adapter_version'],
         'comparison': resources._build_validated(item, observations)}
        for item in catalog['descriptors']
    ]
    extended = observations.limits is not None or nvidia is not None or free_vram is not None
    return {'schema_version': 2 if extended else 1, 'scope': 'declared_adapter_catalog_resources',
            'descriptor_count': len(entries), 'entries': entries,
            'same_host_verified': False, 'backend_verified': False,
            'device_identity_verified': False, **dict.fromkeys(FLAGS, False)}


def render_text(report):
    rows = ['BioLab Workbench — matriz declarativa de recursos',
            f"Descritores: {report['descriptor_count']}. Ordem de identidade, não preferência.",
            'Cada linha usa a mesma observação guardada, sem acumular pedidos.']
    for entry in report['entries']:
        rows.extend(('', f"{entry['adapter_id']} v{entry['adapter_version']}",
                     resources.render_text(entry['comparison']).rstrip()))
    rows.extend(('', 'Sem seleção, ranking, capacidade efetiva, reserva ou execução.'))
    return '\n'.join(rows) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', required=True, type=Path)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--inventory-kind', choices=process.INVENTORY_KINDS, default='inventory')
    parser.add_argument('--nvidia', type=Path, metavar='FICHEIRO',
                        help='consulta guardada NVIDIA, separada do inventário')
    parser.add_argument('--telemetry', type=Path, metavar='FICHEIRO',
                        help='observação guardada de VRAM livre NVIDIA')
    parser.add_argument('--format', choices=('json', 'text'), default='text')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args(argv)
    try:
        catalog = decode_catalog(read_regular_file(args.catalog, MAX_CATALOG))
        inventory = resources.decode(read_regular_file(args.inventory, hw.MAX_INPUT), hw.MAX_INPUT)
        nvidia = (nv.decode_projection(read_regular_file(args.nvidia, nv.NVIDIA_MAX_INPUT))
                  if args.nvidia is not None else None)
        free = (nt.decode_free_vram(read_regular_file(args.telemetry, nt.MAX_OUTPUT))
                if args.telemetry is not None else None)
        report = build(catalog, inventory, inventory_kind=args.inventory_kind, nvidia=nvidia, free_vram=free)
        output = (render_text(report) if args.format == 'text' else
                  json.dumps(report, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    except OSError:
        return report_error('Falha de leitura de documentos.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Catálogo ou inventário inválido; diagnóstico não produzido.', 2)
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
