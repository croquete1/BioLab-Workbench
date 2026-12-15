"""Provas da equivalência e metodologia do benchmark A2."""
import json
import tracemalloc
import unittest
from unittest.mock import patch

from scripts import benchmark_a2_export as bench


class BenchmarkA2ExportTests(unittest.TestCase):
    def test_equivalent_export_small_and_maximum(self):
        for count in (1, bench.qs.MAX_JOBS):
            with self.subTest(count=count):
                result = bench.benchmark_case(count, samples=3)
                self.assertEqual(result['jobs_per_snapshot'], count)
                self.assertEqual(result['samples'], 3)
                self.assertGreater(result['package_bytes'], 0)
                self.assertEqual(set(result['operations']), {'retained', 'projected'})
                for operation in result['operations'].values():
                    self.assertGreaterEqual(operation['median_ns'], 0)
                    self.assertGreaterEqual(operation['p95_ns'], operation['median_ns'])
                    self.assertGreaterEqual(operation['peak_traced_bytes'], 0)
                self.assertFalse(tracemalloc.is_tracing())
                # Evidência observacional no job existente; não impor tempos.
                print('A2_EXPORT_BENCHMARK ' + json.dumps(
                    {**bench.environment(), **result}, sort_keys=True, allow_nan=False))

    def test_invalid_parameters_and_divergence(self):
        for count, samples in ((0, 1), (10001, 1), (1, 0), (1, 32), (True, 1)):
            with self.assertRaises(ValueError):
                bench.benchmark_case(count, samples)
        with patch.object(bench.mr, '_read_report', return_value=b'divergent'):
            with self.assertRaisesRegex(RuntimeError, 'divergente'):
                bench.benchmark_case(1, samples=1)

    def test_trace_stops_on_failure(self):
        original = bench.mr._read_report

        def fail_when_tracing(*args):
            if tracemalloc.is_tracing():
                raise OSError('fixture')
            return original(*args)

        with patch.object(bench.mr, '_read_report', side_effect=fail_when_tracing):
            with self.assertRaises(OSError):
                bench.benchmark_case(1, samples=1)
        self.assertFalse(tracemalloc.is_tracing())
