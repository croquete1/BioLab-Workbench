"""Provas da metodologia; sem thresholds de tempo ou memória em CI."""
import tracemalloc
import unittest
from unittest.mock import patch

from scripts import benchmark_exchange_log as bench


class BenchmarkExchangeLogTests(unittest.TestCase):
    def test_equivalent_producers_and_units(self):
        result = bench.benchmark_case(2, 17, samples=1)
        self.assertEqual(result['pairs'], 2)
        self.assertEqual(result['frame_bytes'], 17)
        self.assertEqual(result['samples'], 1)
        self.assertGreater(result['envelope_bytes'], 68)
        self.assertEqual(set(result['operations']), {'retained', 'pairwise'})
        for operation in result['operations'].values():
            self.assertGreaterEqual(operation['median_ns'], 0)
            self.assertGreaterEqual(operation['peak_traced_bytes'], 0)
        self.assertFalse(tracemalloc.is_tracing())

    def test_invalid_inputs_and_wrong_result(self):
        for count, size, samples in ((0, 1, 1), (33, 1, 1), (1, 0, 1),
                                     (1, 66561, 1), (1, 1, 0), (1, 1, 32)):
            with self.assertRaises(ValueError):
                bench.benchmark_case(count, size, samples)
        with patch.object(bench.ep, 'pack_files', return_value=b'wrong'):
            with self.assertRaisesRegex(RuntimeError, 'divergente'):
                bench.benchmark_case(2, 17, samples=1)

    def test_trace_stops_on_failure(self):
        original = bench.ep.pack_files

        def fail_when_tracing(*args):
            if tracemalloc.is_tracing():
                raise OSError('fixture')
            return original(*args)

        with patch.object(bench.ep, 'pack_files', side_effect=fail_when_tracing):
            with self.assertRaises(OSError):
                bench.benchmark_case(2, 17, samples=1)
        self.assertFalse(tracemalloc.is_tracing())
