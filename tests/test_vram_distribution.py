"""Provas da distribuição opcional de valores declarados de VRAM."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import a2_compare, a2_verify, benchmark_evidence, benchmark_suite
from scripts import demo_panel, hardware_compare, hardware_summary, metadata_report
from scripts import nvidia_summary

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 ** 2


def inventory(values, status='observed'):
    data = demo_panel.fixture_inventory()
    data['graphics'] = {'status': status, 'devices': [
        {'vram_status': 'observed' if value is not None else 'unsupported',
         'vram_total_bytes': value, 'name': 'private-device', 'pci_address': 'private-address'}
        for value in values]}
    return data


def comparison(left, right, *, kind='inventory', enabled=True):
    return hardware_compare.build_comparison(
        {'schema_version': 1, 'previous': left, 'current': right},
        input_kind=kind, include_vram_distribution=enabled)


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode('utf-8')


def row(size, previous, current, state):
    return {'vram_total_bytes': size, 'previous': previous, 'current': current, 'state': state}


def session(before, after, offset=0):
    # Projeções máximas sintéticas, sem recolher hardware nem executar a suite.
    cases = []
    samples = 1
    for name, _, _, fixed, sizes, operations, p95 in benchmark_suite.plan_for(
            benchmark_suite.SUITE_V2):
        metrics = {'median_ns': benchmark_suite.MAX_METRIC,
                   'peak_traced_bytes': benchmark_suite.MAX_METRIC}
        if p95:
            metrics['p95_ns'] = metrics['median_ns']
        result = {**fixed, **{key: benchmark_suite.SIZE_LIMITS[key] for key in sizes},
                  'samples': samples}
        if name == 'input':
            result.update(metrics)
        else:
            result['operations'] = {key: dict(metrics) for key in operations}
        cases.append({'benchmark': name, 'result': result})
    report = {'schema_version': 1, 'suite': benchmark_suite.SUITE_V2,
              'revision_declared': 'a' * 40, 'samples': samples,
              'environment': dict.fromkeys(('python', 'implementation', 'os', 'machine'), 'x' * 128),
              'cases': cases}

    def obs(data, index):
        # 256 valores distintos e válidos de NVIDIA; independentes do inventário.
        highest = hardware_summary.MAX_UINT64 // MIB
        raw = {'schema_version': 1, 'source': 'nvidia-smi', 'status': 'observed',
               'compute_capabilities_verified': False,
               'devices': [{'pci_address': f'00000000:{i:02x}:00.0',
                            'vram_total_bytes': (highest - index * 256 - i) * MIB,
                            'driver_version': '620.70'} for i in range(256)]}
        return {'inventory': hardware_summary.validate_inventory(data),
                'nvidia': nvidia_summary.project(raw)}

    return benchmark_evidence.validate_evidence({
        'schema_version': 1, 'scope': benchmark_evidence.SCOPE,
        'benchmark': report, 'before': obs(before, offset), 'after': obs(after, offset + 1),
        **dict.fromkeys(benchmark_evidence.FLAGS, False)})


class VramDistributionTests(unittest.TestCase):
    def test_equal_counts_different_capacities_and_privacy(self):
        old = inventory([4 * MIB, 4 * MIB, 8 * MIB, None], 'partial')
        new = inventory([4 * MIB, 8 * MIB, 16 * MIB, None], 'partial')
        base = comparison(old, new, enabled=False)
        result = comparison(old, new)
        self.assertEqual(result['sections'], base['sections'])
        self.assertEqual(result['vram_distribution'], [
            row(4 * MIB, 2, 1, 'changed'), row(8 * MIB, 1, 1, 'unchanged'),
            row(16 * MIB, 0, 1, 'changed')])
        self.assertNotIn('vram_distribution', base)
        self.assertEqual(result, comparison(hardware_summary.validate_inventory(old),
                                           hardware_summary.validate_inventory(new), kind='summary'))
        old['graphics']['devices'].reverse()
        self.assertEqual(result, comparison(old, new))
        for output in (encode(result), hardware_compare.render_text(result).encode(),
                       hardware_compare.render_html(result).encode()):
            self.assertNotIn(b'private-', output)
        self.assertFalse(result['device_identity_verified'])
        self.assertFalse(result['compute_capabilities_verified'])

    def test_absence_partial_and_empty(self):
        old = inventory([MIB])
        for status in ('unavailable', 'unsupported', 'invalid'):
            new = inventory([], status)
            self.assertEqual(comparison(old, new)['vram_distribution'],
                             [row(MIB, 1, None, 'unknown')])
            self.assertEqual(comparison(new, old)['vram_distribution'],
                             [row(MIB, None, 1, 'unknown')])
        for new in (inventory([]), inventory([None], 'partial')):
            self.assertEqual(comparison(old, new)['vram_distribution'],
                             [row(MIB, 1, 0, 'changed')])
        empty = comparison(inventory([]), inventory([], 'unavailable'))
        self.assertEqual(empty['vram_distribution'], [])
        self.assertEqual(empty['sections']['graphics']['received_records']['current'], None)
        self.assertIn('Nenhum valor', hardware_compare.render_text(empty))
        self.assertIn('Nenhum valor', hardware_compare.render_html(empty))
        invalid = inventory([True])
        with self.assertRaises(ValueError):
            comparison(old, invalid)

    def test_maximum_union_and_evidence_size(self):
        maximum = hardware_summary.MAX_UINT64
        observations = [inventory([maximum - 256 * phase - i for i in range(256)])
                        for phase in range(4)]
        left, right = session(*observations[:2]), session(*observations[2:], offset=2)
        result = benchmark_evidence.compare_evidence(left, right, include_vram_distribution=True)
        for phase in benchmark_evidence.PHASE_LABELS:
            rows = result[phase]['inventory']['vram_distribution']
            self.assertEqual(len(rows), 512)
            self.assertEqual(sum(r['previous'] for r in rows), 256)
            self.assertEqual(sum(r['current'] for r in rows), 256)
            self.assertEqual([r['vram_total_bytes'] for r in rows],
                             sorted(r['vram_total_bytes'] for r in rows))
            self.assertEqual(len(result[phase]['nvidia']['vram_distribution']), 512)
        output = benchmark_evidence.encode(result, benchmark_evidence.MAX_COMPARISON)
        self.assertLessEqual(len(output), benchmark_evidence.MAX_COMPARISON)
        self.assertLessEqual(len(benchmark_evidence.render_comparison(result).encode()),
                             benchmark_evidence.MAX_COMPARISON)

    def test_cli_inventory_a2_and_evidence(self):
        old, new = inventory([4 * MIB]), inventory([8 * MIB])
        expected = comparison(old, new)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / name for name in ('old', 'new')]
            for path, data in zip(paths, (old, new)):
                path.write_bytes(encode(data))

            def run(module, *args):
                result = subprocess.run([sys.executable, '-m', 'scripts.' + module, *map(str, args)],
                                        cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn(b'private-', result.stdout)
                return result.stdout

            for fmt in ('json', 'text', 'html'):
                output = run('hardware_compare', '--previous', paths[0], '--current', paths[1],
                             '--format', fmt, '--include-vram-distribution')
                if fmt == 'json':
                    self.assertEqual(json.loads(output), expected)
                elif fmt == 'text':
                    self.assertEqual(output, hardware_compare.render_text(expected).encode())
                else:
                    self.assertEqual(output, hardware_compare.render_html(expected).encode())
                    self.assertIn(b'id="distribuicao-vram"', output)
            fixtures = ROOT / 'tests' / 'fixtures'
            data = {'schema_version': 1,
                    'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
                    'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8'))}
            for path, inv, fmt in zip(paths, (old, new), ('json', 'zip')):
                path.write_bytes(metadata_report.parse_report(encode(dict(data, inventory=inv)),
                                     structured_inventory=True, output_format=fmt))
            result = json.loads(run('a2_compare', '--previous', paths[0], '--current', paths[1],
                                    '--previous-kind', 'json', '--current-kind', 'zip',
                                    '--include-vram-distribution'))
            self.assertEqual(result['inventory_details_comparison']['fields'], expected)
            legacy = a2_verify.verify_json(metadata_report.parse_report(encode(dict(data, inventory=old))))
            structured = a2_verify.verify_json(paths[0].read_bytes())
            self.assertIsNone(a2_compare.compare_verified(legacy, structured,
                              include_vram_distribution=True)['inventory_details_comparison']['fields'])
            first = session(old, new)
            second = session(new, old)
            for path, value in zip(paths, (first, second)):
                path.write_bytes(benchmark_evidence.encode(value))
            result = json.loads(run('benchmark_evidence', 'compare', *paths,
                                    '--include-vram-distribution'))
            self.assertEqual(result['previous_session']['inventory'], expected)
            text = run('benchmark_evidence', 'describe', paths[0], '--include-vram-distribution')
            self.assertIn('Distribuição de VRAM — inventário geral'.encode(), text)
