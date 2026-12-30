"""Provas sintéticas das sessões v2 e da compatibilidade com evidência v1."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import benchmark_evidence as evidence, benchmark_session as session
from scripts import benchmark_suite as suite, nvidia_telemetry as telemetry, report_audit
from tests.test_benchmark_session import REVISION, observations, report
from tests.test_vram_distribution import inventory, session as max_session
from scripts.hardware_summary import MAX_UINT64

ROOT = Path(__file__).resolve().parents[1]
ROW = b'0000:01:00.0,8192,1024,7168,45,37.125'


def fixture():
    with (patch.object(session.hardware_inventory, 'inventory', side_effect=observations()),
          patch.object(suite, 'run_suite', side_effect=report),
          patch.object(telemetry, 'capture') as capture):
        data = session.run_session(REVISION, 1, suite.SUITE_V2)
        capture.assert_not_called()
    return data


def attach(data, before, after):
    return evidence.validate_evidence(dict(data, schema_version=2,
                                      telemetry={'before': before, 'after': after}))


class BenchmarkTelemetryContextTests(unittest.TestCase):
    def test_capture_is_opt_in_and_ordered(self):
        for enabled in (False, True):
            events = []
            inventories = iter(observations())
            readings = iter((telemetry.parse_telemetry(ROW), telemetry.result('unavailable')))

            def observe():
                events.append('inventory')
                return next(inventories)

            def capture():
                events.append('telemetry')
                return next(readings)

            def measure(*args):
                events.append('suite')
                return report(*args)

            with (patch.object(session.hardware_inventory, 'inventory', side_effect=observe),
                  patch.object(suite, 'run_suite', side_effect=measure),
                  patch.object(telemetry, 'capture', side_effect=capture),
                  patch.object(telemetry, 'validate_report', wraps=telemetry.validate_report) as validate,
                  patch.object(evidence, 'validate_observation', wraps=evidence.validate_observation) as obs,
                  patch.object(session.nvidia_inventory, 'inventory') as nv):
                data = session.run_session(REVISION, 1, suite.SUITE_V2, include_telemetry=enabled)
                nv.assert_not_called()
                self.assertEqual(validate.call_count, 2 if enabled else 0)
                self.assertEqual(obs.call_count, 2)
            step = ['inventory', 'telemetry'] if enabled else ['inventory']
            self.assertEqual(events, step + ['suite'] + step)
            self.assertEqual(data['schema_version'], 2 if enabled else 1)
            if enabled:
                self.assertEqual(data['telemetry']['after']['status'], 'unavailable')
                self.assertEqual(data['telemetry']['before']['records'][0]['power_milliwatts'], 37125)
                self.assertNotIn(b'0000:01:00.0', evidence.encode(data))
            else:
                self.assertEqual(evidence.encode(data), evidence.encode(fixture()))

    def test_reject_invalid_telemetry_before_measurement(self):
        with (patch.object(session.hardware_inventory, 'inventory', side_effect=observations()) as inv,
              patch.object(telemetry, 'capture', return_value={}) as capture,
              patch.object(suite, 'run_suite') as run):
            with self.assertRaises(ValueError):
                session.run_session(REVISION, 1, suite.SUITE_V2, include_telemetry=1)
            inv.assert_not_called()
            capture.assert_not_called()
            with self.assertRaises(ValueError):
                session.run_session(REVISION, 1, suite.SUITE_V2, include_telemetry=True)
            run.assert_not_called()
        for bad in ({}, dict(telemetry.result('unavailable'), energy_consumption_verified=True)):
            with (self.subTest(bad=bad),
                  patch.object(session.hardware_inventory, 'inventory', side_effect=observations()) as inv,
                  patch.object(telemetry, 'capture', side_effect=[telemetry.result('unavailable'), bad]) as capture,
                  patch.object(suite, 'run_suite', return_value=report()) as run,
                  patch.object(sys, 'argv', ['benchmark_session', '--revision', REVISION,
                                              '--samples', '1', '--include-telemetry']),
                  patch.object(session, 'write_output') as writer,
                  patch.object(session, 'report_error', side_effect=lambda _, code: code)):
                self.assertEqual(session.main(), 2)
                self.assertEqual(inv.call_count, 2)
                self.assertEqual(capture.call_count, 2)
                run.assert_called_once()
                writer.assert_not_called()

    def test_version_contract_and_comparison(self):
        old = fixture()
        observed = telemetry.parse_telemetry(ROW)
        unavailable = telemetry.result('unavailable')
        new = attach(old, observed, unavailable)
        for mutate in (
                lambda x: x.update(schema_version=True),
                lambda x: x.update(schema_version=1),
                lambda x: x.update(telemetry=None),
                lambda x: x['telemetry'].pop('after'),
                lambda x: x['telemetry'].update(after=None),
                lambda x: x['telemetry']['before'].update(energy_consumption_verified=True)):
            altered = copy.deepcopy(new)
            mutate(altered)
            with self.assertRaises(ValueError):
                evidence.validate_evidence(altered)
        with self.assertRaises(ValueError):
            evidence.validate_evidence(dict(old, schema_version=2))
        legacy = evidence.compare_evidence(old, old)
        mixed = evidence.compare_evidence(old, new)
        self.assertEqual(legacy['schema_version'], 1)
        self.assertEqual(mixed['schema_version'], 2)
        self.assertEqual(mixed['measurements'], legacy['measurements'])
        for phase in evidence.PHASE_LABELS:
            self.assertNotIn('telemetry', legacy[phase])
            self.assertEqual(mixed[phase]['inventory'], legacy[phase]['inventory'])
            self.assertEqual(mixed[phase]['nvidia'], legacy[phase]['nvidia'])
        self.assertEqual(mixed['previous_session']['telemetry']['presence'], 'absent_both')
        pair = mixed['current_session']['telemetry']
        self.assertEqual(pair['presence'], 'present_both')
        self.assertEqual(pair['previous']['metrics']['power_milliwatts']['minimum'], 37125)
        self.assertIsNone(pair['current']['metrics']['power_milliwatts']['known_records'])
        self.assertEqual(mixed['between_before']['telemetry']['presence'], 'added')
        self.assertEqual(evidence.compare_evidence(new, old)['between_before']['telemetry']['presence'],
                         'removed')
        prepared = evidence._prepare_evidence(new, include_vram_distribution=True)
        self.assertNotIn('records', prepared[2][0][2])
        self.assertNotIn('telemetry', evidence.render_session(old).lower())
        self.assertIn('Telemetria NVIDIA', evidence.render_session(new))
        self.assertIn('Potência reportada (mW)', evidence.render_comparison(mixed))

    def test_assemble_cli_auditor_and_precedence(self):
        data = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / name for name in ('benchmark', 'before', 'after', 'tele-before', 'tele-after')]
            docs = [data['benchmark'], data['before']['inventory'], data['after']['inventory'],
                    telemetry.parse_telemetry(ROW), telemetry.result('unsupported')]
            for path, document in zip(paths, docs):
                path.write_bytes(evidence.encode(document))
            args = ['assemble', '--benchmark', str(paths[0]), '--before', str(paths[1]),
                    '--after', str(paths[2]), '--inventory-kind', 'summary']
            def run(*extra):
                return subprocess.run([sys.executable, '-m', 'scripts.benchmark_evidence', *extra],
                                      cwd=ROOT, capture_output=True, timeout=30)
            old = run(*args)
            self.assertEqual(old.returncode, 0, old.stderr)
            self.assertEqual(old.stdout, evidence.encode(data))
            self.assertEqual(run(*args, '--telemetry-before', str(paths[3])).returncode, 2)
            result = run(*args, '--telemetry-before', str(paths[3]), '--telemetry-after', str(paths[4]))
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = attach(data, docs[3], docs[4])
            self.assertEqual(result.stdout, evidence.encode(expected))
            # Conferir cada relatório integralmente, sem leitura antecipada
            # do segundo nem segunda validação dos mesmos relatórios.
            events = []
            original_read = evidence.read_document
            original_validate = telemetry.validate_report

            def read(path, limit):
                if path in paths[3:]:
                    events.append(('read', path))
                return original_read(path, limit)

            def validate(document):
                events.append(('validate', document['status']))
                return original_validate(document)

            with (patch.object(evidence, 'read_document', side_effect=read),
                  patch.object(telemetry, 'validate_report', side_effect=validate)):
                actual = evidence.assemble(*paths[:3], inventory_kind='summary',
                                           telemetry_before=paths[3], telemetry_after=paths[4])
            self.assertEqual(actual, expected)
            self.assertEqual(events, [('read', paths[3]), ('validate', 'observed'),
                                      ('read', paths[4]), ('validate', 'unsupported')])
            paths[4].unlink()
            # O primeiro documento tem JSON válido, mas contrato inválido.
            # O erro de conteúdo (2) precede a ausência do segundo (1).
            for invalid in ({}, dict(docs[3], received_records=True),
                            dict(docs[3], energy_consumption_verified=True)):
                paths[3].write_bytes(evidence.encode(invalid))
                result_invalid = run(*args, '--telemetry-before', str(paths[3]),
                                     '--telemetry-after', str(paths[4]))
                self.assertEqual(result_invalid.returncode, 2, result_invalid.stderr)
                self.assertEqual(result_invalid.stdout, b'')
            paths[3].write_bytes(evidence.encode(docs[3]))
            missing = run(*args, '--telemetry-before', str(paths[3]),
                          '--telemetry-after', str(paths[4]))
            self.assertEqual(missing.returncode, 1, missing.stderr)
            self.assertEqual(missing.stdout, b'')
            paths[4].write_bytes(b'{}')
            invalid_after = run(*args, '--telemetry-before', str(paths[3]),
                                '--telemetry-after', str(paths[4]))
            self.assertEqual(invalid_after.returncode, 2, invalid_after.stderr)
            self.assertEqual(invalid_after.stdout, b'')
            saved = root / 'session.json'
            saved.write_bytes(result.stdout)
            self.assertEqual(evidence.read_evidence(saved), expected)
            self.assertEqual(report_audit.audit([('benchmark-evidence', saved)])['counts']['coherent'], 1)
            self.assertEqual(run('verify', str(saved)).returncode, 0)
            self.assertIn(b'Telemetria NVIDIA', run('describe', str(saved)).stdout)
            compared = run('compare', str(saved), str(saved), '--include-vram-distribution')
            self.assertEqual(compared.returncode, 0, compared.stderr)
            self.assertEqual(json.loads(compared.stdout),
                             evidence.compare_evidence(expected, expected, include_vram_distribution=True))

    def test_maximum_reports_remain_bounded(self):
        observations = [inventory([MAX_UINT64 - 256 * phase - i for i in range(256)])
                        for phase in range(4)]
        left, right = max_session(*observations[:2]), max_session(*observations[2:], offset=2)

        def maximum(offset):
            top = MAX_UINT64 // telemetry.MIB
            rows = [{'vram_total_bytes': (top - i) * telemetry.MIB,
                     'vram_used_bytes': (top - i - 1) * telemetry.MIB,
                     'vram_free_bytes': (top - i - 2) * telemetry.MIB,
                     'temperature_celsius': i - 273,
                     'power_milliwatts': MAX_UINT64 - i}
                    for i in range(offset, offset + 256)]
            return telemetry.validate_report(telemetry.result('observed', rows))

        left = attach(left, maximum(0), maximum(256))
        # Para as duas últimas observações reutilizar fronteiras válidas.
        right = attach(right, maximum(256), maximum(0))
        for value in (left, right):
            self.assertLessEqual(len(evidence.encode(value)), evidence.MAX_EVIDENCE)
        result = evidence.compare_evidence(left, right, include_vram_distribution=True)
        self.assertLessEqual(len(evidence.encode(result, evidence.MAX_COMPARISON)), evidence.MAX_COMPARISON)
        self.assertLessEqual(len(evidence.render_comparison(result).encode()), evidence.MAX_COMPARISON)
        for phase in evidence.PHASE_LABELS:
            self.assertEqual(len(result[phase]['inventory']['vram_distribution']), 512)
            self.assertEqual(result[phase]['telemetry']['previous']['received_records'], 256)
            self.assertEqual(result[phase]['telemetry']['current']['received_records'], 256)
