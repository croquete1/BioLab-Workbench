"""Conferir a coerência declarativa de comparações de hardware guardadas."""
import argparse
import json
from pathlib import Path

from . import hardware_compare as comparison, hardware_summary as hardware
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .panel_contract import count, fields, require

MAX_INPUT = 128 * 1024
MAX_RECORDS = 256
FLAGS = ('same_host_verified', 'same_storage_verified',
         'device_identity_verified', 'compute_capabilities_verified')
GRAPHICS = ('status', 'received_records',
            *(f'vram_{state}_records' for state in comparison.VRAM_STATES))
SECTIONS = {**comparison.FIELDS, 'graphics': GRAPHICS}
BASE_FIELDS = {'schema_version', 'inventory_schema_version', 'comparison_scope',
               'storage_scope', 'sections', *FLAGS}
SIDES = ('previous', 'current')


def check_cell(cell):
    fields(cell, {'previous', 'current', 'state'})
    require(type(cell['state']) is str and cell == comparison.compare_value(
        cell['previous'], cell['current']))


def check_projection(side):
    # Reutilizar apenas os invariantes escalares do resumo. A secção
    # gráfica vazia é um argumento interno de validação, não uma observação
    # reconstruída. Os agregados gráficos reais são conferidos abaixo.
    hardware.validate_inventory({
        'schema_version': 6, 'compute_capabilities_verified': False,
        **{section: side[section] for section in comparison.FIELDS},
        'graphics': {'status': 'observed', 'devices': []},
    })
    graphics = side['graphics']
    state = graphics['status']
    require(type(state) is str and state in
            ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'))
    totals = [graphics[key] for key in GRAPHICS[2:]]
    if state not in ('observed', 'partial'):
        require(graphics['received_records'] is None and all(value is None for value in totals))
        return
    received = graphics['received_records']
    count(received, MAX_RECORDS)
    for value in totals:
        count(value, received)
    require(sum(totals) == received)
    if state == 'observed':
        require(graphics['vram_unavailable_records'] == graphics['vram_invalid_records'] == 0)


def validate_report(data):
    require(type(data) is dict)
    require(data.keys() in (BASE_FIELDS, BASE_FIELDS | {'vram_distribution'}))
    require(type(data['schema_version']) is int and data['schema_version'] == 1
            and type(data['inventory_schema_version']) is int
            and data['inventory_schema_version'] == 6)
    require(data['comparison_scope'] == 'declared_fields_only'
            and data['storage_scope'] == 'working_directory')
    for flag in FLAGS:
        require(data[flag] is False)
    sections = data['sections']
    fields(sections, set(SECTIONS))
    projections = {side: {} for side in SIDES}
    for section, keys in SECTIONS.items():
        fields(sections[section], set(keys))
        for key in keys:
            check_cell(sections[section][key])
        for side in SIDES:
            projections[side][section] = {key: sections[section][key][side] for key in keys}
    # O âmbito de disco pertence ao cabeçalho, não à tabela de comparação.
    for side in SIDES:
        projections[side]['storage']['scope'] = data['storage_scope']
        check_projection(projections[side])
    if 'vram_distribution' in data:
        rows = data['vram_distribution']
        require(type(rows) is list and len(rows) <= 2 * MAX_RECORDS)
        observed = {side: projections[side]['graphics']['vram_observed_records'] for side in SIDES}
        sums = dict.fromkeys(SIDES, 0)
        last = 0
        for row in rows:
            fields(row, {'vram_total_bytes', 'previous', 'current', 'state'})
            size = row['vram_total_bytes']
            require(type(size) is int and last < size <= hardware.MAX_UINT64)
            last = size
            check_cell({key: row[key] for key in ('previous', 'current', 'state')})
            require(any(type(row[side]) is int and row[side] > 0 for side in SIDES))
            for side in SIDES:
                value = row[side]
                if observed[side] is None:
                    require(value is None)
                else:
                    count(value, observed[side])
                    sums[side] += value
        require(all(sums[side] == (observed[side] or 0) for side in SIDES))
    return data


def decode_report(payload):
    try:
        require(type(payload) is bytes and len(payload) <= MAX_INPUT)
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=hardware.unique_object,
                          parse_constant=hardware.reject_constant)
        return validate_report(data)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Comparação de hardware inválida ou incoerente.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        decode_report(read_regular_file(args.input, MAX_INPUT))
    except ValueError:
        return report_error('Comparação de hardware inválida ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(('Comparação declarativa coerente; inventários originais, origem, '
                         'identidade, cronologia e capacidade de cálculo não verificados.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
