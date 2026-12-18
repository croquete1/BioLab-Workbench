"""Provas da metodologia, sem limites temporais artificiais no CI."""
import tracemalloc
import unittest
from unittest.mock import patch

from scripts import benchmark_queue_compare as bench


class BenchmarkQueueCompareTests(unittest.TestCase):
    def test_equivalent_comparisons_and_units(self):
        result = bench.benchmark_case(28, samples=1)
        self.assertEqual(result['jobs_per_snapshot'], 28)
        self.assertEqual(result['samples'], 1)
        self.assertGreater(result['previous_bytes'], 0)
        self.assertGreater(result['current_bytes'], 0)
        self.assertEqual(set(result['operations']), {'retained', 'single_validation'})
        for operation in result['operations'].values():
            self.assertGreaterEqual(operation['median_ns'], 0)
            self.assertEqual(operation['p95_ns'], operation['median_ns'])
            self.assertGreaterEqual(operation['peak_traced_bytes'], 0)
        self.assertFalse(tracemalloc.is_tracing())

    def test_invalid_parameters_and_divergence(self):
        for count, samples in ((0, 1), (10001, 1), (1, 0), (1, 32), (True, 1)):
            with self.assertRaises(ValueError):
                bench.benchmark_case(count, samples)
        with patch.object(bench.qc, 'read_comparison', return_value={}):
            with self.assertRaisesRegex(RuntimeError, 'divergente'):
                bench.benchmark_case(1, samples=1)

    def test_trace_stops_on_failure(self):
        original = bench.qc.read_comparison

        def fail_when_tracing(*args):
            if tracemalloc.is_tracing():
                raise OSError('fixture')
            return original(*args)

        with patch.object(bench.qc, 'read_comparison', side_effect=fail_when_tracing):
            with self.assertRaises(OSError):
                bench.benchmark_case(1, samples=1)
        self.assertFalse(tracemalloc.is_tracing())
