"""Provas da projeção opcional do inventário e comparação de exportações A2."""
import copy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import a2_compare, a2_verify, demo_panel, hardware_summary, metadata_package
from scripts import metadata_report, package_verify

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def envelope():
    data = demo_panel.fixture_inventory()
    data['host'] = 'private-host'
    data['graphics']['devices'][0]['name'] = 'private-device'
    return {'schema_version': 1, 'inventory': data,
            'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8'))}


def report(data, structured=True, **kwargs):
    return metadata_report.parse_report(encode(data), structured_inventory=structured, **kwargs)


class StructuredInventoryTests(unittest.TestCase):
    def test_raw_and_saved_summary_equivalence_in_all_formats(self):
        data = envelope()
        summary = hardware_summary.validate_inventory(data['inventory'])
        saved = dict(data, inventory=summary)
        for fmt in ('json', 'html', 'zip'):
            before = report(data, False, output_format=fmt)
            actual = report(data, output_format=fmt)
            self.assertEqual(actual, report(saved, inventory_kind='summary', output_format=fmt))
            self.assertEqual(before, metadata_report.parse_report(encode(data), output_format=fmt))
            for private in (b'private-host', b'private-device'):
                self.assertNotIn(private, actual)
            if fmt == 'html':
                self.assertEqual(before, actual)
            elif fmt == 'json':
                model = a2_verify.verify_json(actual)
                self.assertEqual(model.pop('inventory_details'), summary)
                self.assertEqual(model, json.loads(before))
            else:
                a2_verify.verify_zip(actual)
                with ZipFile(BytesIO(actual)) as package:
                    self.assertEqual(json.loads(package.read('relatorio.json'))['inventory_details'], summary)
                    self.assertEqual(package.read('relatorio.html'), report(data, False, output_format='html'))

    def test_structured_text_consistency_and_mutations(self):
        model = a2_verify.verify_json(report(envelope()))
        for change in (
                lambda x: x['inventory_details'].update(schema_version=True),
                lambda x: x['inventory_details'].update(device_identity_verified=True),
                lambda x: x['inventory_details'].update(host='private'),
                lambda x: x['inventory_details']['memory'].update(available_bytes=True),
                lambda x: x['inventory_details']['memory'].update(available_bytes=1),
                lambda x: x.update(inventory_summary='inventado'),
                lambda x: x.update(inventory_details=None)):
            altered = copy.deepcopy(model)
            change(altered)
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(altered))
        altered = copy.deepcopy(model)
        altered['inventory_details']['memory']['available_bytes'] = 1
        package = metadata_package.build_package(encode(altered),
                                                 report(envelope(), output_format='html'))
        package_verify.verify_package(package, 'metadata')
        with self.assertRaises(ValueError):
            a2_verify.verify_zip(package)

    def test_comparison_fields_and_missing_projection(self):
        data = envelope()
        old = a2_verify.verify_json(report(data))
        legacy = a2_verify.verify_json(report(data, False))
        self.assertNotIn('inventory_details_comparison', a2_compare.compare_verified(legacy, legacy))
        for previous, current, expected in ((legacy, old, 'added'), (old, legacy, 'removed')):
            details = a2_compare.compare_verified(previous, current)['inventory_details_comparison']
            self.assertEqual(details, {'state': expected, 'fields': None})
        data['inventory']['memory']['available_bytes'] = 1024
        data['inventory']['cpu']['process_logical_count'] = 2
        data['inventory']['storage'].update(status='unavailable', total_bytes=None,
                                             used_bytes=None, available_bytes=None)
        new = a2_verify.verify_json(report(data))
        compared = a2_compare.compare_verified(old, new)
        details = compared['inventory_details_comparison']
        self.assertEqual(details['state'], 'changed')
        fields = details['fields']['sections']
        self.assertEqual(fields['memory']['available_bytes'],
                         {'previous': 0, 'current': 1024, 'state': 'changed'})
        self.assertEqual(fields['cpu']['process_logical_count']['current'], 2)
        self.assertEqual(fields['storage']['available_bytes']['state'], 'unknown')
        self.assertFalse(details['fields']['same_host_verified'])
        self.assertFalse(details['fields']['device_identity_verified'])
        text = a2_compare.render_text(compared)
        self.assertIn('Inventário estruturado: alterado', text)
        self.assertIn('1024 bytes', text)
        self.assertNotIn('private-', text)

    def test_maximum_graphics_and_cli(self):
        data = envelope()
        data['inventory']['graphics'] = {'status': 'observed', 'devices': [
            {'vram_status': 'observed', 'vram_total_bytes': (i + 1) * 1024**2}
            for i in range(256)]}
        raw = report(data)
        self.assertEqual(a2_verify.verify_json(raw)['inventory_details']['graphics']['received_records'], 256)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'envelope.json'
            path.write_bytes(encode(data))
            command = [sys.executable, '-m', 'scripts.metadata_report', '--input', str(path),
                       '--structured-inventory']
            actual = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(actual.returncode, 0, actual.stderr)
            self.assertEqual(actual.stdout, raw)
            data['inventory']['graphics']['devices'].append(
                {'vram_status': 'observed', 'vram_total_bytes': 1})
            path.write_bytes(encode(data))
            rejected = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b'')
