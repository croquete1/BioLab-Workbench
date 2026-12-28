"""VRAM livre guardada, sem sondagem ou associação entre dispositivos."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import (a2_verify, adapter_resources as resources, metadata_html,
                     metadata_package, metadata_report, nvidia_summary, nvidia_telemetry as nt,
                     package_verify, workspace_dossier)
from scripts.package_format import build_stored_package
from tests.test_adapter_resources import inputs as resource_inputs
from tests.test_a2_verify import inputs, encode
from tests.test_nvidia_summary import observation
from tests.test_workspace_dossier import notebook

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / 'tests' / 'fixtures' / 'adapter-describe-v1.json'
MIB = nt.MIB


def fixture():
    return nt.parse_telemetry(
        b'0000:01:00.0,8192,8192,0,45,7.123\n'
        b'0000:02:00.0,8192,1024,7000,47,19.456\n'
        b'0000:03:00.0,8192,1024,7000,N/A,20.456\n'
        b'0000:04:00.0,8192,N/A,N/A,46,5.123')


class TelemetryResourceTests(unittest.TestCase):
    def test_exact_marginal_comparison_and_immutable_sources(self):
        adapter, inventory = resource_inputs()
        source = fixture()
        before = copy.deepcopy(source)
        with patch.object(nt, 'capture', side_effect=AssertionError('sondagem')):
            projection = nt.project_free_vram(source)
            report = resources.build(adapter, inventory, free_vram=projection)
        self.assertEqual(source, before)
        self.assertEqual(report['schema_version'], 3)
        self.assertEqual(report['vram'], resources.build(adapter, inventory)['vram'])
        self.assertEqual(report['telemetry_vram']['distribution'], [
            {'free_bytes': 0, 'record_count': 1, 'difference': -1024 * MIB},
            {'free_bytes': 7000 * MIB, 'record_count': 2, 'difference': 5976 * MIB}])
        self.assertEqual(report['telemetry_vram']['unknown_vram_records'], 1)
        self.assertFalse(report['telemetry_vram']['current_availability_verified'])
        self.assertNotIn(b'temperature_celsius', encode(projection))
        self.assertNotIn(b'power_milliwatts', encode(report))
        self.assertIn('Sem garantia de disponibilidade atual', resources.render_text(report))

    def test_states_cpu_and_strict_projection(self):
        adapter, inventory = resource_inputs()
        adapter['backend'] = 'cpu'
        adapter['requirements']['vram_mib'] = 0
        for state, count in (('observed', 0), ('unavailable', None),
                             ('unsupported', None), ('invalid', None)):
            report = resources.build(adapter, inventory, free_vram=nt.project_free_vram(
                nt.result(state)))['telemetry_vram']
            self.assertEqual(report['received_records'], count)
            self.assertEqual(report['unknown_vram_records'], count)
            self.assertEqual(report['distribution'], [])
        source = nt.parse_telemetry(b'0000:01:00.0,8192,0,8192,N/A,1')
        projection = nt.project_free_vram(source)
        self.assertEqual(projection['status'], 'partial')
        self.assertEqual(projection['known_records'], 1)
        report = resources.build(adapter, inventory, free_vram=projection)
        self.assertIsNone(report['telemetry_vram']['distribution'][0]['difference'])
        for mutate in (
                lambda d: d.update(schema_version=True),
                lambda d: d.update(known_records=0),
                lambda d: d.update(current_availability_verified=True),
                lambda d: d['distribution'][0].update(free_bytes=1),
                lambda d: d['distribution'][0].update(records=True),
                lambda d: d['distribution'].append(dict(d['distribution'][0]))):
            wrong = copy.deepcopy(projection)
            mutate(wrong)
            with self.assertRaises(ValueError):
                resources.build(adapter, inventory, free_vram=wrong)

    def test_a2_v3_and_legacy_versions_with_rebuilt_packages(self):
        raw, opts = inputs()
        options = dict(opts, structured_inventory=True, resource_comparison=True,
                       nvidia_payload=encode(observation()))
        legacy = metadata_report.parse_report(raw, **options)
        self.assertEqual(a2_verify.verify_json(legacy)['resource_comparison']['schema_version'], 2)
        options['telemetry_payload'] = nt.encode_report(fixture())
        model = a2_verify.verify_json(metadata_report.parse_report(raw, **options))
        package = metadata_report.parse_report(raw, output_format='zip', **options)
        self.assertEqual(a2_verify.verified_zip_model(package), model)
        self.assertEqual(model['resource_comparison']['schema_version'], 3)
        self.assertIn('nvidia_vram', model['resource_comparison'])
        self.assertEqual(model['resource_comparison'], resources.build(
            model['adapter'], model['inventory_details'], inventory_kind='summary',
            nvidia=model['nvidia_summary'], free_vram=model['nvidia_free_vram']))
        self.assertIn('VRAM livre NVIDIA'.encode(),
                      workspace_dossier.build(encode(notebook()), metadata_zip=package))
        with self.assertRaises(ValueError):
            metadata_report.parse_report(raw, **dict(options, resource_comparison=False))
        for mutate in (
                lambda d: d.pop('nvidia_free_vram'),
                lambda d: d['resource_comparison'].update(schema_version=2),
                lambda d: d['resource_comparison']['telemetry_vram'].update(
                    current_availability_verified=True),
                lambda d: d['resource_comparison']['telemetry_vram']['distribution'][0].update(
                    difference=0),
                lambda d: d['nvidia_free_vram'].update(known_records=0)):
            wrong = copy.deepcopy(model)
            mutate(wrong)
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(wrong))
            rebuilt = build_stored_package('metadata', {
                'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
                'relatorio.json': encode(wrong),
                'relatorio.html': metadata_html.render_report(wrong).encode('utf-8')})
            package_verify.verify_package(rebuilt, 'metadata')
            with self.assertRaises(ValueError):
                a2_verify.verify_zip(rebuilt)

    def test_maximum_distribution_and_cli_publication(self):
        rows = [f'0000:{i:02x}:00.0,8192,0,{i},45,0'.encode() for i in range(256)]
        source = nt.parse_telemetry(b'\n'.join(rows))
        raw = nt.encode_report(source)
        projection = nt.decode_free_vram(raw)
        self.assertEqual(len(projection['distribution']), 256)
        self.assertEqual(projection['known_records'], 256)
        for bad in (b'null', b' ' * (nt.MAX_OUTPUT + 1), b'{"a":1,"a":2}'):
            with self.assertRaises(ValueError):
                nt.decode_free_vram(bad)
        adapter, inventory = resource_inputs()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inv, tele, target = (root / name for name in ('inv.json', 'tele.json', 'result.json'))
            inv.write_bytes(encode(inventory))
            tele.write_bytes(raw)
            for prefix in (['-m', 'scripts.adapter_resources'],
                           [str(ROOT / 'scripts' / 'adapter_resources.py')]):
                cmd = [sys.executable, *prefix, '--adapter', str(ADAPTER), '--inventory',
                       str(inv), '--telemetry', str(tele), '--format', 'json']
                def run(*extra):
                    return subprocess.run(cmd + list(extra), cwd=ROOT, capture_output=True, timeout=30)
                result = run('--output', str(target))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                self.assertEqual(json.loads(target.read_bytes()), resources.build(
                    adapter, inventory, free_vram=projection))
                self.assertEqual(run('--output', str(tele)).returncode, 1)
                self.assertEqual(tele.read_bytes(), raw)
                target.unlink()
            envelope, _ = inputs()
            path = root / 'envelope.json'
            path.write_bytes(envelope)
            for prefix in (['-m', 'scripts.metadata_report'],
                           [str(ROOT / 'scripts' / 'metadata_report.py')]):
                cmd = [sys.executable, *prefix, '--input', str(path), '--adapter', str(ADAPTER),
                       '--telemetry', str(tele), '--structured-inventory', '--resource-comparison']
                result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                model = a2_verify.verify_json(result.stdout)
                self.assertEqual(model['nvidia_free_vram'], projection)
                bad = subprocess.run(cmd[:-1], cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual((bad.returncode, bad.stdout), (2, b''))


if __name__ == '__main__':
    unittest.main()
