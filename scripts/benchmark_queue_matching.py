"""Benchmark opt-in da correspondência e do percurso offline de filas.

O modo matching mede só a correspondência; pipeline inclui leitura,
descodificação e validação. Nenhum modo mede persistência ou execução.
"""
import argparse
import json
import platform
import statistics
import sys
from pathlib import Path
import tempfile
import time
import tracemalloc

from . import queue_compare as qc, queue_summary as qs
from .benchmark_queue_compare import canonical

STATES = qs.STATES
SCENARIOS = ('identical', 'partial', 'conflicts', 'disjoint', 'interleaved', 'empty')
SIZES = (1, 100, qs.MAX_JOBS)
PIPELINE_SCENARIOS = ('identical', 'partial', 'disjoint')


def baseline_compare(old_jobs, new_jobs, previous_summary, current_summary):
    """Baseline congelada de 272a0b5, com ambos os snapshots validados."""
    pairs = {state: dict.fromkeys(STATES, 0) for state in STATES}
    only_previous = dict.fromkeys(STATES, 0)
    only_current = dict.fromkeys(STATES, 0)
    conflicts_previous = dict.fromkeys(STATES, 0)
    conflicts_current = dict.fromkeys(STATES, 0)
    matched = state_changed = increased = decreased = unchanged = conflicts = 0

    # Ambos os lados estão validados e ordenados por ID. Comparação linear,
    # sem índice adicional e sem interpretar estados como transições reais.
    i = j = 0
    while i < len(old_jobs) and j < len(new_jobs):
        old, new = old_jobs[i], new_jobs[j]
        if old['id'] < new['id']:
            only_previous[old['state']] += 1
            i += 1
            continue
        if new['id'] < old['id']:
            only_current[new['state']] += 1
            j += 1
            continue
        i += 1
        j += 1
        if old['key'] != new['key'] or old['adapter_id'] != new['adapter_id']:
            conflicts += 1
            conflicts_previous[old['state']] += 1
            conflicts_current[new['state']] += 1
            continue
        matched += 1
        pairs[old['state']][new['state']] += 1
        state_changed += int(old['state'] != new['state'])
        if new['attempts'] > old['attempts']:
            increased += 1
        elif new['attempts'] < old['attempts']:
            decreased += 1
        else:
            unchanged += 1
    for index in range(i, len(old_jobs)):
        only_previous[old_jobs[index]['state']] += 1
    for index in range(j, len(new_jobs)):
        only_current[new_jobs[index]['state']] += 1

    return {
        'schema_version': 1,
        'comparison_scope': 'declared_id_key_adapter',
        'same_queue_verified': False,
        'chronology_verified': False,
        'execution_authorized': False,
        'review_verified': False,
        'previous': previous_summary,
        'current': current_summary,
        'matched': matched,
        'state_changed': state_changed,
        'state_unchanged': matched - state_changed,
        'attempts_increased': increased,
        'attempts_decreased': decreased,
        'attempts_unchanged': unchanged,
        'identity_conflicts': conflicts,
        'only_previous': only_previous,
        'only_current': only_current,
        'conflicts_previous': conflicts_previous,
        'conflicts_current': conflicts_current,
        'state_pairs': pairs,
    }



def fixture(ids, *, current=False, conflicts=False, changed=False):
    counts = dict.fromkeys(STATES, 0)
    jobs = []
    for index in ids:
        state = STATES[(index + int(changed)) % len(STATES)]
        key = f'fixture-{index}'
        if current and conflicts and index % 7 == 0:
            key = f'changed-{index}'
        jobs.append({'id': index, 'key': key, 'adapter_id': 'fixture-adapter',
                     'state': state, 'attempts': 1 + int(changed)})
        counts[state] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
            'counts': counts, 'execution_authorized': False, 'review_verified': False}


def snapshots(count, scenario):
    old_ids = range(1, count + 1)
    if scenario == 'identical' or scenario == 'conflicts':
        new_ids = old_ids
    elif scenario == 'partial':
        new_ids = range(1 + count // 4, 1 + count // 4 + count)
    elif scenario == 'disjoint':
        new_ids = range(count + 1, 2 * count + 1)
    elif scenario == 'interleaved':
        old_ids = range(1, 2 * count + 1, 2)
        new_ids = range(2, 2 * count + 1, 2)
    elif scenario == 'empty':
        new_ids = ()
    else:
        raise ValueError('Cenário inválido.')
    return (fixture(old_ids), fixture(new_ids, current=True,
            conflicts=scenario in ('partial', 'conflicts'), changed=scenario != 'identical'))


def benchmark_case(count, scenario, samples=31):
    if (type(count) is not int or not 1 <= count <= qs.MAX_JOBS
            or scenario not in SCENARIOS or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    old, new = snapshots(count, scenario)
    args = old['jobs'], new['jobs'], qs.summarize_queue(old), qs.summarize_queue(new)
    expected = canonical(baseline_compare(*args))
    operations = {'baseline': baseline_compare, 'conservation': qc._compare_validated}
    return {'scenario': scenario, 'previous_jobs': len(args[0]), 'current_jobs': len(args[1]),
            'samples': samples, 'operations': measure(operations, args, expected, samples)}


def measure(operations, args, expected, samples):
    times = {key: [] for key in operations}
    peaks = {}

    def check(result):
        if canonical(result) != expected:
            raise RuntimeError('Correspondência divergente.')

    for operation in operations.values():
        check(operation(*args))
    for index in range(samples):
        keys = tuple(operations)
        if index % 2:
            keys = keys[::-1]
        for key in keys:
            start = time.perf_counter_ns()
            result = operations[key](*args)
            times[key].append(time.perf_counter_ns() - start)
            check(result)
            del result
    for key, operation in operations.items():
        tracemalloc.start()
        try:
            result = operation(*args)
            _, peaks[key] = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        check(result)
        del result
    return {key: {'median_ns': statistics.median(times[key]),
                  'p95_ns': sorted(times[key])[(samples * 95 + 99) // 100 - 1],
                  'peak_traced_bytes': peaks[key]} for key in operations}


def baseline_pipeline(previous_path, current_path):
    """Mesmo percurso de leitura/validação da main, com correspondência congelada."""
    old = qc.decode_snapshot(qc.read_regular_file(previous_path, qs.MAX_QUEUE_INPUT))
    old_summary = qs.summarize_queue(old)
    new = qc.decode_snapshot(qc.read_regular_file(current_path, qs.MAX_QUEUE_INPUT))
    new_summary = qs.summarize_queue(new)
    return baseline_compare(old['jobs'], new['jobs'], old_summary, new_summary)


def benchmark_pipeline_case(count, scenario, samples=9):
    if (type(count) is not int or not 1 <= count <= qs.MAX_JOBS
            or scenario not in PIPELINE_SCENARIOS
            or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    old, new = snapshots(count, scenario)
    expected = canonical(baseline_compare(old['jobs'], new['jobs'],
                         qs.summarize_queue(old), qs.summarize_queue(new)))
    left, right = canonical(old), canonical(new)
    del old, new
    with tempfile.TemporaryDirectory() as directory:
        previous, current = Path(directory) / 'previous', Path(directory) / 'current'
        previous.write_bytes(left)
        current.write_bytes(right)
        operations = measure({'baseline': baseline_pipeline, 'conservation': qc.read_comparison},
                             (previous, current), expected, samples)
    return {'scenario': scenario, 'jobs_per_snapshot': count, 'samples': samples,
            'previous_bytes': len(left), 'current_bytes': len(right), 'operations': operations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=31, choices=range(1, 32))
    parser.add_argument('--mode', choices=('matching', 'pipeline'), default='matching')
    args = parser.parse_args()
    runner, scenarios = ((benchmark_case, SCENARIOS) if args.mode == 'matching' else
                         (benchmark_pipeline_case, PIPELINE_SCENARIOS))
    result = {'schema_version': 1, 'python': platform.python_version(),
              'implementation': platform.python_implementation(), 'os': sys.platform,
              'mode': args.mode, 'cases': [runner(count, scenario, args.samples)
                        for count in SIZES for scenario in scenarios]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
