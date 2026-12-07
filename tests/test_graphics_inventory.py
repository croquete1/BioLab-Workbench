import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import graphics_inventory as graphics


def payload(rows):
    return json.dumps(rows, ensure_ascii=False).encode('utf-8')


class GraphicsTests(unittest.TestCase):
    def test_windows_pci_ids_without_instance_identifier(self):
        result = graphics.parse_windows_displays(payload([
            {'Name': 'Adaptador', 'DriverVersion': '1.2.3',
             'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234&SUBSYS_0000\PRIVATE',
             'AdapterRAM': 4294967295}]))
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(result['devices'][0]['vendor_id'], '0x10de')
        self.assertEqual(result['devices'][0]['device_id'], '0x1234')
        self.assertIsNone(result['devices'][0]['vram_total_bytes'])
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_windows_non_pci_and_duplicate_names(self):
        result = graphics.parse_windows_displays(payload([
            {'Name': 'Virtual', 'PNPDeviceID': 'ROOT\\ABC'}, {'Name': 'Virtual'}]))
        self.assertEqual([x['ordinal'] for x in result['devices']], [0, 1])
        self.assertTrue(all(x['vendor_id'] is None for x in result['devices']))

    def test_windows_invalid_records(self):
        result = graphics.parse_windows_displays(payload([None, {'Name': '\n'}]))
        self.assertEqual(result['status'], 'partial')
        self.assertIsNone(result['devices'][0]['name'])

    def test_windows_invalid_payload(self):
        for data in (b'{}', b'null', b'bad', b'\xff', b'[' + b'0,' * 600000 + b'0]'):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                graphics.parse_windows_displays(data)

    def test_windows_empty_inventory(self):
        self.assertEqual(graphics.parse_windows_displays(b'[]'), {'status': 'observed', 'devices': []})

    def test_windows_command_failure(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics.subprocess, 'run', side_effect=subprocess.TimeoutExpired('fixed', 15)):
            self.assertEqual(graphics.windows_displays()['status'], 'unavailable')

    def test_windows_command_is_fixed_and_no_shell(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'[]', b'')) as run:
            self.assertEqual(graphics.windows_displays()['status'], 'observed')
            args, kwargs = run.call_args
            self.assertEqual(args[0][-1], graphics.WINDOWS_QUERY)
            self.assertFalse(kwargs['shell'])
            self.assertEqual(kwargs['timeout'], 15)

    def test_windows_invalid_response(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'bad', b'')):
            self.assertEqual(graphics.windows_displays()['status'], 'invalid')

    def test_amd_vram_64_bit_and_invalid(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
            directory = root / device['pci_address']
            directory.mkdir()
            self.assertEqual(graphics.linux_vram(device, root)['vram_status'], 'unavailable')
            path = directory / 'mem_info_vram_total'
            path.write_text(str(8 * 1024 ** 3), encoding='ascii')
            self.assertEqual(graphics.linux_vram(device, root), {'vram_status': 'observed', 'vram_total_bytes': 8589934592})
            for value in ('0', '-1', '8 GB', str(1 << 64)):
                path.write_text(value, encoding='ascii')
                self.assertEqual(graphics.linux_vram(device, root)['vram_status'], 'invalid')

    def test_non_amd_no_vram_inference(self):
        result = graphics.linux_vram({'vendor_id': '0x10de', 'driver': 'nvidia'}, Path('.'))
        self.assertEqual(result, {'vram_status': 'unsupported', 'vram_total_bytes': None})

    def test_invalid_address_no_read(self):
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '../escape'}
        with patch.object(graphics.Path, 'read_text') as read:
            self.assertEqual(graphics.linux_vram(device, Path('.'))['vram_status'], 'invalid')
            read.assert_not_called()

    def test_linux_aggregation_preserves_status(self):
        pci = {'status': 'partial', 'devices': [{'vendor_id': '0x8086', 'driver': 'i915'}]}
        self.assertEqual(graphics.linux_graphics(pci, Path('.')), {'status': 'partial', 'devices': [
            {'vendor_id': '0x8086', 'driver': 'i915', 'vram_status': 'unsupported', 'vram_total_bytes': None}]})
