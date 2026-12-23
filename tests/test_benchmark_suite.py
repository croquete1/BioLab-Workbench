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
        metric['p95_ns'] = median if samples == 1 else int(median) + 10
    result = {**fixed, **dict.fromkeys(sizes, 123), 'samples': samples}
    if name == 'input':
        result.update(metric)
    else:
        result['operations'] = {key: dict(metric) for key in operations}
    return result


def report(samples=9, median=100, suite_id=suite.SUITE):
    return {'schema_version': 1, 'suite': suite_id, 'revision_declared': REVISION,
            'samples': samples,
            'environment': {'python': '3.15.3', 'implementation': 'CPython',
                            'os': 'linux', 'machine': 'x86_64'},
            'cases': [{'benchmark': spec[0], 'result': measured(spec, samples, median)}
                      for spec in suite.plan_for(suite_id)]}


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

    def test_matrix_stays_fixed_and_reader_drift_fails_before_measurement(self):
        specs = list(suite.plan())
        self.assertEqual(len(specs), 33)
        with patch.object(suite.reader, 'SIZES', (1,)), \
                patch.object(suite.comparison, 'SIZES', (1,)), \
                patch.object(suite.exchange, 'PAIRS', (1,)):
            self.assertEqual(list(suite.plan()), specs)
        for name, value in (('LIMIT', suite.INPUT_LIMIT + 1), ('FRAGMENT', 1)):
            with patch.object(suite.reader, name, value), \
                    patch.object(suite.reader, 'benchmark_case') as first:
                with self.assertRaises(ValueError):
                    suite.run_suite(REVISION, 1)
                first.assert_not_called()

    def test_full_real_suite_cli_roundtrip(self):
        # Exercitar todas as dimensões reais, incluindo limites máximos,
        # no comando publicado, sem impor tempos de desempenho.
        command = [sys.executable, '-m', 'scripts.benchmark_suite']
        result = subprocess.run(command + ['run', '--revision', REVISION, '--samples', '1'],
                                cwd=ROOT, capture_output=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        report = json.loads(result.stdout)
        self.assertEqual(len(report['cases']), 33)
        self.assertEqual(report['samples'], 1)
        self.assertEqual(len(suite.validate_report(report)), 33)
        self.assertLessEqual(len(result.stdout), suite.MAX_REPORT)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'baseline.json'
            path.write_bytes(result.stdout)
            compared = subprocess.run(command + ['compare', str(path), str(path)],
                                      cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual(compared.returncode, 0, compared.stderr)
        self.assertEqual(compared.stderr, b'')
        for case in json.loads(compared.stdout)['cases']:
            for values in case['operations'].values():
                self.assertEqual(values['peak_change_bytes'], 0)
                self.assertEqual(values['median_speedup'],
                                 1 if values['previous']['median_ns'] else None)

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

    def test_production_validates_each_case_once_and_preserves_output(self):
        for suite_id in suite.SUITES:
            specs = list(suite.plan_for(suite_id))

            def fake(spec):
                def run(*args, samples):
                    self.assertEqual(args, spec[2])
                    return measured(spec, samples)
                return run

            patched = [(spec[0], fake(spec), *spec[2:]) for spec in specs]
            expected = report(samples=1, suite_id=suite_id)
            with (patch.object(suite, 'plan_for', return_value=iter(patched)) as plan,
                  patch.object(suite, 'environment', return_value=expected['environment']),
                  patch.object(suite, 'validate_case', wraps=suite.validate_case) as check):
                actual = suite.run_suite(REVISION, 1, suite_id)
                plan.assert_called_once_with(suite_id)
                self.assertEqual(check.call_count, len(specs))
            self.assertEqual(suite.encode(actual), suite.encode(expected))
            self.assertEqual(len(suite.validate_report(actual)), len(specs))

    def test_production_rejects_bad_case_before_next_and_bad_environment(self):
        with patch.object(suite.reader, 'benchmark_case', return_value={}) as run:
            with self.assertRaises(ValueError):
                suite.run_suite(REVISION, 1)
            run.assert_called_once()
        specs = list(suite.plan())
        patched = [(spec[0], (lambda *args, samples, spec=spec: measured(spec, samples)),
                    *spec[2:]) for spec in specs]
        with (patch.object(suite, 'plan_for', return_value=iter(patched)),
              patch.object(suite, 'environment', return_value={'private': True})):
            with self.assertRaises(ValueError):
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
            lambda x: x['cases'][0]['result'].update(median_ns=5e-324),
            lambda x: x['cases'][0]['result'].update(median_ns=1.5),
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

    def test_metric_precision_and_workload_bounds(self):
        old = report(samples=2, median=100.5)
        suite.validate_report(old)
        altered = copy.deepcopy(old)
        altered['cases'][0]['result']['median_ns'] = 1.25
        with self.assertRaises(ValueError):
            suite.validate_report(altered)
        for name in ('exchange', 'queue_compare', 'a2_export'):
            index = next(i for i, case in enumerate(old['cases']) if case['benchmark'] == name)
            spec = list(suite.plan())[index]
            for key in spec[4]:
                altered = copy.deepcopy(old)
                altered['cases'][index]['result'][key] = suite.SIZE_LIMITS[key] + 1
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    suite.validate_report(altered)
        single = report(samples=1)
        item = next(case for case in single['cases'] if case['benchmark'] == 'queue_compare')
        item['result']['operations']['retained']['p95_ns'] += 1
        with self.assertRaises(ValueError):
            suite.validate_report(single)

    def test_v2_fixed_matrix_and_compatibility(self):
        v1 = list(suite.plan_for(suite.SUITE))
        v2 = list(suite.plan_for(suite.SUITE_V2))
        self.assertEqual(len(v2), 63)
        self.assertEqual(v2[:33], v1)
        self.assertEqual([spec[0] for spec in v2[33:]],
                         ['queue_matching'] * 18 + ['queue_pipeline'] * 9 + ['a2_verify'] * 3)
        self.assertEqual([spec[3]['scenario'] for spec in v2[33:39]],
                         ['identical', 'partial', 'conflicts', 'disjoint', 'interleaved', 'empty'])
        self.assertEqual(v2[38][3]['current_jobs'], 0)
        self.assertEqual(v2[-1][3], {'references_per_manifest': 256, 'union_entries': 512})
        with patch.object(suite.matching, 'SIZES', (1,)), \
                patch.object(suite.matching, 'SCENARIOS', ('empty',)), \
                patch.object(suite.verifier, 'SIZES', (1,)):
            self.assertEqual(list(suite.plan_for(suite.SUITE_V2)), v2)
        old, new = report(suite_id=suite.SUITE_V2), report(median=50, suite_id=suite.SUITE_V2)
        self.assertEqual(len(suite.validate_report(old)), 63)
        compared = suite.compare_reports(old, new)
        self.assertEqual(compared['suite'], suite.SUITE_V2)
        self.assertEqual(len(compared['cases']), 63)
        for case in compared['cases']:
            for metric in case['operations'].values():
                self.assertEqual(metric['median_speedup'], 2)
        for first, second in ((report(), old), (old, report())):
            with self.assertRaises(ValueError):
                suite.compare_reports(first, second)
        for mutate in (
                lambda x: x.update(suite=suite.SUITE),
                lambda x: x.update(suite='offline-software-v3'),
                lambda x: x['cases'].pop(),
                lambda x: x['cases'][33]['result'].update(scenario='empty'),
                lambda x: x['cases'][38]['result'].update(current_jobs=True),
                lambda x: x['cases'][-1]['result'].update(union_entries=511),
                lambda x: x['cases'][-1]['result'].update(package_bytes=1048577),
                lambda x: x['cases'][-1]['result']['operations'].pop('borrowed')):
            altered = copy.deepcopy(old)
            mutate(altered)
            with self.assertRaises(ValueError):
                suite.validate_report(altered)
        with patch.object(suite.reader, 'benchmark_case') as first:
            with self.assertRaises(ValueError):
                suite.run_suite(REVISION, 1, 'unknown-suite')
            first.assert_not_called()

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
