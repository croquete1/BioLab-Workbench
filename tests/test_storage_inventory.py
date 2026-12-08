import json
from types import SimpleNamespace
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import hardware_inventory as hw


class StorageInventoryTests(unittest.TestCase):
    def test_reserved_space_is_not_assumed_available(self):
        with patch.object(hw, 'shutil', create=True) as mock:
            mock.disk_usage.return_value = SimpleNamespace(total=100, used=50, free=40)
            result = hw.storage_inventory()
        self.assertEqual(result, {'scope': 'working_directory', 'status': 'observed',
                                  'total_bytes': 100, 'used_bytes': 50, 'available_bytes': 40})

    def test_zero_available_is_valid(self):
        with patch.object(hw, 'shutil', create=True) as mock:
            mock.disk_usage.return_value = SimpleNamespace(total=100, used=90, free=0)
            self.assertEqual(hw.storage_inventory()['available_bytes'], 0)

    def test_invalid_storage_values(self):
        for values in ((0, 0, 0), (100, 110, 0), (100, 50, 60),
                       (100, -1, 0), (True, 0, 0), (1 << 64, 0, 0)):
            with self.subTest(values=values), patch.object(hw, 'shutil', create=True) as mock:
                mock.disk_usage.return_value = SimpleNamespace(**dict(zip(("total", "used", "free"), values)))
                result = hw.storage_inventory()
                self.assertEqual(result['status'], 'invalid')
                self.assertIsNone(result['total_bytes'])

    def test_storage_error(self):
        with patch.object(hw, 'shutil', create=True) as mock:
            mock.disk_usage.side_effect = PermissionError
            self.assertEqual(hw.storage_inventory()['status'], 'unavailable')

    def test_cwd_error(self):
        with patch.object(hw.Path, 'cwd', side_effect=OSError):
            self.assertEqual(hw.storage_inventory()['status'], 'unavailable')

    def test_real_storage(self):
        storage = hw.inventory()['storage']
        self.assertEqual(storage['status'], 'observed')
        self.assertGreater(storage['total_bytes'], 0)
        self.assertLessEqual(storage['used_bytes'] + storage['available_bytes'], storage['total_bytes'])
        self.assertNotIn('path', storage)

    def test_memory_invalid_distinct_from_unavailable(self):
        with patch.object(hw.platform, 'system', return_value='Linux'), \
             patch.object(hw, 'read_bounded_ascii', return_value='MemTotal: 0 kB'):
            self.assertEqual(hw.inventory()['memory']['status'], 'invalid')
        with patch.object(hw.platform, 'system', return_value='Linux'), \
             patch.object(hw, 'read_bounded_ascii', side_effect=OSError):
            self.assertEqual(hw.inventory()['memory']['status'], 'unavailable')

    def test_excess_memory_read_never_reports_capacity(self):
        with patch.object(hw.platform, 'system', return_value='Linux'), \
             patch.object(hw, 'read_bounded_ascii', side_effect=ValueError):
            memory = hw.inventory()['memory']
        self.assertEqual(memory, {'status': 'invalid', 'total_bytes': None,
                                  'available_bytes': None})

    def test_unsupported_memory(self):
        with patch.object(hw.platform, 'system', return_value='Unknown'):
            self.assertEqual(hw.inventory()['memory']['status'], 'unsupported')

    def test_cli_storage_contract(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/hardware_inventory.py'
        result = subprocess.run([sys.executable, str(script)], capture_output=True,
                                text=True, timeout=30, check=True)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['schema_version'], 6)
        self.assertEqual(payload['storage']['scope'], 'working_directory')
        self.assertFalse(payload['compute_capabilities_verified'])
