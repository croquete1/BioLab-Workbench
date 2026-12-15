"""Benchmark local opt-in da leitura limitada (apenas bytes sintéticos em RAM).

Executar na raiz: python -m scripts.benchmark_input
Comparar commits no mesmo SO, interpretador e máquina, sem outras cargas.
Não mede disco, pipes reais, processos nem desempenho científico.
"""
import argparse
import io
import json
import platform
import statistics
import sys
import time
import tracemalloc

from .local_input import read_bounded

LIMIT = 2 * 1024 * 1024
SIZES = (256, 4096, 65536, 1048576, LIMIT)
FRAGMENT = 997
SAMPLES = 9


class FragmentedStream(io.BytesIO):
    def readinto(self, buffer):
        return super().readinto(buffer[:FRAGMENT])


def benchmark_case(size, fragmented, samples=SAMPLES):
    if not 0 <= size <= LIMIT or not 1 <= samples <= 31:
        raise ValueError('Parâmetros de benchmark fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    payload = (bytes(range(256)) * ((size + 255) // 256))[:size]
    stream = (FragmentedStream if fragmented else io.BytesIO)(payload)

    def read_once():
        stream.seek(0)
        return read_bounded(stream, LIMIT)

    def check(result):
        if type(result) is not bytes or result != payload or stream.tell() != size:
            raise RuntimeError('Resultado de leitura divergente.')

    check(read_once())  # aquecimento e verificação antes de medir
    times = []
    repetitions = max(1, min(1000, 2 * LIMIT // max(size, 1)))
    for _ in range(samples):
        start = time.perf_counter_ns()
        for _ in range(repetitions):
            result = read_once()
            del result
        times.append((time.perf_counter_ns() - start) // repetitions)
    # Medir uma chamada separadamente; não incluir a fixture nem validação.
    tracemalloc.start()
    try:
        result = read_once()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    check(result)
    return {'size_bytes': size, 'fragment_bytes': FRAGMENT if fragmented else None,
            'samples': samples, 'calls_per_sample': repetitions,
            'median_ns': statistics.median(times), 'peak_traced_bytes': peak}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=SAMPLES, choices=range(1, 32))
    args = parser.parse_args()
    result = {'schema_version': 1, 'python': platform.python_version(),
              'implementation': platform.python_implementation(), 'os': sys.platform,
              'limit_bytes': LIMIT, 'cases': [
                  benchmark_case(size, fragmented, args.samples)
                  for fragmented in (False, True) for size in SIZES]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
