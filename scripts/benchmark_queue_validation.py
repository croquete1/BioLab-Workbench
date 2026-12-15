"""Benchmark opt-in de validação integral de snapshots sintéticos.

Compara a validação de cada identidade de adaptador com cache local limitada.
Não mede descodificação JSON, I/O, processos, RSS ou trabalho científico.
"""
import argparse
import json
import platform
import statistics
import sys
import time
import tracemalloc
from unittest.mock import patch

from . import queue_summary as qs
from .benchmark_queue_compare import canonical, fixture

SIZES = (1, 100, qs.MAX_JOBS)
SAMPLES = 31


def benchmark_case(count, distinct, samples=SAMPLES):
    if (type(count) is not int or not 1 <= count <= qs.MAX_JOBS
            or type(distinct) is not int or not 1 <= distinct <= count
            or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    snapshot = fixture(count, 0, False)
    for index, job in enumerate(snapshot['jobs']):
        job['adapter_id'] = f'adapter-{index % distinct:055d}'
    factory = qs._make_adapter_validator

    def uncached_factory():
        return qs.identity

    # Partilhar o percurso de validação integral, sem mock no ciclo de jobs.
    # A substituição da fábrica ocorre fora dos intervalos medidos e é local
    # a este benchmark síncrono (não usar em paralelo com outros consumidores).
    operations = {'uncached': uncached_factory, 'cached': factory}
    with patch.object(qs, '_make_adapter_validator', new=uncached_factory):
        expected = canonical(qs.summarize_queue(snapshot))
    times = {key: [] for key in operations}
    peaks = {}

    def check(result):
        if canonical(result) != expected:
            raise RuntimeError('Projeção divergente.')

    for operation in operations.values():
        with patch.object(qs, '_make_adapter_validator', new=operation):
            check(qs.summarize_queue(snapshot))
    for index in range(samples):
        keys = tuple(operations)
        if index % 2:
            keys = keys[::-1]
        for key in keys:
            with patch.object(qs, '_make_adapter_validator', new=operations[key]):
                start = time.perf_counter_ns()
                result = qs.summarize_queue(snapshot)
                times[key].append(time.perf_counter_ns() - start)
            check(result)
            del result
    for key, operation in operations.items():
        with patch.object(qs, '_make_adapter_validator', new=operation):
            tracemalloc.start()
            try:
                result = qs.summarize_queue(snapshot)
                _, peaks[key] = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
        check(result)
        del result
    return {'jobs': count, 'distinct_adapters': distinct, 'samples': samples,
            'operations': {
                key: {'median_ns': statistics.median(times[key]),
                      'p95_ns': sorted(times[key])[(samples * 95 + 99) // 100 - 1],
                      'peak_traced_bytes': peaks[key]} for key in operations}}


def environment():
    return {'python': platform.python_version(), 'implementation': platform.python_implementation(),
            'os': sys.platform, 'machine': platform.machine()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=SAMPLES, choices=range(1, 32))
    args = parser.parse_args()
    result = {'schema_version': 1, **environment(), 'cases': [
        benchmark_case(count, distinct, args.samples)
        for count in SIZES for distinct in sorted({1, min(32, count), count})]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
