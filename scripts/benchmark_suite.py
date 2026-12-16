"""Consolidar e comparar benchmarks locais de software sintético.

Não executa comandos recebidos, não consulta serviços e não mede GPU ou ciência.
"""
import argparse
import json
import math
from pathlib import Path
import platform
import re
import sys
import tracemalloc

from . import (benchmark_a2_export as a2, benchmark_exchange_log as exchange,
               benchmark_input as reader, benchmark_queue_compare as comparison,
               benchmark_queue_validation as validation)
from . import benchmark_queue_matching as matching, benchmark_a2_verify as verifier
from .cli_exit import exit_cli, report_error, write_output
from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file

SUITE = 'offline-software-v1'
SUITE_V2 = 'offline-software-v2'
SUITES = (SUITE, SUITE_V2)
MAX_REPORT = 128 * 1024
MAX_METRIC = (1 << 53) - 1
# Contrato da matriz v1: não derivar de limites/predefinições mutáveis dos
# produtores. Uma alteração de dimensão/metodologia exige nova versão.
INPUT_LIMIT = 2_097_152
INPUT_SIZES = (256, 4096, 65536, 1048576, INPUT_LIMIT)
INPUT_FRAGMENT = 997
EXCHANGE_PAIRS = (1, 8, 32)
EXCHANGE_SIZES = (1, 4096, 66560)
QUEUE_SIZES = (1, 100, 10000)
# Dimensões v2 congeladas, independentes das listas dos produtores.
MATCHING_SCENARIOS = ('identical', 'partial', 'conflicts', 'disjoint', 'interleaved', 'empty')
PIPELINE_SCENARIOS = ('identical', 'partial', 'disjoint')
VERIFY_SIZES = (1, 32, 256)
SIZE_LIMITS = {'envelope_bytes': 4_400_000, 'previous_bytes': 3_145_728,
               'current_bytes': 3_145_728, 'package_bytes': 1_048_576}
REVISION = re.compile(r'[0-9a-f]{40}')
ENV_FIELDS = {'python', 'implementation', 'os', 'machine'}
METRICS = {'median_ns', 'peak_traced_bytes'}
REPORT_FIELDS = {'schema_version', 'suite', 'revision_declared', 'samples',
                 'environment', 'cases'}
CASE_FIELDS = {'benchmark', 'result'}


def require(condition):
    if not condition:
        raise ValueError('Relatório de benchmark incoerente.')


def fields(value, expected):
    require(type(value) is dict and value.keys() == expected)


def integer(value, minimum, maximum):
    require(type(value) is int and minimum <= value <= maximum)


def median(value, samples):
    # perf_counter_ns e as medições por chamada são inteiros. Só a mediana
    # de um número par de amostras pode ter uma fração de meio ns.
    require(type(value) in (int, float) and 0 <= value <= MAX_METRIC
            and math.isfinite(value))
    require(value % 1 == 0 or (samples % 2 == 0 and value % 1 == 0.5))


def plan():
    """Matriz fixa v1; nenhum identificador de entrada seleciona código."""
    for fragmented in (False, True):
        for size in INPUT_SIZES:
            yield ('input', reader.benchmark_case, (size, fragmented),
                   {'size_bytes': size, 'fragment_bytes': INPUT_FRAGMENT if fragmented else None,
                    'calls_per_sample': max(1, min(1000, 2 * INPUT_LIMIT // max(size, 1)))},
                   (), ('current',), False)
    for count in EXCHANGE_PAIRS:
        for size in EXCHANGE_SIZES:
            yield ('exchange', exchange.benchmark_case, (count, size),
                   {'pairs': count, 'frame_bytes': size}, ('envelope_bytes',),
                   ('retained', 'pairwise'), False)
    for count in QUEUE_SIZES:
        yield ('queue_compare', comparison.benchmark_case, (count,),
               {'jobs_per_snapshot': count}, ('previous_bytes', 'current_bytes'),
               ('retained', 'single_validation'), True)
    for count in QUEUE_SIZES:
        for distinct in sorted({1, min(32, count), min(129, count), count}):
            yield ('queue_validation', validation.benchmark_case, (count, distinct),
                   {'jobs': count, 'distinct_adapters': distinct}, (),
                   ('uncached', 'cached'), True)
    for count in QUEUE_SIZES:
        yield ('a2_export', a2.benchmark_case, (count,),
               {'jobs_per_snapshot': count}, ('previous_bytes', 'current_bytes', 'package_bytes'),
               ('retained', 'projected'), True)


def plan_for(suite_id):
    """Selecionar explicitamente uma matriz fixa, sem alterar a v1."""
    require(type(suite_id) is str and suite_id in SUITES)
    yield from plan()
    if suite_id == SUITE_V2:
        for count in QUEUE_SIZES:
            for scenario in MATCHING_SCENARIOS:
                yield ('queue_matching', matching.benchmark_case, (count, scenario),
                       {'scenario': scenario, 'previous_jobs': count,
                        'current_jobs': 0 if scenario == 'empty' else count}, (),
                       ('baseline', 'conservation'), True)
        for count in QUEUE_SIZES:
            for scenario in PIPELINE_SCENARIOS:
                yield ('queue_pipeline', matching.benchmark_pipeline_case, (count, scenario),
                       {'scenario': scenario, 'jobs_per_snapshot': count},
                       ('previous_bytes', 'current_bytes'), ('baseline', 'conservation'), True)
        for count in VERIFY_SIZES:
            yield ('a2_verify', verifier.benchmark_case, (count,),
                   {'references_per_manifest': count, 'union_entries': 2 * count},
                   ('package_bytes',), ('baseline', 'borrowed'), True)


def validate_case(case, spec, samples):
    name, _, _, fixed, sizes, operations, p95 = spec
    fields(case, CASE_FIELDS)
    require(case['benchmark'] == name)
    result = case['result']
    metrics = METRICS | ({'p95_ns'} if p95 else set())
    fields(result, set(fixed) | set(sizes) | {'samples'} |
           (metrics if name == 'input' else {'operations'}))
    for key, value in fixed.items():
        require(type(result[key]) is type(value) and result[key] == value)
    integer(result['samples'], samples, samples)
    for key in sizes:
        integer(result[key], 1, SIZE_LIMITS[key])
    measured = {'current': {key: result[key] for key in metrics}} if name == 'input' else result['operations']
    fields(measured, set(operations))
    for values in measured.values():
        fields(values, metrics)
        median(values['median_ns'], samples)
        integer(values['peak_traced_bytes'], 0, MAX_METRIC)
        if p95:
            integer(values['p95_ns'], 0, MAX_METRIC)
            require(values['p95_ns'] >= values['median_ns'])
            if samples == 1:
                require(values['p95_ns'] == values['median_ns'])
    workload = {key: result[key] for key in (*fixed, *sizes, 'samples')}
    return workload, measured


def _validate_report_header(report):
    fields(report, REPORT_FIELDS)
    integer(report['schema_version'], 1, 1)
    require(type(report['suite']) is str and report['suite'] in SUITES)
    require(type(report['revision_declared']) is str
            and REVISION.fullmatch(report['revision_declared']) is not None)
    integer(report['samples'], 1, 31)
    environment = report['environment']
    fields(environment, ENV_FIELDS)
    for value in environment.values():
        require(type(value) is str and 0 < len(value) <= 128 and value.isprintable())
    require(type(report['cases']) is list)


def validate_report(report):
    _validate_report_header(report)
    specs = tuple(plan_for(report['suite']))
    cases = report['cases']
    require(type(cases) is list and len(cases) == len(specs))
    return [validate_case(case, spec, report['samples']) for case, spec in zip(cases, specs)]


def environment():
    return {'python': platform.python_version(), 'implementation': platform.python_implementation(),
            'os': sys.platform, 'machine': platform.machine() or 'unknown'}


def run_suite(revision, samples, suite_id=SUITE):
    integer(samples, 1, 31)
    require(type(suite_id) is str and suite_id in SUITES)
    require(type(revision) is str and REVISION.fullmatch(revision) is not None)
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    # Detetar deriva nas dimensões antes de medir. A leitura limitada usa
    # LIMIT/FRAGMENT internamente, não basta passar a dimensão ao produtor.
    require(reader.LIMIT == INPUT_LIMIT and reader.FRAGMENT == INPUT_FRAGMENT)
    # A matriz e os resultados pertencem exclusivamente a esta invocação.
    # Cada produtor fixo devolve um caso novo, validado antes do seguinte.
    specs = tuple(plan_for(suite_id))
    cases = []
    for spec in specs:
        name, runner, args, *_ = spec
        case = {'benchmark': name, 'result': runner(*args, samples=samples)}
        validate_case(case, spec, samples)
        cases.append(case)
    report = {'schema_version': 1, 'suite': suite_id, 'revision_declared': revision,
              'samples': samples, 'environment': environment(), 'cases': cases}
    _validate_report_header(report)
    require(len(cases) == len(specs))
    return report


def compare_reports(previous, current):
    left, right = validate_report(previous), validate_report(current)
    return _compare_validated_reports(previous, current, left, right)


def _compare_validated_reports(previous, current, left, right):
    """Consumir os resultados da validação integral feita pelo chamador."""
    require(previous['suite'] == current['suite'])
    require(previous['samples'] == current['samples'])
    cases = []
    for index, ((old_work, old_metrics), (new_work, new_metrics)) in enumerate(zip(left, right)):
        require(old_work == new_work)
        changes = {}
        for name, old in old_metrics.items():
            new = new_metrics[name]
            changes[name] = {
                'previous': old, 'current': new,
                'median_speedup': (old['median_ns'] / new['median_ns']
                                   if new['median_ns'] > 0 else None),
                'peak_change_bytes': new['peak_traced_bytes'] - old['peak_traced_bytes'],
            }
        cases.append({'benchmark': previous['cases'][index]['benchmark'],
                      'workload': old_work, 'operations': changes})
    return {'schema_version': 1, 'suite': previous['suite'], 'comparison_scope': 'declared_measurements',
            'same_machine_verified': False, 'revision_verified': False,
            'compute_capabilities_verified': False,
            'environment_labels_equal': previous['environment'] == current['environment'],
            'previous': {key: previous[key] for key in ('revision_declared', 'environment')},
            'current': {key: current[key] for key in ('revision_declared', 'environment')},
            'cases': cases}


def read_report(path):
    payload = read_regular_file(path, MAX_REPORT)
    require(len(payload) <= MAX_REPORT)
    return json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def read_comparison(previous_path, current_path):
    """Validar cada relatório uma vez, preservando a precedência de leitura."""
    previous = read_report(previous_path)
    left = validate_report(previous)
    current = read_report(current_path)
    right = validate_report(current)
    return _compare_validated_reports(previous, current, left, right)


def encode(report):
    payload = (json.dumps(report, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    require(len(payload) <= MAX_REPORT)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run', help='medir a matriz sintética fixa')
    run.add_argument('--revision', required=True, help='SHA declarado do checkout (não verificado)')
    run.add_argument('--samples', type=int, default=9, choices=range(1, 32))
    run.add_argument('--suite', choices=SUITES, default=SUITE,
                     help='matriz explícita; v1 por defeito, v2 inclui os benchmarks recentes')
    compare = commands.add_parser('compare', help='comparar duas suites guardadas')
    compare.add_argument('previous', type=Path)
    compare.add_argument('current', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'run':
            result = run_suite(args.revision, args.samples, args.suite)
        else:
            result = read_comparison(args.previous, args.current)
        output = encode(result)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError, RuntimeError):
        return report_error('Benchmark inválido, incoerente ou divergente.', 2)
    except OSError:
        return report_error('Falha de transporte do benchmark.', 1)
    return write_output(output)


if __name__ == '__main__':
    exit_cli(main())
