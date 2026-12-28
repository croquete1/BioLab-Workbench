"""Comparação independente de VRAM NVIDIA e inventário geral."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import (a2_verify, adapter_resources as resources, metadata_html,
                     metadata_package, metadata_report, nvidia_inventory, nvidia_summary,
                     package_verify, workspace_dossier)
from scripts.package_format import build_stored_package
from tests.test_adapter_resources import inputs as resource_inputs
from tests.test_a2_verify import inputs, encode
from tests.test_nvidia_summary import observation
from tests.test_workspace_dossier import notebook

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / 'tests' / 'fixtures' / 'adapter-describe-v1.json'
MIB = resources.MIB


class NvidiaResourceTests(unittest.TestCase):
    def test_separate_distributions_and_immutable_inputs(self):
        adapter, inventory = resource_inputs()
        nvidia = nvidia_summary.project(observation())
        before = copy.deepcopy((adapter, inventory, nvidia))
        old = resources.build(adapter, inventory)
        report = resources.build(adapter, inventory, nvidia=nvidia)
        self.assertEqual((adapter, inventory, nvidia), before)
        self.assertEqual(report['schema_version'], 2)
        self.assertEqual(report['vram'], old['vram'])
        self.assertEqual(report['nvidia_vram']['distribution'], [
            {'total_bytes': 4096 * MIB, 'record_count': 1, 'difference': 3072 * MIB},
            {'total_bytes': 8192 * MIB, 'record_count': 2, 'difference': 7168 * MIB},
        ])
        self.assertEqual(report['nvidia_vram']['unknown_vram_records'], 1)
        self.assertEqual(report['nvidia_vram']['received_records'], 4)
        self.assertTrue(all(value is False for key, value in report['nvidia_vram'].items()
                            if key.endswith('_verified')))
        self.assertNotIn(b'620.70', encode(report))
        self.assertNotIn(b'00000000:01:00.0', encode(report))
        text = resources.render_text(report)
        self.assertIn('independente do inventário geral', text)
        self.assertIn('Não cruzar, somar ou substituir', text)

    def test_zero_unknown_cpu_and_invalid_summary(self):
        adapter, inventory = resource_inputs()
        adapter['backend'] = 'cpu'
        adapter['requirements']['vram_mib'] = 0
        for state, count in (('observed', 0), ('unavailable', None),
                             ('unsupported', None), ('invalid', None)):
            nvidia = nvidia_summary.project(nvidia_inventory.result(state))
            report = resources.build(adapter, inventory, nvidia=nvidia)['nvidia_vram']
            self.assertIs(report['requested'], False)
            self.assertEqual(report['unknown_vram_records'], count)
            self.assertEqual(report['received_records'], count)
            self.assertEqual(report['distribution'], [])
        nvidia = nvidia_summary.project(observation())
        report = resources.build(adapter, inventory, nvidia=nvidia)['nvidia_vram']
        self.assertTrue(all(row['difference'] is None for row in report['distribution']))
        nvidia['received_records'] = True
        with self.assertRaises(ValueError):
            resources.build(adapter, inventory, nvidia=nvidia)

    def test_a2_v2_recalculation_and_historical_v1(self):
        raw, opts = inputs()
        options = dict(opts, structured_inventory=True, resource_comparison=True,
                       nvidia_payload=encode(observation()))
        model = a2_verify.verify_json(metadata_report.parse_report(raw, **options))
        package = metadata_report.parse_report(raw, output_format='zip', **options)
        self.assertEqual(a2_verify.verified_zip_model(package), model)
        self.assertEqual(model['resource_comparison'], resources.build(
            model['adapter'], model['inventory_details'], inventory_kind='summary',
            nvidia=model['nvidia_summary']))
        self.assertIn('consulta guardada, independente'.encode(),
                      workspace_dossier.build(encode(notebook()), metadata_zip=package))
        legacy = copy.deepcopy(model)
        legacy['resource_comparison'] = resources.build(
            model['adapter'], model['inventory_details'], inventory_kind='summary')
        self.assertEqual(a2_verify.verify_json(encode(legacy)), legacy)
        def pack(data):
            return build_stored_package('metadata', {
                'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
                'relatorio.json': encode(data),
                'relatorio.html': metadata_html.render_report(data).encode('utf-8')})
        self.assertEqual(a2_verify.verified_zip_model(pack(legacy)), legacy)
        for change in (
                lambda d: d.pop('nvidia_summary'),
                lambda d: d['resource_comparison'].pop('nvidia_vram'),
                lambda d: d['resource_comparison'].update(schema_version=1),
                lambda d: d['resource_comparison'].update(schema_version=True),
                lambda d: d['resource_comparison']['nvidia_vram'].update(backend_verified=0),
                lambda d: d['resource_comparison']['nvidia_vram']['distribution'][0].update(
                    difference=0),
                lambda d: d['resource_comparison']['nvidia_vram'].update(unknown_vram_records=0)):
            wrong = copy.deepcopy(model)
            change(wrong)
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(wrong))
            rebuilt = pack(wrong)
            package_verify.verify_package(rebuilt, 'metadata')
            with self.assertRaises(ValueError):
                a2_verify.verify_zip(rebuilt)

    def test_cli_saved_nvidia_and_preserve_sources(self):
        adapter, inventory = resource_inputs()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inv, gpu, target = (root / name for name in ('inv.json', 'gpu.json', 'new.json'))
            inv.write_bytes(encode(inventory))
            gpu.write_bytes(encode(observation()))
            expected = resources.build(adapter, inventory, nvidia=nvidia_summary.project(observation()))
            for prefix in (['-m', 'scripts.adapter_resources'],
                           [str(ROOT / 'scripts' / 'adapter_resources.py')]):
                cmd = [sys.executable, *prefix, '--adapter', str(ADAPTER), '--inventory',
                       str(inv), '--nvidia', str(gpu), '--format', 'json']
                def run(*extra):
                    return subprocess.run(cmd + list(extra), cwd=ROOT, capture_output=True, timeout=30)
                result = run()
                self.assertEqual((result.returncode, result.stderr), (0, b''))
                self.assertEqual(json.loads(result.stdout), expected)
                result = run('--output', str(target))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                self.assertEqual(json.loads(target.read_bytes()), expected)
                self.assertEqual(run('--output', str(gpu)).returncode, 1)
                self.assertEqual(gpu.read_bytes(), encode(observation()))
                target.unlink()
            gpu.write_bytes(b'null')
            result = run('--output', str(target))
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(target.exists())
            gpu.unlink()
            self.assertEqual(run('--output', str(target)).returncode, 1)
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
