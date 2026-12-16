"""Provas diferenciais e medições da fase de correspondência de filas."""
import copy
import json
import random
import unittest
from unittest.mock import patch

from scripts import benchmark_queue_matching as bench, queue_compare as qc, queue_summary as qs
from scripts.queue_aggregate_contract import validate_queue_comparison


class QueueMatchingTests(unittest.TestCase):
    def assert_equal_baseline(self, old, new):
        old_summary, new_summary = qs.summarize_queue(old), qs.summarize_queue(new)
        args = old['jobs'], new['jobs'], old_summary, new_summary
        expected = bench.baseline_compare(*args)
        actual = qc._compare_validated(*args)
        self.assertEqual(bench.canonical(actual), bench.canonical(expected))
        self.assertEqual(actual, qc.compare_snapshots(old, new))
        validate_queue_comparison(actual)
        self.assertEqual(old_summary, qs.summarize_queue(old))
        self.assertEqual(new_summary, qs.summarize_queue(new))

    def test_scenarios_at_boundaries(self):
        for size in (1, 100, qs.MAX_JOBS):
            for scenario in bench.SCENARIOS:
                with self.subTest(size=size, scenario=scenario):
                    self.assert_equal_baseline(*bench.snapshots(size, scenario))
        old, new = bench.snapshots(100, 'empty')
        self.assert_equal_baseline(new, old)
        self.assert_equal_baseline(new, new)
        old, new = bench.snapshots(100, 'disjoint')
        self.assert_equal_baseline(new, old)

    def test_one_common_id_after_exclusive_prefix_and_tail(self):
        for size in (1, 100, qs.MAX_JOBS):
            old = bench.fixture(range(1, size + 1))
            for conflicting in (False, True):
                new = bench.fixture(range(size, 2 * size), changed=True)
                if conflicting:
                    new['jobs'][0]['key'] = 'different-key'
                self.assert_equal_baseline(old, new)
                self.assert_equal_baseline(new, old)
        old = bench.fixture([1])
        new = bench.fixture([1])
        new['jobs'][0]['adapter_id'] = 'different-adapter'
        self.assert_equal_baseline(old, new)
        self.assert_equal_baseline(new, old)

    def test_disjoint_or_empty_does_not_skip_validation(self):
        old, new = bench.snapshots(100, 'disjoint')
        for side in ('old', 'new'):
            left, right = copy.deepcopy(old), copy.deepcopy(new)
            chosen = left if side == 'old' else right
            chosen['jobs'][-1]['attempts'] = True
            with self.assertRaises(ValueError):
                qc.compare_snapshots(left, right)

    def test_random_pairs_and_input_preservation(self):
        rng = random.Random(245)
        for _ in range(500):
            def side():
                raw = bench.fixture(sorted(rng.sample(range(1, 151), rng.randrange(151))),
                                    current=bool(rng.randrange(2)), conflicts=True, changed=True)
                for job in raw['jobs']:
                    minimum = int(job['state'] in qs.NEEDS_ATTEMPT)
                    job['attempts'] = rng.choice((minimum, 1, qs.MAX_ATTEMPTS - 1, qs.MAX_ATTEMPTS))
                    if rng.randrange(5) == 0:
                        job['adapter_id'] = 'other-adapter'
                return raw
            old, new = side(), side()
            frozen = copy.deepcopy((old, new))
            self.assert_equal_baseline(old, new)
            self.assertEqual((old, new), frozen)

    def test_benchmark_rejects_divergence_and_invalid_parameters(self):
        for args in ((0, 'partial', 1), (True, 'partial', 1), (1, 'invalid', 1),
                     (1, 'partial', 0), (1, 'partial', 32)):
            with self.assertRaises(ValueError):
                bench.benchmark_case(*args)
        with patch.object(qc, '_compare_validated', return_value={}):
            with self.assertRaises(RuntimeError):
                bench.benchmark_case(1, 'partial', 1)

    def test_benchmark_measurements(self):
        for count in bench.SIZES:
            for scenario in bench.SCENARIOS:
                with self.subTest(count=count, scenario=scenario):
                    result = bench.benchmark_case(count, scenario, samples=31)
                    self.assertEqual(set(result['operations']), {'baseline', 'conservation'})
                    for metric in result['operations'].values():
                        self.assertGreaterEqual(metric['p95_ns'], metric['median_ns'])
                        self.assertGreaterEqual(metric['peak_traced_bytes'], 0)
                    print('QUEUE_MATCHING_BENCHMARK ' + json.dumps(result, sort_keys=True))

    def test_pipeline_measurements(self):
        # Custo de leitura/decode/validação comum; medir também o efeito
        # real desta mudança no percurso offline, sem limiares temporais.
        for count in (1, qs.MAX_JOBS):
            for scenario in bench.PIPELINE_SCENARIOS:
                with self.subTest(count=count, scenario=scenario):
                    result = bench.benchmark_pipeline_case(count, scenario, samples=9)
                    self.assertEqual(set(result['operations']), {'baseline', 'conservation'})
                    for metric in result['operations'].values():
                        self.assertGreaterEqual(metric['p95_ns'], metric['median_ns'])
                        self.assertGreaterEqual(metric['peak_traced_bytes'], 0)
                    print('QUEUE_MATCHING_PIPELINE ' + json.dumps(result, sort_keys=True))
        with patch.object(qc, 'read_comparison', return_value={}):
            with self.assertRaises(RuntimeError):
                bench.benchmark_pipeline_case(1, 'identical', 1)
