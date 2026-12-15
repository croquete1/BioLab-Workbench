"""Provas da metodologia; nunca exigir um tempo ou pico específico no CI."""
import tracemalloc
import unittest
from unittest.mock import patch

from scripts import benchmark_input as bench


class BenchmarkInputTests(unittest.TestCase):
    def test_synthetic_cases_report_units_and_modes(self):
        for fragmented in (False, True):
            with self.subTest(fragmented=fragmented):
                result = bench.benchmark_case(17, fragmented, samples=1)
                self.assertEqual(result['size_bytes'], 17)
                self.assertEqual(result['fragment_bytes'], bench.FRAGMENT if fragmented else None)
                self.assertEqual(result['samples'], 1)
                self.assertGreater(result['calls_per_sample'], 0)
                self.assertGreaterEqual(result['median_ns'], 0)
                self.assertGreaterEqual(result['peak_traced_bytes'], 0)
                self.assertFalse(tracemalloc.is_tracing())

    def test_wrong_bytes_abort_before_measurement(self):
        with patch.object(bench, 'read_bounded', return_value=b'wrong'):
            with self.assertRaisesRegex(RuntimeError, 'divergente'):
                bench.benchmark_case(17, False, samples=1)
        self.assertFalse(tracemalloc.is_tracing())

    def test_trace_is_stopped_on_measurement_failure(self):
        original = bench.read_bounded

        def fail_when_tracing(stream, limit):
            if tracemalloc.is_tracing():
                raise OSError('fixture')
            return original(stream, limit)

        with patch.object(bench, 'read_bounded', side_effect=fail_when_tracing):
            with self.assertRaises(OSError):
                bench.benchmark_case(17, False, samples=1)
        self.assertFalse(tracemalloc.is_tracing())
