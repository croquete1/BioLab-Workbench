"""Provas da comparação de inventários v6 com fixtures próprias."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import demo_panel, hardware_compare

ROOT = Path(__file__).resolve().parents[1]


def envelope():
    previous = demo_panel.fixture_inventory()
    return {'schema_version': 1, 'previous': previous, 'current': copy.deepcopy(previous)}


def encode(data):
    return json.dumps(data).encode('utf-8')


class HardwareCompareTests(unittest.TestCase):
    def compare(self, data):
        payload = encode(data)
        first = hardware_compare.parse_comparison(payload)
        self.assertEqual(first, hardware_compare.parse_comparison(payload))
        return json.loads(first)

    def test_equal_known_values_and_unknown_values_are_distinct(self):
        data = envelope()
        result = self.compare(data)
        sections = result['sections']
        self.assertEqual(sections['cpu']['logical_count'],
                         {'previous': 8, 'current': 8, 'state': 'unchanged'})
        self.assertEqual(sections['memory']['available_bytes'],
                         {'previous': 0, 'current': 0, 'state': 'unchanged'})
        self.assertEqual(sections['graphics']['received_records']['previous'], 2)
        for key in ('same_host_verified', 'same_storage_verified',
                    'device_identity_verified', 'compute_capabilities_verified'):
            self.assertIs(result[key], False)

    def test_changes_and_loss_of_observation(self):
        data = envelope()
        current = data['current']
        current['cpu'].update(process_logical_count=None, process_count_source=None)
        current['memory'].update(status='partial', available_bytes=None)
        current['storage'].update(used_bytes=90, available_bytes=0)
        sections = self.compare(data)['sections']
        self.assertEqual(sections['cpu']['process_logical_count']['state'], 'unknown')
        self.assertEqual(sections['cpu']['process_count_source']['state'], 'unknown')
        self.assertEqual(sections['memory']['status']['state'], 'changed')
        self.assertEqual(sections['memory']['available_bytes'],
                         {'previous': 0, 'current': None, 'state': 'unknown'})
        self.assertEqual(sections['storage']['available_bytes'],
                         {'previous': 15, 'current': 0, 'state': 'changed'})
        data['previous']['memory'].update(status='partial', available_bytes=None)
        self.assertEqual(self.compare(data)['sections']['memory']['available_bytes']['state'],
                         'unknown')

    def test_graphics_aggregates_do_not_match_devices_or_sum_vram(self):
        data = envelope()
        for index, inventory in enumerate((data['previous'], data['current'])):
            inventory['host'] = 'private-host'
            for device in inventory['graphics']['devices']:
                device['name'] = 'private-device'
            inventory['graphics']['devices'][0].update(
                vram_status='observed', vram_total_bytes=1024 * (index + 1))
        data['current']['graphics']['devices'].reverse()
        result = self.compare(data)
        graphics = result['sections']['graphics']
        self.assertTrue(all(entry['state'] == 'unchanged' for entry in graphics.values()))
        self.assertEqual(graphics['vram_observed_records']['current'], 1)
        self.assertEqual(graphics['vram_unavailable_records']['current'], 1)
        output = hardware_compare.parse_comparison(encode(data))
        self.assertNotIn(b'private-', output)
        self.assertNotIn(b'vram_total_bytes', output)

    def test_graphics_empty_observation_and_unavailable_are_distinct(self):
        data = envelope()
        data['previous']['graphics'] = {'status': 'observed', 'devices': []}
        data['current']['graphics'] = {'status': 'unavailable', 'devices': []}
        graphics = self.compare(data)['sections']['graphics']
        self.assertEqual(graphics['received_records'],
                         {'previous': 0, 'current': None, 'state': 'unknown'})
        self.assertEqual(graphics['status']['state'], 'changed')

    def test_invalid_inputs_rejected_on_either_side(self):
        for side in ('previous', 'current'):
            for section, key, value in (
                    ('cpu', 'logical_count', True),
                    ('memory', 'available_bytes', 2**64),
                    ('graphics', 'status', 'invented')):
                data = envelope()
                data[side][section][key] = value
                with self.subTest(side=side, key=key), self.assertRaises(ValueError):
                    self.compare(data)
        for payload in (b'{}', b'\xff', b'{"a":1,"a":2}', b'{"a":NaN}',
                        b'[' * 2000 + b']' * 2000,
                        b' ' * (hardware_compare.MAX_ENVELOPE + 1)):
            with self.assertRaises(ValueError):
                hardware_compare.parse_comparison(payload)

    def test_process_direct_module_and_failure(self):
        data = envelope()
        payload = encode(data)
        for args in ([str(ROOT / 'scripts/hardware_compare.py')],
                     ['-m', 'scripts.hardware_compare']):
            def run(source):
                return subprocess.run([sys.executable, *args], input=source, cwd=ROOT,
                                      capture_output=True, timeout=15)
            result = run(payload)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b'')
            self.assertEqual(result.stdout, hardware_compare.parse_comparison(payload))
            failed = run(b'{}')
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(failed.stdout, b'')


if __name__ == '__main__':
    unittest.main()
