"""Conferir coerência declarativa de exportações A2 próprias, sem as abrir.

Não autentica a origem nem recupera inventários, frames ou tarefas originais.
A verificação ZIP estrutural mantém-se independente deste consumidor.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
    from .exchange_summary import validate_summary as validate_exchange
    from .hardware_summary import reject_constant, unique_object, render_summary, validate_summary
    from .local_input import read_regular_file
    from .nvidia_summary import validate_summary as validate_nvidia_summary
    from .metadata_html import render_report
    from .metadata_package import INSTRUCTIONS
    from .package_format import MAX_PACKAGE_BYTES
    from .package_verify import verify_package
    from .panel_contract import count, fields, require, validate_adapter, validate_comparison, validate_references
    from .queue_summary import MAX_ATTEMPTS, MAX_JOBS, NEEDS_ATTEMPT, STATES
else:
    from cli_exit import exit_cli, report_error, write_output
    from exchange_summary import validate_summary as validate_exchange
    from hardware_summary import reject_constant, unique_object, render_summary, validate_summary
    from local_input import read_regular_file
    from nvidia_summary import validate_summary as validate_nvidia_summary
    from metadata_html import render_report
    from metadata_package import INSTRUCTIONS
    from package_format import MAX_PACKAGE_BYTES
    from package_verify import verify_package
    from panel_contract import count, fields, require, validate_adapter, validate_comparison, validate_references
    from queue_summary import MAX_ATTEMPTS, MAX_JOBS, NEEDS_ATTEMPT, STATES

BASE_FIELDS = {'schema_version', 'references', 'comparison', 'inventory_summary',
               'content_verified', 'review_verified', 'compute_capabilities_verified'}
OPTIONAL = {'adapter', 'queue_summary', 'queue_comparison', 'exchange_summary', 'nvidia_summary',
            'inventory_details'}
SUMMARY_FLAGS = ('snapshot_verified', 'execution_authorized', 'review_verified')
SUMMARY_FIELDS = {'schema_version', 'job_count', 'counts', 'total_attempts',
                  'exhausted_queued', 'exhausted_interrupted', 'fifo_head_exhausted',
                  *SUMMARY_FLAGS}
COMPARISON_FLAGS = ('same_queue_verified', 'chronology_verified',
                    'execution_authorized', 'review_verified')
COMPARISON_COUNTS = ('matched', 'state_changed', 'state_unchanged', 'attempts_increased',
                     'attempts_decreased', 'attempts_unchanged', 'identity_conflicts')
STATE_MAPS = ('only_previous', 'only_current', 'conflicts_previous', 'conflicts_current')
COMPARISON_FIELDS = {'schema_version', 'comparison_scope', 'previous', 'current',
                     'state_pairs', *COMPARISON_FLAGS, *COMPARISON_COUNTS, *STATE_MAPS}


def version_and_flags(data, flags):
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    for flag in flags:
        require(data[flag] is False)


def state_counts(data, maximum):
    fields(data, set(STATES))
    for value in data.values():
        count(value, maximum)


def validate_queue_summary(data):
    fields(data, SUMMARY_FIELDS)
    version_and_flags(data, SUMMARY_FLAGS)
    jobs = data['job_count']
    count(jobs, MAX_JOBS)
    counts = data['counts']
    state_counts(counts, jobs)
    require(sum(counts.values()) == jobs)
    eq, ei = data['exhausted_queued'], data['exhausted_interrupted']
    count(eq, counts['queued'])
    count(ei, counts['interrupted'])
    head = data['fifo_head_exhausted']
    if not counts['queued']:
        require(head is None)
    else:
        require(type(head) is bool)
        require(not head or eq > 0)
        require(head or eq < counts['queued'])
    total = data['total_attempts']
    count(total, jobs * MAX_ATTEMPTS)
    # Os interrompidos esgotados já pertencem a NEEDS_ATTEMPT.
    minimum = sum(counts[state] for state in NEEDS_ATTEMPT)
    minimum += eq * MAX_ATTEMPTS + ei * (MAX_ATTEMPTS - 1)
    # Os queued/interrupted não esgotados têm no máximo MAX_ATTEMPTS-1.
    maximum = jobs * MAX_ATTEMPTS - counts['queued'] + eq - counts['interrupted'] + ei
    require(minimum <= total <= maximum)


def validate_queue_comparison(data):
    fields(data, COMPARISON_FIELDS)
    version_and_flags(data, COMPARISON_FLAGS)
    require(data['comparison_scope'] == 'declared_id_key_adapter')
    previous, current = data['previous'], data['current']
    validate_queue_summary(previous)
    validate_queue_summary(current)
    maximum = min(previous['job_count'], current['job_count'])
    for name in COMPARISON_COUNTS:
        count(data[name], maximum)
    for name in STATE_MAPS:
        state_counts(data[name], MAX_JOBS)
    matrix = data['state_pairs']
    fields(matrix, set(STATES))
    for row in matrix.values():
        state_counts(row, maximum)
    matched = sum(sum(row.values()) for row in matrix.values())
    unchanged = sum(matrix[state][state] for state in STATES)
    require(data['matched'] == matched and data['state_unchanged'] == unchanged)
    require(data['state_changed'] == matched - unchanged)
    require(sum(data[name] for name in ('attempts_increased', 'attempts_decreased',
                                        'attempts_unchanged')) == matched)
    for side in ('previous', 'current'):
        require(sum(data['conflicts_' + side].values()) == data['identity_conflicts'])
        for state in STATES:
            paired = (sum(matrix[state].values()) if side == 'previous'
                      else sum(row[state] for row in matrix.values()))
            require(paired + data['only_' + side][state] + data['conflicts_' + side][state]
                    == data[side]['counts'][state])


def validate_model(data):
    require(type(data) is dict)
    require(BASE_FIELDS <= data.keys() <= BASE_FIELDS | OPTIONAL)
    version_and_flags(data, ('content_verified', 'review_verified', 'compute_capabilities_verified'))
    validate_references(data['references'])
    validate_comparison(data['comparison'])
    declared = {entry['identifier']: entry['sha256']
                for entry in data['references']['references']}
    current = {entry['identifier']: entry['current_sha256']
               for entry in data['comparison']['entries'] if entry['current_sha256'] is not None}
    require(declared == current)
    # A projeção textual não contém o inventário bruto. Não a interpretar
    # como evidência de hardware nem alegar que foi gerada a partir dele.
    require(type(data['inventory_summary']) is str and bool(data['inventory_summary']))
    if 'inventory_details' in data:
        projection = validate_summary(data['inventory_details'])
        require(data['inventory_summary'] == render_summary(projection))
    if 'adapter' in data:
        validate_adapter(data['adapter'])
    if 'exchange_summary' in data:
        validate_exchange(data['exchange_summary'])
    if 'nvidia_summary' in data:
        validate_nvidia_summary(data['nvidia_summary'])
    if 'queue_summary' in data:
        validate_queue_summary(data['queue_summary'])
    if 'queue_comparison' in data:
        require('queue_summary' in data)
        validate_queue_comparison(data['queue_comparison'])
        require(data['queue_summary'] == data['queue_comparison']['current'])


def verify_json(payload):
    """Validar a projeção disponível, não a verdade das observações."""
    try:
        require(len(payload) <= MAX_PACKAGE_BYTES)
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        validate_model(data)
        canonical = (json.dumps(data, ensure_ascii=False, sort_keys=True,
                                separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
        require(canonical == payload)
        return data
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Relatório A2 inválido ou incoerente.') from error


def verified_zip_model(payload):
    """Conferir integridade e representações antes de devolver o modelo."""
    try:
        verify_package(payload, 'metadata')
        with ZipFile(BytesIO(payload)) as archive:
            require(archive.read('LEIA-ME.txt') == INSTRUCTIONS.encode('utf-8'))
            model = verify_json(archive.read('relatorio.json'))
            require(archive.read('relatorio.html') == render_report(model).encode('utf-8'))
        return model
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError,
            OSError, RuntimeError) as error:
        raise ValueError('Relatório A2 inválido ou incoerente.') from error


def verify_zip(payload):
    """Preservar a API de conferência sem devolver dados."""
    verified_zip_model(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('json', 'zip'))
    parser.add_argument('input', type=Path, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        payload = read_regular_file(args.input, MAX_PACKAGE_BYTES)
        if args.kind == 'json':
            verify_json(payload)
        else:
            verify_zip(payload)
    except ValueError:
        return report_error('Relatório A2 inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(('Projeção A2 coerente com o contrato verificado; origem, '
                         'inventário bruto, conteúdo e execução não verificados.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
