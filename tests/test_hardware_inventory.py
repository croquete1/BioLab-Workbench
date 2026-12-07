import json
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.hardware_inventory import inventory, linux_display_devices, parse_meminfo


class HardwareInventoryTests(unittest.TestCase):
    def test_memory_bytes(self):
        self.assertEqual(parse_meminfo('MemTotal: 1024 kB\nMemAvailable: 512 kB\n'),
                         {'total_bytes': 1048576, 'available_bytes': 524288})

    def test_missing_available_is_unknown(self):
        self.assertIsNone(parse_meminfo('MemTotal: 1024 kB')['available_bytes'])

    def test_invalid_memory(self):
        for text in ('', 'MemTotal: 0 kB', 'MemTotal: 1 kB\nMemAvailable: 2 kB',
                     'MemTotal: 1 kB\nMemTotal: 2 kB'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_meminfo(text)

    def test_display_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            display = root / 'display'
            display.mkdir()
            for name, value in {'class': '0x030000', 'vendor': '0x10de', 'device': '0x1234'}.items():
                (display / name).write_text(value, encoding='ascii')
            other = root / 'other'
            other.mkdir()
            (other / 'class').write_text('0x020000', encoding='ascii')
            self.assertEqual(linux_display_devices(root), {'status': 'partial', 'devices': [
                {'vendor_id': '0x10de', 'device_id': '0x1234',
                 'pci_address': None, 'driver': None}]})
            (display / 'vendor').write_text('invalid', encoding='ascii')
            self.assertEqual(linux_display_devices(root), {'status': 'partial', 'devices': []})

    def test_missing_display_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(linux_display_devices(Path(directory) / 'missing'),
                             {'status': 'unavailable', 'devices': []})

    def test_unknown_platform(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Unknown'):
            result = inventory()
        self.assertEqual(result['memory']['status'], 'unsupported')
        self.assertEqual(result['cpu_topology']['status'], 'unsupported')
        self.assertEqual(result['pci_display']['status'], 'unsupported')
        self.assertFalse(result['compute_capabilities_verified'])

    def test_windows_probe_failure(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Windows'), \
             patch('scripts.hardware_inventory.windows_memory', side_effect=OSError):
            result = inventory()
        self.assertEqual(result['memory']['status'], 'unavailable')
        self.assertIsNone(result['memory']['total_bytes'])

    def test_malformed_memory_fields_are_not_missing(self):
        for invalid in ('MemAvailable: 4 MB', 'MemAvailable: -1 kB',
                        'MemAvailable: invalid kB', 'MemAvailable: １ kB',
                        'MemAvailable: 1 kB\nMemAvailable: invalid kB'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_meminfo('MemTotal: 1024 kB\n' + invalid)

    def test_memory_overflow(self):
        with self.assertRaises(ValueError):
            parse_meminfo('MemTotal: 18446744073709551616 kB')

    def test_cpu_count_probe_failure(self):
        with patch('scripts.hardware_inventory.os.cpu_count', side_effect=OSError), \
             patch('scripts.hardware_inventory.platform.system', return_value='Unknown'), \
             patch('scripts.hardware_inventory.os.process_cpu_count', return_value=None, create=True), \
             patch('scripts.hardware_inventory.os.sched_getaffinity', return_value={0, 1}, create=True):
            result = inventory()
        self.assertIsNone(result['cpu']['logical_count'])
        self.assertEqual(result['cpu']['process_logical_count'], 2)
        self.assertEqual(result['cpu']['process_count_source'], 'os.sched_getaffinity')

    def test_cpu_invalid_counts(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Unknown'), \
             patch('scripts.hardware_inventory.os.cpu_count', return_value=False), \
             patch('scripts.hardware_inventory.os.process_cpu_count', return_value=0, create=True), \
             patch('scripts.hardware_inventory.os.sched_getaffinity', side_effect=OSError, create=True):
            result = inventory()
        self.assertIsNone(result['cpu']['logical_count'])
        self.assertIsNone(result['cpu']['process_logical_count'])

    @unittest.skipUnless(os.name == 'posix', 'PCI address and symlink fixture requires POSIX')
    def test_distinct_pci_addresses_and_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for address in ('0000:01:00.0', '0000:02:00.0'):
                device = root / address
                device.mkdir()
                for name, value in {'class': '0x030000', 'vendor': '0x10de', 'device': '0x1234'}.items():
                    (device / name).write_text(value, encoding='ascii')
            (root / '0000:01:00.0' / 'driver').symlink_to('../../drivers/example_driver')
            result = linux_display_devices(root)
            self.assertEqual(result['status'], 'observed')
            self.assertEqual([d['pci_address'] for d in result['devices']],
                             ['0000:01:00.0', '0000:02:00.0'])
            self.assertEqual([d['driver'] for d in result['devices']], ['example_driver', None])

    def test_real_memory_supported_platform(self):
        if platform.system() not in ('Windows', 'Linux'):
            self.skipTest('memory probe not supported on this OS')
        result = inventory()['memory']
        self.assertEqual(result['status'], 'observed')
        self.assertGreater(result['total_bytes'], 0)
        self.assertIsNotNone(result['available_bytes'])

    @unittest.skipUnless(platform.system() == 'Windows', 'real Windows CIM probe')
    def test_real_windows_graphics_probe(self):
        result = inventory()['graphics']
        self.assertIn(result['status'], ('observed', 'partial'))
        self.assertIsInstance(result['devices'], list)
        for device in result['devices']:
            self.assertIsNone(device['vram_total_bytes'])

    def test_cli_json(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/hardware_inventory.py'
        result = subprocess.run([sys.executable, str(script)], capture_output=True,
                                text=True, timeout=30, check=True)
        self.assertFalse(json.loads(result.stdout)['compute_capabilities_verified'])

    def test_real_inventory_serializable(self):
        result = json.loads(json.dumps(inventory()))
        self.assertEqual(result['schema_version'], 6)
        self.assertFalse(result['compute_capabilities_verified'])
        self.assertIn(result['cpu_topology']['status'], ('observed', 'partial', 'invalid', 'unavailable', 'unstable', 'unsupported'))
        self.assertIn(result['graphics']['status'], ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'))
        total = result['memory']['total_bytes']
        available = result['memory']['available_bytes']
        if total is not None and available is not None:
            self.assertLessEqual(available, total)


if __name__ == '__main__':
    unittest.main()
