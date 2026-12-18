"""Benchmark opt-in da exportação A2 de filas sintéticas para ZIP.

Mede a leitura, descodificação, validação, comparação e serialização;
não mede arranque de processo, I/O a frio, RSS ou trabalho científico.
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

from . import demo_panel, metadata_report as mr, package_verify, queue_summary as qs
from .benchmark_queue_compare import canonical, fixture

SIZES = (1, 100, qs.MAX_JOBS)
SAMPLES = 9


def envelope():
    common = {'schema_version': 1, 'format_valid': True, 'content_verified': False,
              'review_verified': False}
    digest = 'a' * 64
    return {'schema_version': 1, 'inventory': demo_panel.fixture_inventory(),
            'references': dict(common, reference_count=1,
                               references=[{'identifier': 'fixture', 'sha256': digest}]),
            'comparison': dict(common, added=0, removed=0, changed=0, unchanged=1,
                               entries=[{'identifier': 'fixture', 'state': 'unchanged',
                                         'previous_sha256': digest, 'current_sha256': digest}])}


def retained_export(args):
    """Baseline estrutural do percurso anterior, com dois buffers e snapshots vivos.

    A entrada é a fixture válida de envelope integral e duas filas guardadas.
    Partilha as funções de validação/modelo e serialização com o percurso novo.
    """
    payload = mr.read_regular_file(args.input, mr.MAX_INPUT)
    queue_payload = mr.read_regular_file(args.queue, qs.MAX_QUEUE_INPUT)
    previous_payload = mr.read_regular_file(args.previous_queue, qs.MAX_QUEUE_INPUT)
    queue = qs.decode_snapshot(queue_payload)
    previous = qs.decode_snapshot(previous_payload)
    model = mr._parse_model(payload, queue=queue, previous_queue=previous)
    return mr._encode_report(model, args.format)


def benchmark_case(count, samples=SAMPLES):
    if (type(count) is not int or not 1 <= count <= qs.MAX_JOBS
            or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        args = argparse.Namespace(input=root / 'input', inventory=None, inventory_kind='inventory',
                                  adapter=None, queue=root / 'current',
                                  previous_queue=root / 'previous', exchange_summary=None, nvidia=None, structured_inventory=False,
                                  format='zip')
        args.input.write_bytes(canonical(envelope()))
        args.previous_queue.write_bytes(canonical(fixture(count, 0, False)))
        args.queue.write_bytes(canonical(fixture(count, count // 4, True)))
        previous_bytes = args.previous_queue.stat().st_size
        current_bytes = args.queue.stat().st_size
        expected = retained_export(args)
        package_verify.verify_package(expected, 'metadata')
        operations = {'retained': retained_export, 'projected': mr._read_report}
        times = {key: [] for key in operations}
        peaks = {}

        def check(result):
            if type(result) is not bytes or result != expected:
                raise RuntimeError('Exportação divergente.')

        for operation in operations.values():
            check(operation(args))
        for index in range(samples):
            keys = tuple(operations)
            if index % 2:
                keys = keys[::-1]
            for key in keys:
                start = time.perf_counter_ns()
                result = operations[key](args)
                times[key].append(time.perf_counter_ns() - start)
                check(result)
                del result
        for key, operation in operations.items():
            tracemalloc.start()
            try:
                result = operation(args)
                _, peaks[key] = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            check(result)
            del result
        return {'jobs_per_snapshot': count, 'samples': samples,
                'previous_bytes': previous_bytes, 'current_bytes': current_bytes,
                'package_bytes': len(expected), 'operations': {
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
    result = {'schema_version': 1, **environment(),
              'cases': [benchmark_case(count, args.samples) for count in SIZES]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
