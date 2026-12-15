"""Provas do benchmark da validação de filas, sem thresholds temporais."""
import json
import tracemalloc
import unittest
from unittest.mock import patch

from scripts import benchmark_queue_validation as bench


class BenchmarkQueueValidationTests(unittest.TestCase):
    def test_equivalent_validation_repeated_and_distinct(self):
        for count, distinct in ((1, 1), (10000, 1), (10000, 32), (10000, 10000)):
            with self.subTest(count=count, distinct=distinct):
                result = bench.benchmark_case(count, distinct, samples=3)
                self.assertEqual(result['jobs'], count)
                self.assertEqual(result['distinct_adapters'], distinct)
                self.assertEqual(result['samples'], 3)
                self.assertEqual(set(result['operations']), {'cached', 'uncached'})
                for operation in result['operations'].values():
                    self.assertGreaterEqual(operation['median_ns'], 0)
                    self.assertGreaterEqual(operation['p95_ns'], operation['median_ns'])
                    self.assertGreaterEqual(operation['peak_traced_bytes'], 0)
                self.assertFalse(tracemalloc.is_tracing())
                print('QUEUE_VALIDATION_BENCHMARK ' + json.dumps(
                    {**bench.environment(), **result}, sort_keys=True, allow_nan=False))

    def test_invalid_parameters_and_trace_cleanup(self):
        for args in ((0, 1, 1), (1, 0, 1), (1, 2, 1), (10001, 1, 1),
                     (1, 1, 0), (1, 1, 32), (1, True, 1)):
            with self.assertRaises(ValueError):
                bench.benchmark_case(*args)
        original = bench.qs.summarize_queue
        factory = bench.qs._make_adapter_validator

        def fail_when_tracing(data):
            if tracemalloc.is_tracing():
                raise OSError('fixture')
            return original(data)

        with patch.object(bench.qs, 'summarize_queue', side_effect=fail_when_tracing):
            with self.assertRaises(OSError):
                bench.benchmark_case(1, 1, samples=1)
        self.assertFalse(tracemalloc.is_tracing())
        self.assertIs(bench.qs._make_adapter_validator, factory)
