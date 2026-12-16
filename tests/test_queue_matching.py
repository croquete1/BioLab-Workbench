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

    def test_prefix_alignment_both_directions_and_missing_exact_id(self):
        # O primeiro ID do lado posterior pode não existir no outro lado.
        # A pesquisa tem de devolver o ponto de inserção, não omitir o
        # primeiro candidato seguinte; testar também conflito nesse ID.
        old = bench.fixture(range(2, 20_001, 2))
        new = bench.fixture([19_997, 19_998, 20_000, 20_001], changed=True)
        for conflict in (False, True):
            right = copy.deepcopy(new)
            if conflict:
                right['jobs'][1]['adapter_id'] = 'other-adapter'
            for left, current in ((old, right), (right, old)):
                with self.subTest(conflict=conflict, reverse=left is right):
                    with patch.object(qc, 'bisect_left', wraps=qc.bisect_left) as align:
                        actual = qc.compare_snapshots(left, current)
                    align.assert_called_once()
                    self.assertEqual(actual['matched'], 2 - int(conflict))
                    self.assertEqual(actual['identity_conflicts'], int(conflict))
                    self.assert_equal_baseline(left, current)

    def test_alignment_preserves_validation_of_skipped_prefix(self):
        old = bench.fixture(range(1, 101))
        new = bench.fixture(range(99, 199), changed=True)
        for invalid in (True, -1, qs.MAX_ATTEMPTS + 1):
            left = copy.deepcopy(old)
            left['jobs'][0]['attempts'] = invalid
            for previous, current in ((left, new), (new, left)):
                with self.subTest(invalid=invalid, reverse=previous is new):
                    with patch.object(qc, 'bisect_left', wraps=qc.bisect_left) as align:
                        with self.assertRaises(ValueError):
                            qc.compare_snapshots(previous, current)
                    align.assert_not_called()

    def test_alignment_avoids_search_for_same_start_empty_or_disjoint(self):
        for scenario in ('identical', 'conflicts', 'empty', 'disjoint'):
            with self.subTest(scenario=scenario):
                old, new = bench.snapshots(100, scenario)
                with patch.object(qc, 'bisect_left', wraps=qc.bisect_left) as align:
                    actual = qc.compare_snapshots(old, new)
                align.assert_not_called()
                expected = bench.baseline_compare(old['jobs'], new['jobs'],
                                                   qs.summarize_queue(old), qs.summarize_queue(new))
                self.assertEqual(actual, expected)
