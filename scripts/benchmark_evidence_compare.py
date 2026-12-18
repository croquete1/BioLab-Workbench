"""Mede a comparação de sessões fictícias, incluindo leitura e validação.

Não mede capacidade de cálculo nem recolhe hardware. As métricas contidas
nas sessões são valores de fixture, não medições de desempenho.
"""
import argparse
import json
from pathlib import Path
import statistics
import tempfile
import time
import tracemalloc

from . import benchmark_evidence as evidence, benchmark_suite as suite, demo_panel
from . import hardware_summary, nvidia_summary
from .cli_exit import exit_cli, report_error, write_output


def fixture(count, offset):
    cases = []
    for name, _, _, fixed, sizes, operations, p95 in suite.plan_for(suite.SUITE_V2):
        metrics = {'median_ns': 123, 'peak_traced_bytes': 456}
        if p95:
            metrics['p95_ns'] = 123
        result = {**fixed, **dict.fromkeys(sizes, 123), 'samples': 1}
        if name == 'input':
            result.update(metrics)
        else:
            result['operations'] = {key: dict(metrics) for key in operations}
        cases.append({'benchmark': name, 'result': result})
    report = {'schema_version': 1, 'suite': suite.SUITE_V2, 'revision_declared': 'a' * 40,
              'samples': 1, 'environment': {'python': 'fixture', 'implementation': 'fixture',
                  'os': 'fixture', 'machine': 'fixture'}, 'cases': cases}

    def observation(index):
        raw = demo_panel.fixture_inventory()
        raw['graphics'] = {'status': 'observed', 'devices': [
            {'vram_status': 'observed', 'vram_total_bytes': (index * 256 + i + 1) * 1024**2}
            for i in range(count)]}
        nvidia = {'schema_version': 1, 'source': 'nvidia-smi', 'status': 'observed',
                  'compute_capabilities_verified': False, 'devices': [
            {'pci_address': f'00000000:{i:02x}:00.0',
             'vram_total_bytes': (index * 256 + i + 1) * 1024**2,
             'driver_version': '620.70'} for i in range(count)]}
        return {'inventory': hardware_summary.validate_inventory(raw),
                'nvidia': nvidia_summary.project(nvidia)}

    return evidence.validate_evidence({
        'schema_version': 1, 'scope': evidence.SCOPE, 'benchmark': report,
        'before': observation(offset), 'after': observation(offset + 1),
        **dict.fromkeys(evidence.FLAGS, False)})


def baseline(previous, current, *, include_vram_distribution):
    """Reproduzir o percurso de validações repetidas anterior a este lote.

    Reutiliza os validadores e comparadores públicos atuais, não uma cópia
    independente da implementação nem um executável de outra revisão.
    """
    previous = evidence.read_evidence(previous)
    current = evidence.read_evidence(current)
    evidence.validate_evidence(previous)
    evidence.validate_evidence(current)
    measurements = suite.compare_reports(previous['benchmark'], current['benchmark'])

    def compare(a, b):
        return evidence.compare_observations(a, b, include_vram_distribution=include_vram_distribution)

    return {'schema_version': 1, 'scope': evidence.SCOPE, **dict.fromkeys(evidence.FLAGS, False),
            'measurements': measurements,
            'previous_session': compare(previous['before'], previous['after']),
            'current_session': compare(current['before'], current['after']),
            'between_before': compare(previous['before'], current['before']),
            'between_after': compare(previous['after'], current['after'])}


def benchmark_case(count, distribution, samples):
    if (type(count) is not int or count not in (1, 256)
            or type(distribution) is not bool or type(samples) is not int or not 1 <= samples <= 31):
        raise ValueError('Parâmetros inválidos.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        previous, current = root / 'previous.json', root / 'current.json'
        previous.write_bytes(evidence.encode(fixture(count, 0)))
        current.write_bytes(evidence.encode(fixture(count, 2)))
        def operation(fn):
            return fn(previous, current, include_vram_distribution=distribution)

        functions = {'repeated': baseline, 'reused': evidence.read_comparison}
        expected = operation(baseline)
        if operation(evidence.read_comparison) != expected:
            raise RuntimeError('Comparação divergente.')
        durations = {name: [] for name in functions}
        for index in range(samples):
            order = tuple(functions) if index % 2 == 0 else tuple(reversed(functions))
            for name in order:
                started = time.perf_counter_ns()
                result = operation(functions[name])
                durations[name].append(time.perf_counter_ns() - started)
                if result != expected:
                    raise RuntimeError('Comparação divergente.')
                del result
        metrics = {}
        for name, fn in functions.items():
            tracemalloc.start()
            try:
                result = operation(fn)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            if result != expected:
                raise RuntimeError('Comparação divergente.')
            del result
            values = durations[name]
            metrics[name] = {'median_ns': statistics.median(values),
                             'p95_ns': sorted(values)[(95 * samples + 99) // 100 - 1],
                             'peak_traced_bytes': peak}
        return {'records_per_observation': count, 'include_vram_distribution': distribution,
                'samples': samples, 'previous_bytes': previous.stat().st_size,
                'current_bytes': current.stat().st_size, 'operations': metrics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=9, choices=range(1, 32))
    args = parser.parse_args()
    try:
        cases = [benchmark_case(count, distribution, args.samples)
                 for count in (1, 256) for distribution in (False, True)]
        payload = (json.dumps(cases, sort_keys=True, allow_nan=False) + '\n').encode('utf-8')
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError, RuntimeError):
        return report_error('Benchmark de comparação inválido ou divergente.', 2)
    except OSError:
        return report_error('Falha de transporte do benchmark.', 1)
    return write_output(payload)


if __name__ == '__main__':
    exit_cli(main())
