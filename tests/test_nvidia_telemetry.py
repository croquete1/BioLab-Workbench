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
