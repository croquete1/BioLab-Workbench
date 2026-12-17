"""Requisitos e inventário: comparação aritmética, sem hardware ou admissão."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import adapter_resources as resources
from scripts.hardware_summary import validate_inventory
from tests.test_hardware_summary import fixture

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = Path(__file__).parent / 'fixtures' / 'adapter-describe-v1.json'
MIB = resources.MIB


def inputs():
    adapter = json.loads(ADAPTER.read_text(encoding='utf-8'))
    hardware = fixture()
    hardware['memory'].update(total_bytes=4096 * MIB, available_bytes=2048 * MIB - 1)
    hardware['storage'].update(total_bytes=1024 * MIB, used_bytes=512 * MIB,
                               available_bytes=512 * MIB)
    hardware['graphics']['devices'] = [
        {'vram_status': 'observed', 'vram_total_bytes': 768 * MIB},
        {'vram_status': 'observed', 'vram_total_bytes': 768 * MIB},
        {'vram_status': 'unavailable', 'vram_total_bytes': None},
    ]
    return adapter, hardware


def encode(data):
    return json.dumps(data).encode('utf-8')


class AdapterResourceTests(unittest.TestCase):
    def test_exact_differences_and_immutable_inputs(self):
        adapter, hardware = inputs()
        before = copy.deepcopy((adapter, hardware))
        report = resources.build(adapter, hardware)
        self.assertEqual((adapter, hardware), before)
        self.assertEqual(report['values']['cpu_process_logical']['difference'], 0)
        self.assertEqual(report['values']['ram_total']['difference'], 2048 * MIB)
        self.assertEqual(report['values']['ram_available']['difference'], -1)
        self.assertEqual(report['values']['disk_available']['difference'], 0)
        self.assertEqual(report['vram']['distribution'], [
            {'total_bytes': 768 * MIB, 'record_count': 2, 'difference': -256 * MIB}])
        self.assertEqual(report['vram']['unknown_vram_records'], 1)
        self.assertTrue(all(value is False for key, value in report.items()
                            if key.endswith(('_verified', '_authorized', '_reserved'))))
        self.assertFalse(report['vram']['available_vram_verified'])
        self.assertNotIn('adapter_id', report)
        self.assertNotIn('artifact_sha256', report)

    def test_unknown_not_zero_and_no_cpu_total_fallback(self):
        adapter, hardware = inputs()
        hardware['cpu'].update(process_logical_count=None, process_count_source=None)
        hardware['memory'].update(status='partial', available_bytes=None)
        hardware['storage'].update(available_bytes=0)
        hardware['graphics'] = {'status': 'unavailable', 'devices': []}
        report = resources.build(adapter, hardware)
        self.assertIsNone(report['values']['cpu_process_logical']['observed'])
        self.assertIsNone(report['values']['ram_available']['difference'])
        self.assertEqual(report['values']['disk_available']['observed'], 0)
        self.assertEqual(report['values']['disk_available']['difference'], -512 * MIB)
        self.assertIsNone(report['vram']['received_records'])
        self.assertIsNone(report['vram']['unknown_vram_records'])
        self.assertEqual(report['vram']['distribution'], [])
        hardware['graphics']['status'] = 'observed'
        report = resources.build(adapter, hardware)
        self.assertEqual(report['vram']['received_records'], 0)
        self.assertEqual(report['vram']['unknown_vram_records'], 0)

    def test_cpu_backend_and_summary_equivalence(self):
        adapter, hardware = inputs()
        adapter['backend'] = 'cpu'
        adapter['requirements']['vram_mib'] = 0
        report = resources.build(adapter, hardware)
        self.assertEqual(report, resources.build(adapter, validate_inventory(hardware),
                                                  inventory_kind='summary'))
        self.assertFalse(report['vram']['requested'])
        self.assertIsNone(report['vram']['distribution'][0]['difference'])
        self.assertIn('CPU: sem pedido de VRAM.', resources.render_text(report))
        hardware['graphics']['devices'].reverse()
        self.assertEqual(report, resources.build(adapter, hardware))

    def test_reject_invalid_contracts_and_size_before_output(self):
        adapter, hardware = inputs()
        for change in (
                lambda a, h: a.update(execution_authorized=True),
                lambda a, h: a['requirements'].update(memory_mib=True),
                lambda a, h: h['memory'].update(available_bytes=2**64),
                lambda a, h: h['cpu'].update(process_logical_count=99),
                lambda a, h: h.update(compute_capabilities_verified=True)):
            a, h = copy.deepcopy((adapter, hardware))
            change(a, h)
            with self.assertRaises(ValueError):
                resources.parse_report(encode(a), encode(h))
        for bad in (b'null', b'{"a":1,"a":2}', b' ' * (resources.MAX_ADAPTER + 1)):
            with self.assertRaises(ValueError):
                resources.parse_report(bad, encode(hardware))
        with self.assertRaises(ValueError):
            resources.parse_report(encode(adapter), encode(hardware), inventory_kind='summary')
        with self.assertRaises(ValueError):
            resources.parse_report(encode(adapter), encode(hardware), output_format='bad')

    def test_cli_json_text_and_exclusive_output(self):
        adapter, hardware = inputs()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'inventario.json'
            path.write_bytes(encode(hardware))
            cmd = [sys.executable, '-m', 'scripts.adapter_resources', '--adapter', str(ADAPTER),
                   '--inventory', str(path)]

            def run(*args):
                return subprocess.run(cmd + list(args), cwd=ROOT, capture_output=True, timeout=30)

            result = run('--format', 'json')
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            self.assertEqual(json.loads(result.stdout), resources.build(adapter, hardware))
            text = run()
            self.assertEqual(text.returncode, 0)
            self.assertIn(b'Sem sele', text.stdout)
            self.assertNotIn(b'fixture-adapter', text.stdout)
            target = root / 'resultado.json'
            result = run('--format', 'json', '--output', str(target))
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            original = target.read_bytes()
            self.assertEqual(run('--output', str(target)).returncode, 1)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(run('--output', str(path)).returncode, 1)
            self.assertEqual(path.read_bytes(), encode(hardware))
            path.write_bytes(b'null')
            missing = root / 'nao-criado.json'
            result = run('--output', str(missing))
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(missing.exists())
            path.unlink()
            result = run()
            self.assertEqual((result.returncode, result.stdout), (1, b''))


if __name__ == '__main__':
    unittest.main()
