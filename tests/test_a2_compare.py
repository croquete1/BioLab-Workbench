"""Provas de comparação de exportações reais do produtor A2 sintético."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import (a2_compare, a2_verify, demo_panel, metadata_report, metadata_package,
                     nvidia_inventory, package_verify, queue_summary)
from scripts.package_format import build_stored_package, MAX_PACKAGE_BYTES

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def envelope(entries):
    common = {'schema_version': 1, 'format_valid': True, 'content_verified': False,
              'review_verified': False}
    return {'schema_version': 1, 'inventory': demo_panel.fixture_inventory(),
            'references': dict(common, reference_count=len(entries),
                               references=[{'identifier': k, 'sha256': v} for k, v in entries]),
            'comparison': dict(common, added=0, removed=0, changed=0, unchanged=len(entries),
                               entries=[{'identifier': k, 'state': 'unchanged',
                                         'previous_sha256': v, 'current_sha256': v}
                                        for k, v in sorted(entries)])}


def snapshot(states):
    jobs = [{'id': i + 1, 'key': f'private-job-{i}', 'adapter_id': 'private-adapter',
             'state': state, 'attempts': attempts} for i, (state, attempts) in enumerate(states)]
    counts = dict.fromkeys(queue_summary.STATES, 0)
    for job in jobs:
        counts[job['state']] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs, 'counts': counts,
            'execution_authorized': False, 'review_verified': False}


def exchange(pairs, ok):
    return {'schema_version': 1, 'format_valid': True, 'pair_count': pairs,
            'ok': ok, 'rejected': pairs - ok, 'request_payload_bytes': pairs,
            'response_payload_bytes': ok, 'transport_verified': False,
            'artifact_verified': False, 'execution_authorized': False, 'review_verified': False}


def reports():
    old = envelope([('private-unchanged', 'a' * 64), ('private-removed', 'b' * 64),
                    ('private-changed', 'c' * 64)])
    new = envelope([('private-added', 'd' * 64), ('private-changed', 'e' * 64),
                    ('private-unchanged', 'a' * 64)])
    new['inventory']['memory']['available_bytes'] = 1
    old_options = {'queue_payload': encode(snapshot([('queued', 0), ('failed', 1)])),
                   'exchange_payload': encode(exchange(2, 1)),
                   'nvidia_payload': encode(nvidia_inventory.parse_inventory(
                       b'0000:01:00.0,8192,620.70\n0000:02:00.0,4096,N/A'))}
    new_options = {'queue_payload': encode(snapshot([('succeeded', 1), ('queued', 0), ('queued', 1000)])),
                   'exchange_payload': encode(exchange(3, 2)),
                   'nvidia_payload': encode(nvidia_inventory.parse_inventory(
                       b'0000:03:00.0,8192,620.70\n0000:04:00.0,8192,620.70')),
                   'adapter_payload': (FIXTURES / 'adapter-describe-v1.json').read_bytes()}
    return old, new, old_options, new_options


class A2CompareTests(unittest.TestCase):
    def test_manifest_and_aggregate_differences(self):
        old, new, left, right = reports()
        previous = a2_verify.verify_json(metadata_report.parse_report(encode(old), **left))
        current = a2_verify.verify_json(metadata_report.parse_report(encode(new), **right))
        result = a2_compare.compare_verified(previous, current)
        self.assertEqual(result['manifest'], {'previous_count': 3, 'current_count': 3,
                         'added': 1, 'removed': 1, 'changed': 1, 'unchanged': 1})
        self.assertEqual(result['inventory_text_state'], 'changed')
        sections = result['sections']
        self.assertEqual(sections['adapter']['state'], 'added')
        self.assertEqual(sections['queue_comparison']['state'], 'absent_both')
        self.assertEqual(sections['queue_summary']['metrics']['job_count']['delta'], 1)
        self.assertEqual(sections['queue_summary']['counts']['failed']['delta'], -1)
        self.assertEqual(sections['exchange_summary']['metrics']['ok']['delta'], 1)
        self.assertEqual(sections['nvidia_summary']['vram_distribution'], [
            {'vram_total_bytes': 4096 * 1024**2, 'previous': 1, 'current': 0, 'state': 'changed', 'delta': -1},
            {'vram_total_bytes': 8192 * 1024**2, 'previous': 1, 'current': 2, 'state': 'changed', 'delta': 1}])
        for flag, value in result.items():
            if flag.endswith('_verified') or flag == 'execution_authorized':
                self.assertIs(value, False)
        for raw in (encode(result), a2_compare.render_text(result).encode()):
            for private in (b'private-', b'620.70', b'00000000:01:00.0', b'a' * 64):
                self.assertNotIn(private, raw)

    def test_options_are_boolean_even_when_structured_inventory_is_absent(self):
        old, _, _, _ = reports()
        base = a2_verify.verify_json(metadata_report.parse_report(encode(old)))
        detailed = a2_verify.verify_json(metadata_report.parse_report(
            encode(old), structured_inventory=True))
        for previous, current in ((base, base), (base, detailed), (detailed, base),
                                  (detailed, detailed)):
            for bad in (None, 0, 1, 'false', []):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    a2_compare.compare_verified(previous, current, include_vram_distribution=bad)
            for good in (False, True):
                result = a2_compare.compare_verified(previous, current, include_vram_distribution=good)
                details = result.get('inventory_details_comparison', {})
                if previous is detailed and current is detailed:
                    self.assertEqual('vram_distribution' in details['fields'], good)
                else:
                    self.assertIsNone(details.get('fields'))

    def test_absence_unknown_zero_and_unchanged(self):
        old, _, options, _ = reports()
        base = a2_verify.verify_json(metadata_report.parse_report(encode(old)))
        previous = a2_verify.verify_json(metadata_report.parse_report(encode(old), **options))
        self.assertEqual(a2_compare.compare_verified(base, base)['manifest']['unchanged'], 3)
        removed = a2_compare.compare_verified(previous, base)['sections']
        self.assertEqual(removed['queue_summary']['state'], 'removed')
        self.assertIsNone(removed['queue_summary']['metrics']['job_count']['current'])
        for status in ('unavailable', 'observed'):
            current = a2_verify.verify_json(metadata_report.parse_report(
                encode(old), nvidia_payload=encode(nvidia_inventory.result(status))))
            result = a2_compare.compare_verified(previous, current)['sections']['nvidia_summary']
            expected = None if status == 'unavailable' else 0
            self.assertEqual(result['metrics']['received_records']['current'], expected)
            self.assertTrue(all(row['current'] == expected for row in result['vram_distribution']))
        # Uma FIFO vazia tem estado da cabeça desconhecido; não é False.
        current = a2_verify.verify_json(metadata_report.parse_report(
            encode(old), queue_payload=encode(snapshot([]))))
        fifo = a2_compare.compare_verified(previous, current)['sections']['queue_summary']['metrics']['fifo_head_exhausted']
        self.assertEqual(fifo, {'previous': False, 'current': None, 'state': 'unknown', 'delta': None})

    def test_all_format_pairs_and_zip_inconsistency(self):
        old, new, left, right = reports()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous, current = root / 'previous', root / 'current'
            expected = None
            for first in ('json', 'zip'):
                for second in ('json', 'zip'):
                    previous.write_bytes(metadata_report.parse_report(encode(old), output_format=first, **left))
                    current.write_bytes(metadata_report.parse_report(encode(new), output_format=second, **right))
                    result = a2_compare.compare_files(previous, current, previous_kind=first, current_kind=second)
                    if expected is None:
                        expected = result
                    self.assertEqual(result, expected)
            # Integridade estrutural válida mas HTML e JSON de observações diferentes.
            payload = build_stored_package('metadata', {
                'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
                'relatorio.json': metadata_report.parse_report(encode(old), **left),
                'relatorio.html': metadata_report.parse_report(encode(new), output_format='html', **right)})
            package_verify.verify_package(payload, 'metadata')
            current.write_bytes(payload)
            with self.assertRaises(ValueError):
                a2_compare.compare_files(previous, current, previous_kind='zip', current_kind='zip')
            # API antiga continua a devolver None.
            self.assertIsNone(a2_verify.verify_zip(previous.read_bytes()))

    def test_cli_errors_and_first_document_precedence(self):
        old, _, _, _ = reports()
        raw = metadata_report.parse_report(encode(old))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous, current = root / 'private-previous', root / 'private-current'
            command = [sys.executable, '-m', 'scripts.a2_compare',
                       '--previous', str(previous), '--current', str(current),
                       '--previous-kind', 'json', '--current-kind', 'json']
            previous.write_bytes(b'null')
            result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b'')
            previous.write_bytes(raw)
            for payload, code in ((None, 1), (b'null', 2), (b' ' * (MAX_PACKAGE_BYTES + 1), 2),
                                  (raw, 0)):
                if payload is not None:
                    current.write_bytes(payload)
                result = subprocess.run(command, cwd=ROOT, input=b'invalid',
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(b'private-', result.stderr)
                else:
                    self.assertEqual(json.loads(result.stdout)['manifest']['unchanged'], 3)
                    text = subprocess.run(command + ['--format', 'text'], cwd=ROOT,
                                          capture_output=True, timeout=15)
                    self.assertEqual(text.returncode, 0, text.stderr)
                    self.assertEqual(text.stdout, a2_compare.render_text(json.loads(result.stdout)).encode())
