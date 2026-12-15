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

from . import queue_summary as qs
from .queue_summary import (fields, identity, require, SNAPSHOT_FIELDS, JOB_FIELDS,
                            STATES, NEEDS_ATTEMPT, MAX_JOBS, MAX_JOB_ID, MAX_ATTEMPTS)
from .benchmark_queue_compare import canonical, fixture

SIZES = (1, 100, qs.MAX_JOBS)
SAMPLES = 31


def uncached_summary(snapshot):
    """Baseline do blob 8daeb44dd13f1210f4860db270ac18b5cae8ebaf, sem cache."""
    fields(snapshot, SNAPSHOT_FIELDS)
    require(type(snapshot['schema_version']) is int and snapshot['schema_version'] == 1)
    require(snapshot['format_valid'] is True)
    require(snapshot['execution_authorized'] is False and snapshot['review_verified'] is False)
    jobs = snapshot['jobs']
    require(type(jobs) is list and len(jobs) <= MAX_JOBS)
    fields(snapshot['counts'], set(STATES))
    counts = dict.fromkeys(STATES, 0)
    keys = set()
    previous_id = 0
    total_attempts = exhausted_queued = exhausted_interrupted = 0
    fifo_head_exhausted = None
    for job in jobs:
        fields(job, JOB_FIELDS)
        job_id, key = job['id'], job['key']
        require(type(job_id) is int and previous_id < job_id <= MAX_JOB_ID)
        previous_id = job_id
        identity(key)
        identity(job['adapter_id'])
        require(key not in keys)
        keys.add(key)
        state, attempts = job['state'], job['attempts']
        require(type(state) is str and state in STATES)
        require(type(attempts) is int and 0 <= attempts <= MAX_ATTEMPTS)
        require(state not in NEEDS_ATTEMPT or attempts > 0)
        counts[state] += 1
        total_attempts += attempts
        exhausted = attempts == MAX_ATTEMPTS
        if state == 'queued':
            if fifo_head_exhausted is None:
                fifo_head_exhausted = exhausted
            exhausted_queued += int(exhausted)
        elif state == 'interrupted':
            exhausted_interrupted += int(exhausted)
    for state, total in counts.items():
        declared = snapshot['counts'][state]
        require(type(declared) is int and declared == total)
    # Não publicar IDs, chaves ou nomes dos adaptadores; não relacionar
    # a fila com referências/inventário ou interpretar estados como processos vivos.
    return {'schema_version': 1, 'job_count': len(jobs), 'counts': counts,
            'total_attempts': total_attempts, 'exhausted_queued': exhausted_queued,
            'exhausted_interrupted': exhausted_interrupted,
            'fifo_head_exhausted': fifo_head_exhausted,
            'snapshot_verified': False, 'execution_authorized': False,
            'review_verified': False}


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
    # Baseline congelada do percurso original, sem chamadas mock no ciclo.
    operations = {'uncached': uncached_summary, 'cached': qs.summarize_queue}
    expected = canonical(uncached_summary(snapshot))
    times = {key: [] for key in operations}
    peaks = {}

    def check(result):
        if canonical(result) != expected:
            raise RuntimeError('Projeção divergente.')

    for operation in operations.values():
        check(operation(snapshot))
    for index in range(samples):
        keys = tuple(operations)
        if index % 2:
            keys = keys[::-1]
        for key in keys:
            start = time.perf_counter_ns()
            result = operations[key](snapshot)
            times[key].append(time.perf_counter_ns() - start)
            check(result)
            del result
    for key, operation in operations.items():
        tracemalloc.start()
        try:
            result = operation(snapshot)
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
        for count in SIZES for distinct in sorted({1, min(32, count), min(129, count), count})]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
