"""Benchmark opt-in do produtor offline, com ficheiros sintéticos próprios.

Compara a retenção anterior dos frames com a montagem par a par. Não mede
cálculo científico, processos Rust, I/O a frio nem memória RSS.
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

from . import exchange_log_pack as ep

SIZES = (1, 4096, ep.MAX_FRAME_BYTES)
PAIRS = (1, 8, ep.MAX_PAIRS)
SAMPLES = 9


def retained_pack(descriptor, pairs):
    """Baseline estrutural: reter todos os blocos antes de montar o envelope."""
    content = ep.bounded_bytes(ep.read_regular_file(descriptor, ep.MAX_DESCRIPTOR_BYTES),
                               ep.MAX_DESCRIPTOR_BYTES)
    messages = []
    for left, right in pairs:
        request = ep.bounded_bytes(ep.read_regular_file(left, ep.MAX_FRAME_BYTES),
                                   ep.MAX_FRAME_BYTES)
        response = ep.bounded_bytes(ep.read_regular_file(right, ep.MAX_FRAME_BYTES),
                                    ep.MAX_FRAME_BYTES)
        messages.append((request, response))
    return ep.pack(content, messages)


def benchmark_case(count, size, samples=SAMPLES):
    if (type(count) is not int or not 1 <= count <= ep.MAX_PAIRS
            or type(size) is not int or not 1 <= size <= ep.MAX_FRAME_BYTES
            or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        descriptor, left, right = (root / name for name in ('d', 'q', 'r'))
        descriptor.write_bytes(b'fixture')
        payload = (bytes(range(256)) * ((size + 255) // 256))[:size]
        left.write_bytes(payload)
        right.write_bytes(payload[::-1])
        pairs = [(left, right)] * count
        expected = ep.pack(b'fixture', [(payload, payload[::-1])] * count)
        operations = {'retained': retained_pack, 'pairwise': ep.pack_files}
        times = {key: [] for key in operations}
        peaks = {}

        def check(result):
            if type(result) is not bytes or result != expected:
                raise RuntimeError('Envelope divergente.')

        for operation in operations.values():
            check(operation(descriptor, pairs))
        # Ordem alternada: reduzir o enviesamento da ordem/cache.
        for index in range(samples):
            keys = tuple(operations)
            if index % 2:
                keys = keys[::-1]
            for key in keys:
                start = time.perf_counter_ns()
                result = operations[key](descriptor, pairs)
                times[key].append(time.perf_counter_ns() - start)
                check(result)
                del result
        for key, operation in operations.items():
            tracemalloc.start()
            try:
                result = operation(descriptor, pairs)
                _, peaks[key] = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            check(result)
            del result
        return {'pairs': count, 'frame_bytes': size, 'envelope_bytes': len(expected),
                'samples': samples, 'operations': {
                    key: {'median_ns': statistics.median(times[key]),
                          'peak_traced_bytes': peaks[key]} for key in operations}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=SAMPLES, choices=range(1, 32))
    args = parser.parse_args()
    result = {'schema_version': 1, 'python': platform.python_version(),
              'implementation': platform.python_implementation(), 'os': sys.platform,
              'cases': [benchmark_case(count, size, args.samples)
                        for count in PAIRS for size in SIZES]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
