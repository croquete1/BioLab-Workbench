"""Provas da projeção NVIDIA guardada e sua integração A2."""
import copy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import a2_verify, demo_panel, metadata_report, nvidia_inventory, nvidia_summary

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def envelope():
    return encode({'schema_version': 1, 'inventory': demo_panel.fixture_inventory(),
                   'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
                   'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8'))})


def observation():
    return nvidia_inventory.parse_inventory(
        b'0000:01:00.0,8192,620.70\n0000:02:00.0,4096,N/A\n'
        b'0000:03:00.0,8192,620.70\n0000:04:00.0,N/A,620.70')


class NvidiaSummaryTests(unittest.TestCase):
    def test_projection_is_order_independent_and_has_no_identities(self):
        data = observation()
        result = nvidia_summary.project(data)
        self.assertEqual(result, {
            'schema_version': 1, 'source': 'nvidia-smi', 'status': 'partial',
            'received_records': 4, 'vram_known_records': 3, 'driver_known_records': 3,
            'vram_distribution': [{'vram_total_bytes': 4096 * 1024**2, 'records': 1},
                                  {'vram_total_bytes': 8192 * 1024**2, 'records': 2}],
            'device_identity_verified': False, 'compute_capabilities_verified': False})
        data['devices'].reverse()
        self.assertEqual(nvidia_summary.project(data), result)
        self.assertNotIn(b'00000000', encode(result))
        self.assertNotIn(b'620.70', encode(result))

    def test_empty_and_unavailable_states_distinct(self):
        observed = nvidia_summary.project(nvidia_inventory.result('observed'))
        self.assertEqual(observed['received_records'], 0)
        self.assertEqual(observed['vram_known_records'], 0)
        for status in ('unavailable', 'unsupported', 'invalid'):
            data = nvidia_summary.project(nvidia_inventory.result(status))
            for key in nvidia_summary.COUNTS:
                self.assertIsNone(data[key])
            self.assertEqual(data['vram_distribution'], [])

    def test_maximum_distribution_and_input_limit(self):
        rows = [f'{index:04x}:01:00.0,{index + 1},620.70' for index in range(256)]
        raw = encode(nvidia_inventory.parse_inventory('\n'.join(rows).encode()))
        projection = nvidia_summary.decode_projection(raw)
        self.assertEqual(len(projection['vram_distribution']), 256)
        self.assertEqual(projection['received_records'], 256)
        padded = raw + b' ' * (nvidia_summary.NVIDIA_MAX_INPUT - len(raw))
        self.assertEqual(nvidia_summary.decode_projection(padded), projection)
        for payload in (padded + b' ', b'null', b'{"a":1,"a":2}', b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                metadata_report.parse_report(envelope(), nvidia_payload=payload)

    def test_mutated_projections_rejected(self):
        report = json.loads(metadata_report.parse_report(envelope(), nvidia_payload=encode(observation())))
        for change in (
                lambda x: x.update(schema_version=True),
                lambda x: x.update(status='observed'),
                lambda x: x.update(status='unavailable'),
                lambda x: x.update(received_records=True),
                lambda x: x.update(driver_known_records=5),
                lambda x: x.update(vram_known_records=2),
                lambda x: x.update(compute_capabilities_verified=True),
                lambda x: x.update(device_identity_verified=True),
                lambda x: x.update(pci_address='private'),
                lambda x: x['vram_distribution'].reverse(),
                lambda x: x['vram_distribution'][0].update(vram_total_bytes=1),
                lambda x: x['vram_distribution'][0].update(records=0),
                lambda x: x['vram_distribution'][0].update(records=True),
                lambda x: x['vram_distribution'].append(dict(x['vram_distribution'][-1]))):
            altered = copy.deepcopy(report)
            change(altered['nvidia_summary'])
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(altered))
        for change in (
                lambda x: x['devices'][1].update(pci_address=x['devices'][0]['pci_address']),
                lambda x: x['devices'][0].update(vram_total_bytes=1),
                lambda x: x['devices'][0].update(driver_version='private'),
                lambda x: x.update(compute_capabilities_verified=True)):
            data = observation()
            change(data)
            with self.assertRaises(ValueError):
                metadata_report.parse_report(envelope(), nvidia_payload=encode(data))

    def test_all_formats_and_omission(self):
        raw = envelope()
        nvidia = encode(observation())
        baseline = {fmt: metadata_report.parse_report(raw, output_format=fmt)
                    for fmt in ('json', 'html', 'zip')}
        output = {fmt: metadata_report.parse_report(raw, nvidia_payload=nvidia, output_format=fmt)
                  for fmt in baseline}
        model = a2_verify.verify_json(output['json'])
        self.assertEqual(model['nvidia_summary'], nvidia_summary.project(observation()))
        self.assertIn(b'id="nvidia"', output['html'])
        self.assertIn(b'href="#nvidia"', output['html'])
        a2_verify.verify_zip(output['zip'])
        with ZipFile(BytesIO(output['zip'])) as package:
            self.assertEqual(package.read('relatorio.json'), output['json'])
            self.assertEqual(package.read('relatorio.html'), output['html'])
        for fmt in baseline:
            self.assertEqual(metadata_report.parse_report(raw, output_format=fmt), baseline[fmt])
            self.assertNotEqual(output[fmt], baseline[fmt])
            self.assertNotIn(b'620.70', output[fmt])
            self.assertNotIn(b'00000000:01:00.0', output[fmt])

    def test_cli_saved_file_errors_and_no_partial_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base, gpu = root / 'envelope.json', root / 'private-gpu.json'
            base.write_bytes(envelope())
            command = [sys.executable, '-m', 'scripts.metadata_report', '--input', str(base),
                       '--nvidia', str(gpu)]
            for data, code in ((encode(observation()), 0), (b'null', 2),
                               (b' ' * (nvidia_summary.NVIDIA_MAX_INPUT + 1), 2), (None, 1)):
                if data is None:
                    gpu.unlink()
                else:
                    gpu.write_bytes(data)
                result = subprocess.run(command, cwd=ROOT, input=b'invalid', capture_output=True,
                                        timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(b'private-gpu', result.stderr)
                else:
                    a2_verify.verify_json(result.stdout)
                    self.assertEqual(result.stderr, b'')
