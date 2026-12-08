"""Compara dois inventários declarados v6; não recolhe novas observações."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from .cli_exit import exit_cli, report_error
    from .local_input import read_regular_file
    from .hardware_summary import MAX_INPUT, reject_constant, summarize, unique_object
else:
    from cli_exit import exit_cli, report_error
    from local_input import read_regular_file
    from hardware_summary import MAX_INPUT, reject_constant, summarize, unique_object

MAX_ENVELOPE = 2 * MAX_INPUT
FIELDS = {
    'cpu': ('logical_count', 'process_logical_count', 'process_count_source'),
    'cpu_topology': ('status', 'online_logical_count', 'reported_core_group_count'),
    'memory': ('status', 'total_bytes', 'available_bytes'),
    'storage': ('status', 'total_bytes', 'used_bytes', 'available_bytes'),
}
VRAM_STATES = ('observed', 'unavailable', 'unsupported', 'invalid')


def project_inventory(data):
    """Usar a validação do consumidor existente antes de selecionar campos."""
    summarize(data)
    result = {section: {key: data[section][key] for key in fields}
              for section, fields in FIELDS.items()}
    graphics = data['graphics']
    # Não identificar dispositivos por ordinal nem somar VRAM. Um inventário
    # parcial descreve apenas os registos recebidos, não o hardware completo.
    available = graphics['status'] in ('observed', 'partial')
    counts = dict.fromkeys(VRAM_STATES, 0)
    for device in graphics['devices']:
        counts[device['vram_status']] += 1
    result['graphics'] = {
        'status': graphics['status'],
        'received_records': len(graphics['devices']) if available else None,
        **{f'vram_{state}_records': counts[state] if available else None
           for state in VRAM_STATES},
    }
    return result


def compare_value(previous, current):
    # Mesmo dois valores nulos não demonstram igualdade de uma observação.
    state = ('unknown' if previous is None or current is None
             else 'unchanged' if previous == current else 'changed')
    return {'previous': previous, 'current': current, 'state': state}


def build_comparison(data):
    if (type(data) is not dict or data.keys() != {'schema_version', 'previous', 'current'}
            or type(data['schema_version']) is not int or data['schema_version'] != 1):
        raise ValueError('Contrato de comparação não suportado.')
    previous = project_inventory(data['previous'])
    current = project_inventory(data['current'])
    sections = {
        section: {key: compare_value(value, current[section][key])
                  for key, value in values.items()}
        for section, values in previous.items()
    }
    return {
        'schema_version': 1,
        'inventory_schema_version': 6,
        'comparison_scope': 'declared_fields_only',
        'storage_scope': 'working_directory',
        'same_host_verified': False,
        'same_storage_verified': False,
        'device_identity_verified': False,
        'compute_capabilities_verified': False,
        'sections': sections,
    }


def parse_comparison(payload, *, current_payload=None):
    if len(payload) + (len(current_payload) if current_payload is not None else 0) > MAX_ENVELOPE:
        raise ValueError('Comparação demasiado extensa.')
    try:
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        if current_payload is not None:
            # Os ficheiros contêm inventários, não um envelope nem caminhos a seguir.
            current = json.loads(current_payload.decode('utf-8'), object_pairs_hook=unique_object,
                                 parse_constant=reject_constant)
            data = {'schema_version': 1, 'previous': data, 'current': current}
        result = build_comparison(data)
        return (json.dumps(result, ensure_ascii=False, sort_keys=True,
                           separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Inventários inválidos ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, metavar='FICHEIRO',
                        help='inventário anterior guardado')
    parser.add_argument('--current', type=Path, metavar='FICHEIRO',
                        help='inventário atual guardado')
    args = parser.parse_args()
    if (args.previous is None) != (args.current is None):
        parser.error('--previous e --current devem ser usados em conjunto')
    try:
        if args.previous is None:
            output = parse_comparison(sys.stdin.buffer.read(MAX_ENVELOPE + 1))
        else:
            # Não consultar stdin neste modo; o limite é comum aos dois ficheiros.
            previous = read_regular_file(args.previous, MAX_ENVELOPE)
            if len(previous) > MAX_ENVELOPE:
                raise ValueError('Comparação demasiado extensa.')
            current = read_regular_file(args.current, MAX_ENVELOPE - len(previous))
            output = parse_comparison(previous, current_payload=current)
    except ValueError:
        return report_error('Inventários inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    try:
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
    except OSError:
        return report_error('Falha de escrita.', 1)
    return 0


if __name__ == '__main__':
    exit_cli(main())
