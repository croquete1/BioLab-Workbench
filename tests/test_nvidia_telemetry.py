"""Provas sintéticas da observação de leitura; não consultar GPUs reais."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import nvidia_telemetry as telemetry

ROOT = Path(__file__).resolve().parents[1]
MIB = telemetry.MIB
ROW = b'0000:01:00.0, 8192, 1024, 7000, 45, 37.125'


class TelemetryTests(unittest.TestCase):
    def test_exact_units_and_no_identity(self):
        data = telemetry.parse_telemetry(ROW + b'\r\n')
        self.assertEqual(data['status'], 'observed')
        self.assertEqual(data['received_records'], 1)
        self.assertEqual(data['records'], [{
            'vram_total_bytes': 8192 * MIB, 'vram_used_bytes': 1024 * MIB,
            'vram_free_bytes': 7000 * MIB, 'temperature_celsius': 45,
            'power_milliwatts': 37125}])
        for flag in telemetry.FLAGS:
            self.assertIs(data[flag], False)
        encoded = telemetry.encode_report(data)
        self.assertNotIn(b'0000:01:00.0', encoded)
        self.assertEqual(telemetry.decode_report(encoded), data)

    def test_unknown_zero_and_empty_are_distinct(self):
        data = telemetry.parse_telemetry(b'0000:01:00.0,8192,0,[N/A],N/A,0.00\n')
        self.assertEqual(data['status'], 'partial')
        self.assertEqual(data, telemetry.parse_telemetry(
            b'0000:01:00.0,8192,0,[Not Supported],[Not Supported],0.00\n'))
        self.assertIsNone(data['records'][0]['vram_free_bytes'])
        self.assertIsNone(data['records'][0]['temperature_celsius'])
        self.assertEqual(data['records'][0]['vram_used_bytes'], 0)
        self.assertEqual(data['records'][0]['power_milliwatts'], 0)
        self.assertEqual(telemetry.parse_telemetry(b'')['received_records'], 0)
        for status in ('unavailable', 'unsupported', 'invalid'):
            data = telemetry.result(status)
            self.assertIsNone(data['received_records'])
            self.assertEqual(telemetry.decode_report(telemetry.encode_report(data)), data)

    def test_order_and_multiplicity(self):
        other = b'00000000:02:00.0,8192,1024,7000,45,37.125'
        third = b'0000:03:00.0,4096,0,4096,0,1.2'
        data = telemetry.parse_telemetry(b'\n'.join((ROW, other, third)))
        self.assertEqual(data, telemetry.parse_telemetry(b'\n'.join((third, other, ROW))))
        self.assertEqual(data['records'][1], data['records'][2])
        self.assertEqual(data['records'][0]['power_milliwatts'], 1200)
        self.assertEqual(data['received_records'], 3)

    def test_transport_limits_and_duplicate_rejection(self):
        rows = [f'00000000:{i:02x}:00.0,8192,0,8192,45,0'.encode()
                for i in range(256)]
        data = telemetry.parse_telemetry(b'\n'.join(rows))
        self.assertEqual(data['received_records'], 256)
        self.assertEqual(telemetry.decode_report(telemetry.encode_report(data)), data)
        for bad in (b'\n'.join(rows + [b'00000001:00:00.0,8192,0,8192,45,0']),
                    ROW + b'\n00000000:01:00.0,8192,0,8192,45,1',
                    ROW.replace(b'01:00.0', b'01:20.0'), ROW + b'\n\n',
                    ROW + b'\r', ROW + b'\x00', b'\xff',
                    ROW.replace(b'8192', b'0'), ROW.replace(b'37.125', b'37.1234'),
                    ROW.replace(b'37.125', b'1e3'), ROW.replace(b'37.125', b'-1'),
                    ROW.replace(b'45', b'-274'), ROW.replace(b'45', b'1001'),
                    ROW.replace(b'8192', b'18446744073709551615'),
                    ROW.replace(b'37.125', b'18446744073709551615'),
                    b' ' * (telemetry.MAX_OUTPUT + 1)):
            with self.subTest(bad=bad[:100]), self.assertRaises(ValueError):
                telemetry.parse_telemetry(bad)

    def test_closed_report_mutations(self):
        data = telemetry.parse_telemetry(ROW)
        for mutate in (
                lambda x: x.update(schema_version=True),
                lambda x: x.update(received_records=True),
                lambda x: x.update(energy_consumption_verified=True),
                lambda x: x.update(status='partial'),
                lambda x: x.update(status='unavailable'),
                lambda x: x.update(extra='private'),
                lambda x: x['records'][0].update(vram_total_bytes=1),
                lambda x: x['records'][0].update(vram_used_bytes=True),
                lambda x: x['records'][0].update(power_milliwatts=-1),
                lambda x: x['records'][0].update(temperature_celsius=None),
                lambda x: x['records'][0].update(pci_address='private')):
            altered = copy.deepcopy(data)
            mutate(altered)
            with self.assertRaises(ValueError):
                telemetry.decode_report(json.dumps(altered).encode())
        for bad in (b'null', b'{"a":1,"a":2}', b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                telemetry.decode_report(bad)

    def test_fixed_capture_and_failure_states(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'nvidia-smi'
            executable.touch()
            with (patch.object(telemetry.nvidia_inventory, 'system_executable',
                               return_value=executable),
                  patch.object(telemetry, 'capture_probe', return_value=ROW) as reader):
                self.assertEqual(telemetry.capture(), telemetry.parse_telemetry(ROW))
                reader.assert_called_once_with([str(executable), *telemetry.QUERY],
                    cwd=executable.parent, timeout=10, max_bytes=telemetry.MAX_OUTPUT)
            for effect, state in ((OSError(), 'unavailable'),
                                  (subprocess.TimeoutExpired('fixture', 10), 'unavailable'),
                                  (ValueError(), 'invalid')):
                with (patch.object(telemetry.nvidia_inventory, 'system_executable',
                                   return_value=executable),
                      patch.object(telemetry, 'capture_probe', side_effect=effect)):
                    self.assertEqual(telemetry.capture(), telemetry.result(state))
        for path, state in ((None, 'unsupported'), (Path('relative'), 'unavailable')):
            with (patch.object(telemetry.nvidia_inventory, 'system_executable', return_value=path),
                  patch.object(telemetry, 'capture_probe') as reader):
                self.assertEqual(telemetry.capture(), telemetry.result(state))
                reader.assert_not_called()

    def test_offline_cli_and_capture_output_without_probe(self):
        data = telemetry.parse_telemetry(ROW)
        with (patch.object(sys, 'argv', ['nvidia_telemetry', 'capture']),
              patch.object(telemetry, 'capture', return_value=data),
              patch.object(telemetry, 'write_output', return_value=0) as writer):
            self.assertEqual(telemetry.main(), 0)
            writer.assert_called_once_with(telemetry.encode_report(data))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-input'
            command = [sys.executable, '-m', 'scripts.nvidia_telemetry', 'verify', str(path)]
            for payload, code in ((None, 1), (b'null', 2), (telemetry.encode_report(data), 0)):
                if payload is not None:
                    path.write_bytes(payload)
                checked = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(checked.returncode, code, checked.stderr)
                self.assertNotIn(b'private-', checked.stdout + checked.stderr)
                self.assertNotIn(b'0000:01:00.0', checked.stdout + checked.stderr)
                if code:
                    self.assertEqual(checked.stdout, b'')

    def test_comparison_preserves_multiplicity_and_unknowns(self):
        old = telemetry.parse_telemetry(b'\n'.join((
            b'0000:01:00.0,8192,0,8192,40,0',
            b'0000:02:00.0,8192,1024,7168,45,N/A')))
        new = telemetry.parse_telemetry(b'\n'.join((
            b'0000:03:00.0,8192,1024,7168,50,5.25',
            b'0000:04:00.0,16384,1024,15360,N/A,5.25')))
        original = copy.deepcopy((old, new))
        result = telemetry.compare_reports(old, new)
        self.assertEqual((old, new), original)
        self.assertEqual(result['scope'], 'declared_metric_distributions')
        for flag in (*telemetry.FLAGS, 'same_host_verified', 'chronology_verified'):
            self.assertIs(result[flag], False)
        power = result['metrics']['power_milliwatts']
        self.assertEqual(power['previous'], {'known_records': 1, 'unknown_records': 1,
                                             'minimum': 0, 'maximum': 0})
        self.assertEqual(power['current'], {'known_records': 2, 'unknown_records': 0,
                                            'minimum': 5250, 'maximum': 5250})
        self.assertEqual(power['distribution'], [
            {'value': 0, 'previous_records': 1, 'current_records': 0, 'state': 'changed'},
            {'value': 5250, 'previous_records': 0, 'current_records': 2, 'state': 'changed'}])
        total = result['metrics']['vram_total_bytes']
        self.assertEqual(total['distribution'][0]['previous_records'], 2)
        self.assertEqual(total['distribution'][0]['current_records'], 1)
        self.assertEqual(total['distribution'][1]['current_records'], 1)
        reverse = telemetry.compare_reports(new, old)
        for key in telemetry.METRICS:
            metric, swapped = result['metrics'][key], reverse['metrics'][key]
            self.assertEqual(metric['previous'], swapped['current'])
            self.assertEqual(metric['current'], swapped['previous'])
            self.assertEqual(metric['distribution'], [
                dict(row, previous_records=row['current_records'],
                     current_records=row['previous_records']) for row in swapped['distribution']])

    def test_comparison_unknown_observation_versus_zero_known_records(self):
        observed = telemetry.parse_telemetry(ROW)
        empty = telemetry.parse_telemetry(b'')
        partial = telemetry.parse_telemetry(b'0000:01:00.0,N/A,N/A,N/A,N/A,N/A')
        for status in ('unavailable', 'unsupported', 'invalid'):
            absent = telemetry.result(status)
            comparison = telemetry.compare_reports(observed, absent)
            for key, value in comparison['metrics'].items():
                self.assertEqual(value['current'], dict.fromkeys(
                    ('known_records', 'unknown_records', 'minimum', 'maximum')))
                self.assertEqual(value['distribution'][0]['current_records'], None)
                self.assertEqual(value['distribution'][0]['state'], 'unknown')
        for other, unknown in ((empty, 0), (partial, 1)):
            for metric in telemetry.compare_reports(observed, other)['metrics'].values():
                self.assertEqual(metric['current']['known_records'], 0)
                self.assertEqual(metric['current']['unknown_records'], unknown)
                self.assertEqual(metric['distribution'][0]['current_records'], 0)
                self.assertEqual(metric['distribution'][0]['state'], 'changed')
        for metric in telemetry.compare_reports(empty, empty)['metrics'].values():
            self.assertEqual(metric['distribution'], [])
            self.assertEqual(metric['previous']['known_records'], 0)
        altered = copy.deepcopy(observed)
        altered['records'][0]['power_milliwatts'] = True
        with self.assertRaises(ValueError):
            telemetry.compare_reports(empty, altered)
        with self.assertRaises(ValueError):
            telemetry.compare_reports(altered, empty)

    def test_comparison_maximum_disjoint_distributions_and_size(self):
        def fixture(offset):
            top = telemetry.MAX_UINT64
            rows = []
            for index in range(256):
                n = offset + index
                rows.append({'vram_total_bytes': (top // MIB - n) * MIB,
                             'vram_used_bytes': (top // MIB - n - 1) * MIB,
                             'vram_free_bytes': (top // MIB - n - 2) * MIB,
                             'temperature_celsius': n - 273,
                             'power_milliwatts': top - n})
            return telemetry.validate_report(telemetry.result('observed', rows))

        left, right = fixture(0), fixture(256)
        self.assertLessEqual(len(telemetry.encode_report(left)), telemetry.MAX_OUTPUT)
        self.assertLessEqual(len(telemetry.encode_report(right)), telemetry.MAX_OUTPUT)
        result = telemetry.compare_reports(left, right)
        for metric in result['metrics'].values():
            rows = metric['distribution']
            self.assertEqual(len(rows), 512)
            self.assertEqual([row['value'] for row in rows], sorted(row['value'] for row in rows))
            self.assertEqual(sum(row['previous_records'] for row in rows), 256)
            self.assertEqual(sum(row['current_records'] for row in rows), 256)
            self.assertTrue(all(row['state'] == 'changed' for row in rows))
        payload = telemetry.encode_comparison(result)
        self.assertLessEqual(len(payload), telemetry.MAX_COMPARISON)
        self.assertEqual(json.loads(payload), result)

    def test_comparison_cli_validates_each_input_once_and_preserves_output(self):
        rows = [f'0000:{i:02x}:00.0,8192,{i},7000,45,37.125'.encode()
                for i in range(256)]
        observed = telemetry.parse_telemetry(b'\n'.join(rows))
        partial = telemetry.parse_telemetry(b'0000:01:00.0,8192,0,N/A,45,0')
        empty = telemetry.parse_telemetry(b'')
        unavailable = telemetry.result('unavailable')
        with tempfile.TemporaryDirectory() as directory:
            previous, current = (Path(directory) / name for name in ('old', 'new'))
            for old, new in ((observed, partial), (partial, observed),
                             (observed, unavailable), (empty, empty)):
                expected = telemetry.encode_comparison(telemetry.compare_reports(old, new))
                frozen = copy.deepcopy((old, new))
                previous.write_bytes(telemetry.encode_report(old))
                current.write_bytes(telemetry.encode_report(new))
                events = []
                original_read = telemetry.read_regular_file
                original_validate = telemetry.validate_report

                def read(path, limit):
                    events.append(('read', path))
                    return original_read(path, limit)

                def validate(report):
                    events.append(('validate', report))
                    return original_validate(report)

                with (patch.object(sys, 'argv', ['nvidia_telemetry', 'compare',
                                                str(previous), str(current)]),
                      patch.object(telemetry, 'read_regular_file', side_effect=read),
                      patch.object(telemetry, 'validate_report', side_effect=validate),
                      patch.object(telemetry, 'validate_comparison',
                                   wraps=telemetry.validate_comparison) as output_check,
                      patch.object(telemetry, 'write_output', return_value=0) as writer,
                      patch.object(telemetry, 'capture') as probe):
                    self.assertEqual(telemetry.main(), 0)
                    writer.assert_called_once_with(expected)
                    output_check.assert_called_once()
                    probe.assert_not_called()
                self.assertEqual(events, [('read', previous), ('validate', old),
                                          ('read', current), ('validate', new)])
                self.assertEqual((old, new), frozen)

    def test_read_comparison_stops_at_first_invalid_or_missing_input(self):
        with tempfile.TemporaryDirectory() as directory:
            previous, current = (Path(directory) / name for name in ('old', 'missing'))
            with patch.object(telemetry, 'read_regular_file',
                              wraps=telemetry.read_regular_file) as read:
                with self.assertRaises(OSError):
                    telemetry.read_comparison(previous, current)
                read.assert_called_once_with(previous, telemetry.MAX_OUTPUT)
            previous.write_bytes(b'{}')
            with patch.object(telemetry, 'read_regular_file',
                              wraps=telemetry.read_regular_file) as read:
                with self.assertRaises(ValueError):
                    telemetry.read_comparison(previous, current)
                read.assert_called_once_with(previous, telemetry.MAX_OUTPUT)
            previous.write_bytes(telemetry.encode_report(telemetry.parse_telemetry(ROW)))
            with self.assertRaises(OSError):
                telemetry.read_comparison(previous, current)
            current.write_bytes(b'{}')
            with self.assertRaises(ValueError):
                telemetry.read_comparison(previous, current)

    def test_comparison_cli_no_probe_and_error_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous, current = root / 'private-before', root / 'private-after'
            command = [sys.executable, '-m', 'scripts.nvidia_telemetry',
                       'compare', str(previous), str(current)]
            old, new = telemetry.parse_telemetry(ROW), telemetry.result('unsupported')
            for left, right, code in ((b'null', None, 2), (telemetry.encode_report(old), None, 1),
                                     (telemetry.encode_report(old), b'{}', 2),
                                     (telemetry.encode_report(old), telemetry.encode_report(new), 0)):
                previous.write_bytes(left)
                if right is not None:
                    current.write_bytes(right)
                checked = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(checked.returncode, code, checked.stderr)
                self.assertNotIn(b'private-', checked.stdout + checked.stderr)
                if code:
                    self.assertEqual(checked.stdout, b'')
                else:
                    self.assertEqual(checked.stdout, telemetry.encode_comparison(
                        telemetry.compare_reports(old, new)))
            with (patch.object(sys, 'argv', command[2:]),
                  patch.object(telemetry, 'capture') as capture,
                  patch.object(telemetry, 'write_output', return_value=0) as writer):
                self.assertEqual(telemetry.main(), 0)
                capture.assert_not_called()
                writer.assert_called_once()
