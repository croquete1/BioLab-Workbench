"""Benchmark opt-in da comparação local de snapshots sintéticos.

Compara leitura, decode, validação e comparação; não inicia tarefas.
"""
import argparse
import json
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc

from . import queue_compare as qc, queue_summary as qs

SIZES = (1, 100, qs.MAX_JOBS)
SAMPLES = 31


def retained_comparison(previous_path, current_path):
    """Caminho anterior da CLI: manter bytes e validar o anterior duas vezes."""
    previous = qc.read_regular_file(previous_path, qs.MAX_QUEUE_INPUT)
    old = qc.decode_snapshot(previous)
    qc.summarize_queue(old)
    current = qc.read_regular_file(current_path, qs.MAX_QUEUE_INPUT)
    return qc.compare_snapshots(old, qc.decode_snapshot(current))


def fixture(count, offset, current):
    jobs = []
    counts = dict.fromkeys(qs.STATES, 0)
    for job_id in range(1 + offset, 1 + offset + count):
        state = qs.STATES[(job_id + int(current)) % len(qs.STATES)]
        key = f'fixture-{job_id:055d}'
        if current and job_id % 7 == 0:
            key = 'changed-' + key[8:]
        jobs.append({'id': job_id, 'key': key, 'adapter_id': 'a' * 64,
                     'state': state, 'attempts': 1 + int(current)})
        counts[state] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
            'counts': counts, 'execution_authorized': False, 'review_verified': False}


def canonical(data):
    return (json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
            + '\n').encode('utf-8')


def benchmark_case(count, samples=SAMPLES):
    if (type(count) is not int or not 1 <= count <= qs.MAX_JOBS
            or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    offset = count // 4
    old, new = fixture(count, 0, False), fixture(count, offset, True)
    expected = qc.compare_snapshots(old, new)
    conflicts = count // 7 - offset // 7
    if (expected['identity_conflicts'] != conflicts
            or expected['matched'] != count - offset - conflicts
            or sum(expected['only_previous'].values()) != offset
            or sum(expected['only_current'].values()) != offset):
        raise RuntimeError('Fixture incoerente.')
    expected_bytes = canonical(expected)
    left, right = canonical(old), canonical(new)
    del old, new, expected
    operations = {'retained': retained_comparison, 'single_validation': qc.read_comparison}
    times = {key: [] for key in operations}
    peaks = {}

    def check(result):
        if canonical(result) != expected_bytes:
            raise RuntimeError('Comparação divergente.')

    with tempfile.TemporaryDirectory() as directory:
        previous, current = (Path(directory) / name for name in ('previous', 'current'))
        previous.write_bytes(left)
        current.write_bytes(right)
        for operation in operations.values():
            check(operation(previous, current))
        for index in range(samples):
            keys = tuple(operations)
            if index % 2:
                keys = keys[::-1]
            for key in keys:
                start = time.perf_counter_ns()
                result = operations[key](previous, current)
                times[key].append(time.perf_counter_ns() - start)
                check(result)
                del result
        for key, operation in operations.items():
            tracemalloc.start()
            try:
                result = operation(previous, current)
                _, peaks[key] = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            check(result)
            del result
    return {'jobs_per_snapshot': count, 'samples': samples,
            'previous_bytes': len(left), 'current_bytes': len(right),
            'operations': {
                key: {'median_ns': statistics.median(times[key]),
                      'p95_ns': sorted(times[key])[(samples * 95 + 99) // 100 - 1],
                      'peak_traced_bytes': peaks[key]} for key in operations}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=SAMPLES, choices=range(1, 32))
    args = parser.parse_args()
    result = {'schema_version': 1, 'python': platform.python_version(),
              'implementation': platform.python_implementation(), 'os': sys.platform,
              'cases': [benchmark_case(count, args.samples) for count in SIZES]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
