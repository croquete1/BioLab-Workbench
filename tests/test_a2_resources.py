"""Percurso A2 de recursos: projeção derivada, formatos e adulteração."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import (a2_compare, a2_verify, adapter_resources, metadata_html,
                     metadata_package, metadata_report, package_verify, workspace_dossier)
from scripts.package_format import build_stored_package
from tests.test_a2_verify import inputs, encode
from tests.test_workspace_dossier import notebook

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / 'tests' / 'fixtures' / 'adapter-describe-v1.json'


class A2ResourceTests(unittest.TestCase):
    def documents(self):
        raw, opts = inputs()
        options = dict(opts, structured_inventory=True, resource_comparison=True)
        return raw, options

    def test_roundtrip_all_formats_and_legacy(self):
        raw, options = self.documents()
        old = metadata_report.parse_report(raw, **dict(options, resource_comparison=False))
        self.assertNotIn('resource_comparison', json.loads(old))
        model = a2_verify.verify_json(metadata_report.parse_report(raw, **options))
        self.assertEqual(model['resource_comparison'],
                         adapter_resources.build(model['adapter'], model['inventory_details'],
                                                 inventory_kind='summary'))
        package = metadata_report.parse_report(raw, output_format='zip', **options)
        self.assertEqual(a2_verify.verified_zip_model(package), model)
        html = metadata_report.parse_report(raw, output_format='html', **options)
        self.assertIn(b'id="recursos"', html)
        self.assertIn(b'href="#recursos"', html)
        self.assertNotIn('não confrontados'.encode('utf-8'), html)
        self.assertNotIn(b'id="recursos"', metadata_report.parse_report(
            raw, output_format='html', **dict(options, resource_comparison=False)))
        page = workspace_dossier.build(encode(notebook()), metadata_zip=package)
        self.assertIn('Comparação quantitativa de recursos'.encode('utf-8'), page)
        self.assertEqual(page, workspace_dossier.build(encode(notebook()),
                                                      metadata_json=encode(model)))
        delta = a2_compare.compare_verified(a2_verify.verify_json(old), model)
        self.assertEqual(delta['sections']['resource_comparison']['state'], 'added')
        self.assertEqual(a2_compare.compare_verified(model, model)['sections']
                         ['resource_comparison']['state'], 'unchanged')
        self.assertNotIn('resource_comparison',
                         a2_compare.compare_verified(a2_verify.verify_json(old),
                                                     a2_verify.verify_json(old))['sections'])

    def test_recalculated_hashes_and_type_confusion_rejected(self):
        raw, options = self.documents()
        model = a2_verify.verify_json(metadata_report.parse_report(raw, **options))
        for mutate in (
                lambda d: d['resource_comparison']['values']['cpu_process_logical'].update(difference=999),
                lambda d: d['resource_comparison'].update(schema_version=True),
                lambda d: d['resource_comparison'].update(backend_verified=0),
                lambda d: d['resource_comparison'].update(execution_authorized=True),
                lambda d: d['resource_comparison']['vram'].update(unknown_vram_records=999)):
            wrong = copy.deepcopy(model)
            mutate(wrong)
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(wrong))
            package = build_stored_package('metadata', {
                'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
                'relatorio.json': encode(wrong),
                'relatorio.html': metadata_html.render_report(wrong).encode('utf-8')})
            package_verify.verify_package(package, 'metadata')
            with self.assertRaises(ValueError):
                a2_verify.verify_zip(package)
        for key in ('adapter', 'inventory_details'):
            wrong = copy.deepcopy(model)
            wrong.pop(key)
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(wrong))

    def test_explicit_option_and_unknown_values(self):
        raw, options = self.documents()
        for bad in (dict(options, structured_inventory=False),
                    dict(options, adapter_payload=None),
                    dict(options, resource_comparison=1)):
            with self.assertRaises(ValueError):
                metadata_report.parse_report(raw, **bad)
        envelope = json.loads(raw)
        envelope['inventory']['cpu'].update(process_logical_count=None, process_count_source=None)
        model = a2_verify.verify_json(metadata_report.parse_report(encode(envelope), **options))
        self.assertIsNone(model['resource_comparison']['values']['cpu_process_logical']['difference'])

    def test_cli_module_and_direct_script(self):
        raw, _ = self.documents()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'envelope.json'
            path.write_bytes(raw)
            for prefix in (['-m', 'scripts.metadata_report'],
                           [str(ROOT / 'scripts' / 'metadata_report.py')]):
                cmd = [sys.executable, *prefix, '--input', str(path), '--adapter', str(ADAPTER),
                       '--structured-inventory', '--resource-comparison']
                result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                model = a2_verify.verify_json(result.stdout)
                self.assertIn('resource_comparison', model)
                invalid = subprocess.run([arg for arg in cmd if arg != '--structured-inventory'],
                                         cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual((invalid.returncode, invalid.stdout), (2, b''))


if __name__ == '__main__':
    unittest.main()
