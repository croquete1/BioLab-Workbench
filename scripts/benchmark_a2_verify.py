"""Benchmark opt-in da conferência integral de pacotes A2 sintéticos."""
import argparse
from io import BytesIO
import json
import platform
import statistics
import sys
import time
import tracemalloc
from zipfile import ZipFile

from . import a2_verify, demo_panel, metadata_report, package_verify
from .metadata_package import INSTRUCTIONS
from .panel_contract import MAX_REFERENCES, require

SIZES = (1, 32, MAX_REFERENCES)


def baseline_verify(payload):
    """Percurso anterior de f79c59d: segunda abertura e leituras ZIP."""
    package_verify.verify_package(payload, 'metadata')
    with ZipFile(BytesIO(payload)) as archive:
        require(archive.read('LEIA-ME.txt') == INSTRUCTIONS.encode('utf-8'))
        model = a2_verify.verify_json(archive.read('relatorio.json'))
        require(archive.read('relatorio.html') == a2_verify.render_report(model).encode('utf-8'))
    return model


def fixture(count):
    common = {'schema_version': 1, 'format_valid': True,
              'content_verified': False, 'review_verified': False}
    references = [{'identifier': f'current-{i:056d}', 'sha256': 'b' * 64}
                  for i in range(count)]
    entries = [{'identifier': row['identifier'], 'state': 'added',
                'previous_sha256': None, 'current_sha256': row['sha256']}
               for row in references]
    entries.extend({'identifier': f'previous-{i:055d}', 'state': 'removed',
                    'previous_sha256': 'a' * 64, 'current_sha256': None}
                   for i in range(count))
    envelope = {'schema_version': 1, 'inventory': demo_panel.fixture_inventory(),
                'references': dict(common, reference_count=count, references=references),
                'comparison': dict(common, added=count, removed=count, changed=0,
                                   unchanged=0, entries=entries)}
    return metadata_report.parse_report(json.dumps(envelope).encode('utf-8'),
                                        structured_inventory=True, output_format='zip')


def benchmark_case(count, samples=31):
    if (type(count) is not int or not 1 <= count <= MAX_REFERENCES
            or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros fora dos limites.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    payload = fixture(count)
    expected = baseline_verify(payload)
    operations = {'baseline': baseline_verify, 'borrowed': a2_verify.verified_zip_model}
    timings = {key: [] for key in operations}
    peaks = {}

    def check(result):
        if result != expected:
            raise RuntimeError('Verificação divergente.')

    for operation in operations.values():
        check(operation(payload))
    for index in range(samples):
        keys = tuple(operations)
        if index % 2:
            keys = keys[::-1]
        for key in keys:
            start = time.perf_counter_ns()
            result = operations[key](payload)
            timings[key].append(time.perf_counter_ns() - start)
            check(result)
            del result
    for key, operation in operations.items():
        tracemalloc.start()
        try:
            result = operation(payload)
            _, peaks[key] = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        check(result)
        del result
    return {'references_per_manifest': count, 'union_entries': count * 2,
            'package_bytes': len(payload), 'samples': samples,
            'operations': {key: {'median_ns': statistics.median(timings[key]),
                                 'p95_ns': sorted(timings[key])[(samples * 95 + 99) // 100 - 1],
                                 'peak_traced_bytes': peaks[key]} for key in operations}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=31, choices=range(1, 32))
    args = parser.parse_args()
    result = {'schema_version': 1, 'python': platform.python_version(),
              'implementation': platform.python_implementation(), 'os': sys.platform,
              'cases': [benchmark_case(count, args.samples) for count in SIZES]}
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
