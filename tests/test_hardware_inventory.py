import json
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
            self.assertEqual(linux_display_devices(root), {'status': 'observed', 'devices': [
                {'vendor_id': '0x10de', 'device_id': '0x1234'}]})
            (display / 'vendor').write_text('invalid', encoding='ascii')
            self.assertEqual(linux_display_devices(root), {'status': 'partial', 'devices': []})

    def test_missing_display_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(linux_display_devices(Path(directory) / 'missing'),
                             {'status': 'unavailable', 'devices': []})

    def test_unknown_platform(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Unknown'):
            result = inventory()
        self.assertEqual(result['memory']['status'], 'unavailable')
        self.assertEqual(result['pci_display']['status'], 'unsupported')
        self.assertFalse(result['compute_capabilities_verified'])

    def test_windows_probe_failure(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Windows'), \
             patch('scripts.hardware_inventory.windows_memory', side_effect=OSError):
            result = inventory()
        self.assertEqual(result['memory']['status'], 'unavailable')
        self.assertIsNone(result['memory']['total_bytes'])

    def test_real_inventory_serializable(self):
        result = json.loads(json.dumps(inventory()))
        self.assertEqual(result['schema_version'], 1)
        self.assertFalse(result['compute_capabilities_verified'])
        total = result['memory']['total_bytes']
        available = result['memory']['available_bytes']
        if total is not None and available is not None:
            self.assertLessEqual(available, total)


if __name__ == '__main__':
    unittest.main()
