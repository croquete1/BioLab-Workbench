"""Provas de comparação marginal, conservação e publicação offline."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import report_audit_contract as audit, report_audit_compare as compare

ROOT = Path(__file__).resolve().parents[1]


def report(items):
    return {'schema_version': audit.version_for_kinds(kind for kind, _ in items),
            'scope': 'explicit_local_documents', **dict.fromkeys(audit.FLAGS, False),
            'requested': len(items),
            'counts': {state: sum(s == state for _, s in items) for state in audit.STATES},
            'items': [{'position': i, 'kind': kind, 'state': state}
                      for i, (kind, state) in enumerate(items, 1)]}


def fixtures():
    return (report([('benchmark', 'invalid'), ('inventory-summary', 'coherent'),
                    ('inventory-summary', 'unreadable')]),
            report([('workspace-notebook', 'coherent'), ('inventory-summary', 'invalid')]))


class AuditCompareTests(unittest.TestCase):
    def test_mixed_versions_and_marginal_differences(self):
        previous, current = fixtures()
        original = copy.deepcopy((previous, current))
        data = compare.compare(previous, current)
        self.assertEqual((previous, current), original)
        self.assertEqual(data['source_versions'], {'previous': 1, 'current': 7})
        self.assertEqual(data['requested'], compare.metrics(3, 2))
        self.assertEqual(data['counts']['unreadable'], compare.metrics(1, 0))
        groups = {row['kind']: row['counts'] for row in data['kinds']}
        self.assertEqual(groups['benchmark']['invalid'], compare.metrics(1, 0))
        self.assertEqual(groups['inventory-summary']['invalid'], compare.metrics(0, 1))
        self.assertEqual(groups['workspace-notebook']['coherent'], compare.metrics(0, 1))
        self.assertEqual(compare.decode_comparison(compare.render(data, 'json')), data)
        self.assertIn('não identifica documentos', compare.render(data, 'text').decode())
        reversed_items = [(row['kind'], row['state']) for row in reversed(previous['items'])]
        self.assertEqual(compare.compare(report(reversed_items), current), data)
        reverse = compare.compare(current, previous)
        self.assertEqual(reverse['requested']['delta'], -data['requested']['delta'])
        self.assertTrue(all(reverse['counts'][s]['delta'] == -data['counts'][s]['delta']
                            for s in audit.STATES))

    def test_v8_sources_require_comparison_v2_and_preserve_legacy(self):
        old, legacy = fixtures()
        v1 = compare.compare(old, legacy)
        self.assertEqual(v1['schema_version'], 1)
        self.assertEqual(compare.decode_comparison(compare.render(v1, 'json')), v1)
        current = report([('workspace-zip', 'invalid'), ('audit-comparison', 'coherent')])
        v2 = compare.compare(old, current)
        self.assertEqual(v2['schema_version'], 2)
        self.assertEqual(v2['source_versions'], {'previous': 1, 'current': 8})
        self.assertEqual(compare.decode_comparison(compare.render(v2, 'json')), v2)
        for data, version in ((v1, 2), (v2, 1)):
            with self.assertRaises(ValueError):
                compare.validate_comparison(dict(data, schema_version=version))
        bad = copy.deepcopy(v2)
        bad['source_versions']['current'] = 7
        with self.assertRaises(ValueError):
            compare.validate_comparison(bad)
        self.assertEqual(compare.compare(current, old)['schema_version'], 2)

    def test_maximum_and_zero_differences(self):
        items = [(kind, audit.STATES[i % 3]) for i, kind in enumerate(audit.KINDS)]
        items.extend([items[0]] * (audit.MAX_ITEMS - len(items)))
        first = report(items)
        data = compare.compare(first, first)
        self.assertEqual(data['requested'], compare.metrics(32, 32))
        self.assertEqual(len(data['kinds']), len(audit.KINDS))
        self.assertTrue(all(v['delta'] == 0 for row in data['kinds']
                            for v in row['counts'].values()))
        self.assertLessEqual(len(compare.render(data, 'json')), compare.MAX_COMPARISON)
        second = report([('workspace-zip', 'invalid')] * 32)
        data = compare.compare(report([('benchmark', 'coherent')] * 32), second)
        self.assertEqual(data['counts']['coherent']['delta'], -32)
        self.assertEqual(data['counts']['invalid']['delta'], 32)
        compare.validate_comparison(data)

    def test_rejects_forged_comparison_and_invalid_inputs(self):
        previous, current = fixtures()
        data = compare.compare(previous, current)
        for mutate in (
                lambda d: d.update(schema_version=True),
                lambda d: d.update(execution_authorized=True),
                lambda d: d.update(extra='private'),
                lambda d: d['source_versions'].update(current=6),
                lambda d: d['source_versions'].update(previous=True),
                lambda d: d['requested'].update(delta=True),
                lambda d: d['counts']['coherent'].update(delta=9),
                lambda d: d['counts'].update(extra={}),
                lambda d: d['kinds'].append(copy.deepcopy(d['kinds'][0])),
                lambda d: d['kinds'].reverse(),
                lambda d: d['kinds'][0].update(kind='unknown'),
                lambda d: d['kinds'][0]['counts']['invalid'].update(previous=0, delta=0),
                lambda d: d['kinds'][0]['counts']['invalid'].update(previous=33, delta=-33)):
            invalid = copy.deepcopy(data)
            mutate(invalid)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                compare.decode_comparison(json.dumps(invalid).encode())
        for payload in (b'null', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff',
                        b' ' * (compare.MAX_COMPARISON + 1)):
            with self.assertRaises(ValueError):
                compare.decode_comparison(payload)
        current['counts']['coherent'] = 0
        with self.assertRaises(ValueError):
            compare.compare(previous, current)

    def test_cli_publication_verification_and_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old, new, out = [root / name for name in ('private-old', 'private-new', 'output')]
            previous, current = fixtures()
            old.write_bytes(audit.encode_report(previous))
            new.write_bytes(audit.encode_report(current))
            original = (old.read_bytes(), new.read_bytes())

            def run(*args):
                return subprocess.run([sys.executable, '-m', 'scripts.report_audit_compare',
                                       *map(str, args)], cwd=ROOT, capture_output=True, timeout=30)

            expected = run('compare', old, new)
            self.assertEqual((expected.returncode, expected.stderr), (0, b''))
            self.assertNotIn(b'private-', expected.stdout)
            self.assertEqual(run('compare', old, new, '--output', out).returncode, 0)
            self.assertEqual(out.read_bytes(), expected.stdout)
            for path in (old, new, out):
                result = run('compare', old, new, '--output', path)
                self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertEqual((old.read_bytes(), new.read_bytes()), original)
            old.unlink()
            new.unlink()
            self.assertEqual(run('verify', out).stdout, expected.stdout)
            self.assertEqual(run('verify', out, '--format', 'text').returncode, 0)
            result = run('compare', old, new, '--output', old)
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertFalse(old.exists())
            out.write_bytes(b'null')
            result = run('verify', out, '--output', old)
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(old.exists())
            self.assertEqual(set(root.iterdir()), {out})
