"""Provas de reutilização de validações nas fronteiras CLI e montagem."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import benchmark_evidence as evidence, benchmark_evidence_compare as bench
from scripts import benchmark_suite as suite, hardware_compare, hardware_summary
from scripts import nvidia_telemetry as telemetry


class BenchmarkValidationPathsTests(unittest.TestCase):
    def test_compare_cli_validates_each_report_once(self):
        old = bench.fixture(1, 0)['benchmark']
        new = copy.deepcopy(old)
        new['revision_declared'] = 'b' * 40
        expected = suite.encode(suite.compare_reports(old, new))
        with tempfile.TemporaryDirectory() as directory:
            previous, current = (Path(directory) / name for name in ('old', 'new'))
            previous.write_bytes(suite.encode(old))
            current.write_bytes(suite.encode(new))
            events = []

            def read(path):
                events.append(('read', path))
                return original_read(path)

            def validate(report):
                events.append(('validate', report['revision_declared']))
                return original_validate(report)

            original_read = suite.read_report
            original_validate = suite.validate_report
            argv = ['benchmark_suite', 'compare', str(previous), str(current)]
            with (patch.object(sys, 'argv', argv),
                  patch.object(suite, 'read_report', side_effect=read),
                  patch.object(suite, 'validate_report', side_effect=validate),
                  patch.object(suite, 'write_output', return_value=0) as writer):
                self.assertEqual(suite.main(), 0)
                writer.assert_called_once_with(expected)
            self.assertEqual(events, [('read', previous), ('validate', 'a' * 40),
                                      ('read', current), ('validate', 'b' * 40)])

    def test_compare_invalid_first_preserves_error_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            previous, missing = (Path(directory) / name for name in ('old', 'missing'))
            previous.write_bytes(b'{}')
            with patch.object(suite, 'read_report', wraps=suite.read_report) as read:
                with self.assertRaises(ValueError):
                    suite.read_comparison(previous, missing)
                read.assert_called_once_with(previous)
            previous.write_bytes(suite.encode(bench.fixture(1, 0)['benchmark']))
            with self.assertRaises(OSError):
                suite.read_comparison(previous, missing)

    def test_assemble_matrix_once_and_context_v1_v2(self):
        data = bench.fixture(1, 0)
        data['before']['nvidia'] = data['after']['nvidia'] = None
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ('benchmark', 'before', 'after', 'tb', 'ta')]
            docs = [data['benchmark'], data['before']['inventory'], data['after']['inventory'],
                    telemetry.parse_telemetry(b'0000:01:00.0,8192,1024,7168,45,37.125'),
                    telemetry.result('unavailable')]
            for path, document in zip(paths, docs):
                path.write_bytes(evidence.encode(document))
            for options in ({}, {'telemetry_before': paths[3], 'telemetry_after': paths[4]}):
                expected = copy.deepcopy(data)
                if options:
                    expected.update(schema_version=2, telemetry={'before': docs[3], 'after': docs[4]})
                with (patch.object(suite, 'validate_report', wraps=suite.validate_report) as matrix,
                      patch.object(evidence, 'validate_observation',
                                   wraps=evidence.validate_observation) as observations):
                    actual = evidence.assemble(*paths[:3], inventory_kind='summary', **options)
                    self.assertEqual(matrix.call_count, 1)
                    self.assertEqual(observations.call_count, 2)
                self.assertEqual(actual, expected)
                self.assertEqual(evidence.validate_evidence(actual), expected)
            paths[4].write_bytes(b'{}')
            with self.assertRaises(ValueError):
                evidence.assemble(*paths[:3], inventory_kind='summary',
                                  telemetry_before=paths[3], telemetry_after=paths[4])
            paths[0].write_bytes(b'{}')
            with patch.object(evidence, 'read_observation', wraps=evidence.read_observation) as read:
                with self.assertRaises(ValueError):
                    evidence.assemble(*paths[:3], inventory_kind='summary')
                read.assert_not_called()

    def test_describe_cli_reuses_validated_session_and_inventories(self):
        for count in (1, 256):
            for distribution in (False, True):
                data = bench.fixture(count, 0)
                if distribution:
                    data.update(schema_version=2, telemetry={
                        'before': telemetry.result('unavailable'),
                        'after': telemetry.result('unsupported')})
                frozen = copy.deepcopy(data)
                # Referência: comparação pública, que valida novamente os inventários.
                with patch.object(evidence, '_compare_validated_observations',
                                  side_effect=evidence.compare_observations):
                    expected = evidence.render_session(
                        data, include_vram_distribution=distribution).encode('utf-8')
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / 'session.json'
                    path.write_bytes(evidence.encode(data))
                    argv = ['benchmark_evidence', 'describe', str(path)]
                    if distribution:
                        argv.append('--include-vram-distribution')
                    with (patch.object(sys, 'argv', argv),
                          patch.object(suite, 'validate_report', wraps=suite.validate_report) as matrix,
                          patch.object(hardware_summary, 'validate_summary',
                                       wraps=hardware_summary.validate_summary) as inv,
                          patch.object(hardware_compare, 'validate_summary',
                                       wraps=hardware_compare.validate_summary) as repeated,
                          patch.object(evidence, 'write_output', return_value=0) as writer):
                        self.assertEqual(evidence.main(), 0)
                        matrix.assert_called_once()
                        self.assertEqual(inv.call_count, 2)
                        repeated.assert_not_called()
                        writer.assert_called_once_with(expected)
                self.assertEqual(data, frozen)

    def test_public_render_keeps_validation_and_strict_option(self):
        data = bench.fixture(1, 0)
        with self.assertRaisesRegex(ValueError, 'Opção de distribuição inválida'):
            evidence.render_session(data, include_vram_distribution=1)
        for mutate in (
                lambda d: d.update(revision_verified=True),
                lambda d: d['benchmark']['cases'].pop(),
                lambda d: d['after']['inventory']['graphics'].update(received_records=999)):
            altered = copy.deepcopy(data)
            mutate(altered)
            with self.assertRaises(ValueError):
                evidence.render_session(altered)
