"""Benchmark offline do catálogo em dois checkouts Git explícitos e confiáveis.

Mede apenas a API build com fixtures sintéticas; não executa adaptadores.
Usa a mesma versão Python, processos isolados e ordem alternada.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import time
import tracemalloc

MIB = 1024 ** 2
CASES = tuple((n, g, kind) for n in (1, 32) for g in (1, 256)
              for kind in ('inventory', 'summary'))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fixture(n, g):
    flags = dict.fromkeys(('artifact_verified', 'resources_reserved',
                           'execution_authorized', 'review_verified'), False)
    descriptors = []
    for i in range(n):
        backend = ('cuda', 'cpu', 'rocm', 'sycl')[i % 4]
        descriptors.append({
            'schema_version': 1, 'format_valid': True, 'adapter_id': f'fixture-{i:02}',
            'adapter_version': '1.2.3', 'backend': backend, 'network': 'none',
            'artifact_sha256': 'ab' * 32, **flags,
            'requirements': {'cpu_threads': 4, 'memory_mib': 2048,
                             'vram_mib': 0 if backend == 'cpu' else 1024 + i,
                             'disk_mib': 512, 'timeout_s': 600},
        })
    catalog = {'schema_version': 1, 'format_valid': True, 'descriptor_count': n,
               'descriptors': descriptors, **flags}
    inventory = {
        'schema_version': 6, 'compute_capabilities_verified': False,
        'cpu': {'logical_count': 8, 'process_logical_count': 4,
                'process_count_source': 'os.process_cpu_count'},
        'cpu_topology': {'status': 'observed', 'online_logical_count': 8,
                         'reported_core_group_count': 4},
        'memory': {'status': 'observed', 'total_bytes': 4096 * MIB,
                   'available_bytes': 2048 * MIB},
        'storage': {'scope': 'working_directory', 'status': 'observed',
                    'total_bytes': 1024 * MIB, 'used_bytes': 512 * MIB,
                    'available_bytes': 512 * MIB},
        'graphics': {'status': 'partial', 'devices': [
            {'vram_status': 'unavailable', 'vram_total_bytes': None}
            if i % 5 == 4 else
            {'vram_status': 'observed', 'vram_total_bytes': (768 + 256 * (i % 4)) * MIB}
            for i in range(g)]},
    }
    return catalog, inventory


def measure(build, project, n, g, kind):
    catalog, inventory = fixture(n, g)
    if kind == 'summary':
        inventory = project(inventory)
    before = copy.deepcopy((catalog, inventory))
    expected = canonical(build(catalog, inventory, inventory_kind=kind))
    start = time.perf_counter_ns()
    result = build(catalog, inventory, inventory_kind=kind)
    elapsed = time.perf_counter_ns() - start
    if canonical(result) != expected or (catalog, inventory) != before:
        raise ValueError('Resultado divergente ou entrada alterada.')
    del result
    tracemalloc.start()
    try:
        result = build(catalog, inventory, inventory_kind=kind)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    if canonical(result) != expected or (catalog, inventory) != before:
        raise ValueError('Resultado divergente ou entrada alterada.')
    return {'case': [n, g, kind], 'result': expected, 'elapsed_ns': elapsed,
            'peak_traced_bytes': peak}


def worker(root):
    # Only import explicitly trusted local checkouts. -I -B excludes ambient
    # PYTHONPATH and avoids writing bytecode into either checkout.
    sys.path.insert(0, str(root))
    from scripts import adapter_catalog, hardware_summary
    for module in (adapter_catalog, hardware_summary):
        if not Path(module.__file__).resolve().is_relative_to(root):
            raise ValueError('Módulo fora do checkout indicado.')
    return [measure(adapter_catalog.build, hardware_summary.validate_inventory, *case)
            for case in CASES]


def check_checkout(root, sha):
    if re.fullmatch(r'[0-9a-f]{40}', sha) is None:
        raise ValueError('SHA Git completo obrigatório.')
    root = root.resolve(strict=True)

    def git(*args, input=None):
        return subprocess.run(['git', '--no-optional-locks', '-C', str(root), *args],
                              input=input, capture_output=True, check=True, timeout=30).stdout

    if Path(git('rev-parse', '--show-toplevel').decode('utf-8').strip()).resolve() != root:
        raise ValueError('Indicar a raiz do checkout.')
    if git('rev-parse', 'HEAD').decode('ascii').strip() != sha:
        raise ValueError('SHA do checkout divergente.')
    raw = git('ls-files', '-v', '--stage', '-z')
    tracked = set()
    if not raw or not raw.endswith(b'\0'):
        raise ValueError('Inventário Git incompleto.')
    for entry in raw[:-1].split(b'\0'):
        metadata, separator, path = entry.partition(b'\t')
        fields = metadata.split()
        if (not separator or not path or len(fields) != 4 or fields[0] != b'H'
                or fields[1] not in (b'100644', b'100755') or fields[3] != b'0'
                or path in tracked):
            raise ValueError('Checkout contém flags ocultas ou entradas não regulares.')
        tracked.add(path)
    # Explicit transformations can hide modified content from git status.
    # --all distinguishes genuine absence from names such as filter=unset.
    dangerous = {b'filter', b'ident', b'working-tree-encoding'}
    paths = b'\0'.join(sorted(tracked)) + b'\0'
    for options in ((), ('--cached',)):
        attrs = git('check-attr', *options, '--all', '-z', '--stdin', input=paths).split(b'\0')
        if attrs[-1] != b'' or (len(attrs) - 1) % 3:
            raise ValueError('Inventário de atributos incompleto.')
        seen = set()
        for path, attr, value in zip(attrs[0:-1:3], attrs[1:-1:3], attrs[2:-1:3]):
            key = path, attr
            if path not in tracked or not attr or key in seen:
                raise ValueError('Inventário de atributos inválido.')
            seen.add(key)
            if attr in dangerous:
                raise ValueError('Checkout contém transformações Git explícitas.')
    if git('-c', 'core.fsmonitor=false', 'status', '--porcelain', '--untracked-files=all', '--ignored'):
        raise ValueError('Checkout não limpo, incluindo ficheiros ignorados.')
    return root


def run_checkout(root):
    cmd = [sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--worker', str(root)]
    result = subprocess.run(cmd, capture_output=True, check=True, timeout=60)
    return json.loads(result.stdout)


def compare(baseline, candidate, samples, run=run_checkout):
    if type(samples) is not int or not 1 <= samples <= 31:
        raise ValueError('Número de amostras inválido.')
    roots = {'baseline': baseline, 'candidate': candidate}
    collected = {name: [[] for _ in CASES] for name in roots}
    expected = None
    for index in range(samples):
        order = tuple(roots) if index % 2 == 0 else tuple(reversed(roots))
        for name in order:
            rows = run(roots[name])
            if [tuple(row['case']) for row in rows] != list(CASES):
                raise ValueError('Inventário de cenários divergente.')
            outputs = [row['result'] for row in rows]
            if expected is None:
                expected = outputs
            if outputs != expected:
                raise ValueError('Relatórios integrais divergentes.')
            for bucket, row in zip(collected[name], rows):
                if any(type(row[key]) is not int or row[key] < 0
                       for key in ('elapsed_ns', 'peak_traced_bytes')):
                    raise ValueError('Métricas inválidas.')
                bucket.append(row)
    cases = []
    for i, case in enumerate(CASES):
        row = {'case': list(case),
               'result_sha256': hashlib.sha256(expected[i].encode('utf-8')).hexdigest()}
        for name in roots:
            bucket = collected[name][i]
            elapsed = sorted(item['elapsed_ns'] for item in bucket)
            row[name] = {'median_ns': statistics.median(elapsed),
                         'p95_ns': elapsed[(95 * samples + 99) // 100 - 1],
                         'peak_traced_bytes_max': max(item['peak_traced_bytes'] for item in bucket)}
        cases.append(row)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--baseline-sha')
    parser.add_argument('--candidate-sha')
    parser.add_argument('--samples', type=int, default=21, choices=range(1, 32))
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.worker is not None:
            payload = worker(args.worker.resolve(strict=True))
        else:
            if None in (args.baseline, args.candidate, args.baseline_sha, args.candidate_sha):
                raise ValueError('Indicar dois checkouts e dois SHAs completos.')
            baseline = check_checkout(args.baseline, args.baseline_sha)
            candidate = check_checkout(args.candidate, args.candidate_sha)
            if baseline == candidate or args.baseline_sha == args.candidate_sha:
                raise ValueError('Checkouts e revisões têm de ser distintos.')
            cases = compare(baseline, candidate, args.samples)
            check_checkout(baseline, args.baseline_sha)
            check_checkout(candidate, args.candidate_sha)
            payload = {'schema_version': 1, 'scope': 'synthetic_catalog_build_only',
                       'baseline_sha': args.baseline_sha, 'candidate_sha': args.candidate_sha,
                       'python': platform.python_version(), 'implementation': platform.python_implementation(),
                       'os': platform.system(), 'machine': platform.machine(),
                       'samples': args.samples, 'cases': cases}
        print(canonical(payload))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError,
            subprocess.SubprocessError, ImportError) as error:
        print(f'Benchmark não concluído: {type(error).__name__}.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
