import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import nvidia_inventory as nv, probe_capture


class NvidiaInventoryTests(unittest.TestCase):
    def test_eight_gib_and_normalised_address(self):
        result = nv.parse_inventory(b'00000000:01:00.0, 8192, 620.70.06\r\n')
        self.assertEqual(result['devices'], [{'pci_address': '00000000:01:00.0',
                         'vram_total_bytes': 8589934592, 'driver_version': '620.70.06'}])
        self.assertFalse(result['compute_capabilities_verified'])

    def test_multiple_devices(self):
        result = nv.parse_inventory(b'0000:01:00.0, 8192, 620.70\n0001:01:00.0, 4096, 620.70\n')
        self.assertEqual(len(result['devices']), 2)
        self.assertEqual(result['status'], 'observed')

    def test_unavailable_fields(self):
        result = nv.parse_inventory(b'0000:01:00.0, [N/A], N/A\n')
        self.assertEqual(result['status'], 'partial')
        self.assertIsNone(result['devices'][0]['vram_total_bytes'])
        self.assertIsNone(result['devices'][0]['driver_version'])
        # Os drivers mais antigos escrevem outro marcador para o mesmo caso.
        older = nv.parse_inventory(b'0000:01:00.0, [Not Supported], [Not Supported]\n')
        self.assertEqual(older, result)

    def test_invalid_records(self):
        for row in (b'bad', b'0000:01:20.0, 1, 620.70', b'0000:01:00.8, 1, 620.70',
                    b'0000:01:00.0, -1, 620.70', b'0000:01:00.0, 0, 620.70',
                    b'0000:01:00.0, 1 MiB, 620.70', b'0000:01:00.0, 1, bad',
                    f'0000:01:00.0, {nv.MAX_MIB + 1}, 620.70'.encode(), b'\xff'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                nv.parse_inventory(row)

    def test_csv_rejects_controls_in_all_fields(self):
        for control in (b'\r', b'\v', b'\f', b'\x1c', b'\x00', b'\x7f'):
            for fields in ((control + b'0000:01:00.0', b'8192', b'620.70'),
                           (b'0000:01:00.0', control + b'8192', b'620.70'),
                           (b'0000:01:00.0', b'8192', b'620.70' + control)):
                with self.subTest(control=control, fields=fields), self.assertRaises(ValueError):
                    nv.parse_inventory(b', '.join(fields))

    def test_csv_rejects_multiline_fields_and_blank_records(self):
        for payload in (b'0000:01:00.0,8192,"620.70\n"',
                        b'0000:01:00.0,8192,"620.70\r\n"',
                        b'0000:01:00.0,8192,620.70\n\n',
                        b'\n', b'\r\n'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                nv.parse_inventory(payload)

    def test_csv_preserves_valid_transport_and_fields(self):
        for ending in (b'', b'\n', b'\r\n'):
            with self.subTest(ending=ending):
                result = nv.parse_inventory(b'0000:01:00.0,\t8192,"620.70"' + ending)
                self.assertEqual(result['status'], 'observed')
                self.assertEqual(result['devices'][0]['vram_total_bytes'], 8589934592)
                self.assertEqual(result['devices'][0]['driver_version'], '620.70')

    def test_invalid_second_record_never_publishes_partial_success(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / 'nvidia-smi'
            executable.touch()
            data = b'0000:01:00.0,8192,620.70\n0000:02:00.0,\v4096,620.70'
            with patch.object(nv, 'system_executable', return_value=executable), \
                 patch.object(nv, 'capture_probe', return_value=data):
                self.assertEqual(nv.inventory(), nv.result('invalid'))

    def test_duplicate_normalised_address(self):
        with self.assertRaises(ValueError):
            nv.parse_inventory(b'0000:01:00.0, 1, 620.70\n00000000:01:00.0, 1, 620.70')

    def test_output_limit(self):
        with self.assertRaises(ValueError):
            nv.parse_inventory(b'x' * (nv.MAX_OUTPUT + 1))

    def test_empty_observation_not_capability(self):
        self.assertEqual(nv.parse_inventory(b''), nv.result('observed'))

    def test_unsupported_system(self):
        with patch.object(nv.platform, 'system', return_value='Unknown'), patch.object(nv, 'capture_probe') as run:
            self.assertEqual(nv.inventory()['status'], 'unsupported')
            run.assert_not_called()

    def test_missing_executable(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(nv, 'system_executable', return_value=Path(folder) / 'missing'), \
             patch.object(nv, 'capture_probe') as run:
            self.assertEqual(nv.inventory()['status'], 'unavailable')
            run.assert_not_called()

    def test_reader_preparation_failure_is_unavailable(self):
        # O executável descartável só satisfaz a verificação de existência.
        # A falha de preparação deve impedir a criação de qualquer processo.
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / 'nvidia-smi'
            executable.touch()
            with patch.object(nv, 'system_executable', return_value=executable), \
                 patch.object(probe_capture.threading, 'Thread', side_effect=RuntimeError), \
                 patch.object(probe_capture.subprocess, 'Popen') as start:
                self.assertEqual(nv.inventory(), nv.result('unavailable'))
                start.assert_not_called()

    def test_fixed_command_and_timeout(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / 'nvidia-smi'
            executable.touch()
            with patch.object(nv, 'system_executable', return_value=executable), \
                 patch.object(nv, 'capture_probe', return_value=b'') as run:
                self.assertEqual(nv.inventory()['status'], 'observed')
                run.assert_called_once_with([str(executable), *nv.QUERY], cwd=executable.parent,
                                            timeout=10, max_bytes=nv.MAX_OUTPUT)
                run.side_effect = subprocess.TimeoutExpired('fixed', 10)
                self.assertEqual(nv.inventory()['status'], 'unavailable')
                run.side_effect = ValueError('excesso')
                self.assertEqual(nv.inventory()['status'], 'invalid')

    def test_cli_contract(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/nvidia_inventory.py'
        # Não depende de uma GPU ou de um driver instalado no ambiente de CI.
        output = subprocess.run([sys.executable, str(script), '--help'], capture_output=True,
                                text=True, timeout=10, check=True)
        self.assertIn('usage:', output.stdout.lower())
