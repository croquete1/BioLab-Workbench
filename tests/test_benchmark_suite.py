"""Provas da matriz fixa e da comparação de medições declaradas."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import benchmark_suite as suite

ROOT = Path(__file__).resolve().parents[1]
REVISION = 'a' * 40


def measured(spec, samples, median=100):
    name, _, _, fixed, sizes, operations, p95 = spec
    metric = {'median_ns': median, 'peak_traced_bytes': 400}
    if p95:
        metric['p95_ns'] = median + 10
    result = {**fixed, **dict.fromkeys(sizes, 123), 'samples': samples}
    if name == 'input':
        result.update(metric)
    else:
        result['operations'] = {key: dict(metric) for key in operations}
    return result


def report(samples=9, median=100):
    return {'schema_version': 1, 'suite': suite.SUITE, 'revision_declared': REVISION,
            'samples': samples,
            'environment': {'python': '3.15.3', 'implementation': 'CPython',
                            'os': 'linux', 'machine': 'x86_64'},
            'cases': [{'benchmark': spec[0], 'result': measured(spec, samples, median)}
                      for spec in suite.plan()]}


class BenchmarkSuiteTests(unittest.TestCase):
    def test_real_minimum_cases_match_contract(self):
        seen = set()
        for spec in suite.plan():
            name, runner, args, *_ = spec
            if name in seen:
                continue
            seen.add(name)
            with self.subTest(name=name):
                suite.validate_case({'benchmark': name, 'result': runner(*args, samples=1)},
                                    spec, 1)
        self.assertEqual(seen, {'input', 'exchange', 'queue_compare', 'queue_validation', 'a2_export'})

    def test_run_fixed_matrix_and_no_partial_result(self):
        specs = list(suite.plan())
        calls = []

        def fake(spec):
            def run(*args, samples):
                calls.append((spec[0], args, samples))
                return measured(spec, samples)
            return run

        patched = [(spec[0], fake(spec), *spec[2:]) for spec in specs]
        with patch.object(suite, 'plan', side_effect=lambda: iter(patched)):
            actual = suite.run_suite(REVISION, 3)
            self.assertEqual(actual['samples'], 3)
            self.assertEqual(len(actual['cases']), len(specs))
            self.assertEqual(calls, [(spec[0], spec[2], 3) for spec in specs])
        with patch.object(suite.reader, 'benchmark_case', side_effect=RuntimeError('private')):
            with self.assertRaises(RuntimeError):
                suite.run_suite(REVISION, 1)

    def test_compare_individual_measurements_and_environment(self):
        old, new = report(), report(median=50)
        new['environment']['os'] = 'win32'
        new['revision_declared'] = 'b' * 40
        result = suite.compare_reports(old, new)
        self.assertFalse(result['environment_labels_equal'])
        self.assertFalse(result['same_machine_verified'])
        self.assertFalse(result['revision_verified'])
        self.assertNotIn('speedup', result)
        for case in result['cases']:
            for metric in case['operations'].values():
                self.assertEqual(metric['median_speedup'], 2)
                self.assertEqual(metric['peak_change_bytes'], 0)
        new['cases'][0]['result']['median_ns'] = 0
        self.assertIsNone(suite.compare_reports(old, new)['cases'][0]['operations']['current']['median_speedup'])

    def test_invalid_or_noncomparable_reports(self):
        old = report()
        mutations = (
            lambda x: x.update(schema_version=True),
            lambda x: x.update(revision_declared='bad'),
            lambda x: x.update(samples=True),
            lambda x: x['environment'].update(host='private'),
            lambda x: x['cases'].pop(),
            lambda x: x['cases'].reverse(),
            lambda x: x['cases'][0]['result'].update(size_bytes=True),
            lambda x: x['cases'][0]['result'].update(samples=8),
            lambda x: x['cases'][0]['result'].update(median_ns=float('nan')),
            lambda x: x['cases'][0]['result'].update(median_ns=float('inf')),
            lambda x: x['cases'][0]['result'].update(peak_traced_bytes=True),
            lambda x: x['cases'][0]['result'].update(peak_traced_bytes=1.5),
        )
        for mutate in mutations:
            altered = copy.deepcopy(old)
            mutate(altered)
            with self.assertRaises(ValueError):
                suite.compare_reports(old, altered)
        with self.assertRaises(ValueError):
            suite.compare_reports(old, report(samples=3))
        altered = copy.deepcopy(old)
        case = next(c for c in altered['cases'] if c['benchmark'] == 'exchange')
        case['result']['envelope_bytes'] += 1
        with self.assertRaises(ValueError):
            suite.compare_reports(old, altered)
        altered = copy.deepcopy(old)
        case = next(c for c in altered['cases'] if c['benchmark'] == 'queue_compare')
        case['result']['operations']['retained']['p95_ns'] = 0
        with self.assertRaises(ValueError):
            suite.compare_reports(old, altered)

    def test_compare_cli_transport_and_invalid_data(self):
        with tempfile.TemporaryDirectory() as directory:
            old, new = (Path(directory) / name for name in ('old', 'new'))
            old.write_bytes(suite.encode(report()))
            command = [sys.executable, '-m', 'scripts.benchmark_suite', 'compare', str(old), str(new)]
            for data, code in ((suite.encode(report()), 0), (b'{"private":true}', 2),
                               (b'{"a":1,"a":2}', 2), (b' ' * (suite.MAX_REPORT + 1), 2),
                               (None, 1)):
                if data is None:
                    new.unlink()
                else:
                    new.write_bytes(data)
                result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(b'private', result.stderr)
                else:
                    self.assertEqual(result.stderr, b'')
                    self.assertEqual(json.loads(result.stdout), suite.compare_reports(report(), report()))
