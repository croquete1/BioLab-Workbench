"""Provas do fluxo consolidado, com metadados fictícios e sem hardware real."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import demo_panel, hardware_summary, metadata_report

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures'


def fixture():
    return {
        'schema_version': 1,
        'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }


def encode(data):
    return json.dumps(data).encode('utf-8')


class MetadataReportTests(unittest.TestCase):
    def test_combines_existing_contracts_and_preserves_order(self):
        data = fixture()
        result = metadata_report.parse_report(encode(data))
        self.assertEqual(result, metadata_report.parse_report(encode(data)))
        report = json.loads(result)
        self.assertEqual(report['references'], data['references'])
        self.assertEqual(report['comparison'], data['comparison'])
        self.assertEqual(report['inventory_summary'], hardware_summary.summarize(data['inventory']))
        for key in ('content_verified', 'review_verified', 'compute_capabilities_verified'):
            self.assertIs(report[key], False)

    def test_cross_contract_comparison_ignores_order_but_not_digests(self):
        data = fixture()
        data['references']['references'].reverse()
        metadata_report.parse_report(encode(data))
        for mode in ('digest', 'identity', 'missing'):
            with self.subTest(mode=mode):
                modified = copy.deepcopy(data)
                entries = modified['references']['references']
                if mode == 'digest':
                    entries[0]['sha256'] = 'c' * 64
                elif mode == 'identity':
                    entries[0]['identifier'] = 'another'
                else:
                    entries.pop()
                    modified['references']['reference_count'] -= 1
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(encode(modified))

    def test_unconsumed_inventory_fields_not_republished(self):
        data = fixture()
        data['inventory']['host'] = 'private-fixture-host'
        data['inventory']['graphics']['devices'][0]['name'] = 'private-fixture-device'
        output = metadata_report.parse_report(encode(data))
        self.assertNotIn(b'private-fixture', output)
        self.assertNotIn('inventory', json.loads(output))

    def test_rejects_malformed_and_oversized_input(self):
        for payload in (b'', b'[]', b'{}', b'\xff', b'{"a":1,"a":2}',
                        b'{"a":NaN}', b'[' * 2000 + b']' * 2000,
                        b' ' * (metadata_report.MAX_INPUT + 1)):
            with self.subTest(length=len(payload)):
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(payload)

    def test_rejects_nested_contract_errors(self):
        for section, key, value in [
            ('references', 'review_verified', True),
            ('comparison', 'added', 99),
            ('inventory', 'compute_capabilities_verified', True),
            ('inventory', 'cpu', None),
        ]:
            with self.subTest(section=section, key=key):
                data = fixture()
                data[section][key] = value
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(encode(data))
        for version in (True, 2):
            data = fixture()
            data['schema_version'] = version
            with self.assertRaises(ValueError):
                metadata_report.parse_report(encode(data))

    def test_real_process_success_and_no_partial_output(self):
        data = fixture()
        for command in ([str(ROOT / 'scripts/metadata_report.py')],
                        ['-m', 'scripts.metadata_report']):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, *command], cwd=ROOT,
                                        input=encode(data), capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, metadata_report.parse_report(encode(data)))
                self.assertEqual(result.stderr, b'')
                invalid = copy.deepcopy(data)
                invalid['references']['references'][0]['sha256'] = 'c' * 64
                result = subprocess.run([sys.executable, *command], cwd=ROOT,
                                        input=encode(invalid), capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')
                self.assertIn(b'Metadados', result.stderr)

    def test_real_process_rejects_extra_arguments(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / 'scripts/metadata_report.py'), '--run'],
            input=encode(fixture()), capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
