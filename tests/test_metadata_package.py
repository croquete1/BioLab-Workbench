"""Provas do ZIP de metadados; não contém entradas brutas nem executáveis."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

from scripts import (demo_panel, hardware_summary, metadata_package, metadata_report,
                     package_format, package_verify)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'
MEMBERS = ['LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json']


def envelope():
    return {
        'schema_version': 1,
        'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }


def encode(data):
    return json.dumps(data).encode('utf-8')


class MetadataPackageTests(unittest.TestCase):
    def test_fixed_members_hashes_and_exact_report_bytes(self):
        data = envelope()
        data['inventory']['host'] = 'private-fixture-host'
        payload = encode(data)
        package = metadata_report.parse_report(payload, output_format='zip')
        self.assertEqual(package, metadata_report.parse_report(payload, output_format='zip'))
        with ZipFile(BytesIO(package)) as archive:
            self.assertEqual(archive.namelist(), MEMBERS)
            self.assertIsNone(archive.testzip())
            for info in archive.infolist():
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(info.compress_type, ZIP_STORED)
                self.assertEqual(info.create_system, 3)
                self.assertEqual(info.external_attr, 0o100644 << 16)
                self.assertNotIn(b'private-fixture-host', archive.read(info))
            expected = [f'{sha256(archive.read(name)).hexdigest()}  {name}'
                        for name in MEMBERS if name != 'SHA256SUMS']
            self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(), expected)
            for output_format in ('json', 'html'):
                self.assertEqual(archive.read('relatorio.' + output_format),
                                 metadata_report.parse_report(payload, output_format=output_format))

    def test_split_input_and_process_produce_identical_package(self):
        data = envelope()
        full = encode(data)
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        expected = metadata_report.parse_report(full, output_format='zip')
        self.assertEqual(metadata_report.parse_report(
            pair, inventory_payload=inventory, output_format='zip'), expected)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário.json'
            path.write_bytes(inventory)
            for args, payload in [
                ([], full), (['--inventory', str(path)], pair),
            ]:
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.metadata_report', '--format', 'zip', *args],
                    input=payload, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertEqual(result.stdout, expected)

    def test_invalid_or_oversized_input_never_produces_archive(self):
        data = envelope()
        data['references']['references'][0]['sha256'] = 'c' * 64
        for payload in (encode(data), b'{}', b'\xff',
                        b' ' * (metadata_report.MAX_INPUT + 1)):
            with self.subTest(length=len(payload)):
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.metadata_report', '--format', 'zip'],
                    input=payload, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')

    def test_maximum_reference_union_preserves_every_entry(self):
        data = envelope()
        a, b = 'a' * 64, 'b' * 64
        current = [{'identifier': f'new-{i:03}', 'sha256': a} for i in range(256)]
        entries = [
            {'identifier': entry['identifier'], 'state': 'added',
             'previous_sha256': None, 'current_sha256': a} for entry in current
        ] + [
            {'identifier': f'old-{i:03}', 'state': 'removed',
             'previous_sha256': b, 'current_sha256': None} for i in range(256)
        ]
        data['references'].update(reference_count=256, references=current)
        data['comparison'].update(added=256, removed=256, changed=0, unchanged=0, entries=entries)
        payload = encode(data)
        package = metadata_report.parse_report(payload, output_format='zip')
        package_verify.verify_package(package, 'metadata')
        with ZipFile(BytesIO(package)) as archive:
            report = json.loads(archive.read('relatorio.json'))
            self.assertEqual(len(report['references']['references']), 256)
            self.assertEqual(len(report['comparison']['entries']), 512)
            self.assertEqual(archive.read('relatorio.html'),
                             metadata_report.parse_report(payload, output_format='html'))

    def test_output_size_boundary_and_preflight(self):
        overhead = len(metadata_package.build_package(b'', b''))
        size = package_verify.MAX_PACKAGE_BYTES - overhead
        exact = metadata_package.build_package(b'x' * size, b'')
        self.assertEqual(len(exact), package_verify.MAX_PACKAGE_BYTES)
        package_verify.verify_package(exact, 'metadata')
        with (patch.object(package_format, 'sha256', side_effect=AssertionError('hash')),
              patch.object(package_format, 'ZipFile', side_effect=AssertionError('ZIP')),
              self.assertRaises(ValueError)):
            metadata_package.build_package(b'x' * size, b'y')

    def test_summary_package_matches_original_and_verifies_by_real_cli(self):
        data = envelope()
        original = metadata_report.parse_report(encode(data), output_format='zip')
        data['inventory'] = json.loads(hardware_summary.parse_report(
            encode(data['inventory']), output_format='json'))
        produced = metadata_report.parse_report(
            encode(data), output_format='zip', inventory_kind='summary')
        self.assertEqual(produced, original)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'relatório local.zip'
            path.write_bytes(produced)
            result = subprocess.run(
                [sys.executable, '-m', 'scripts.package_verify', 'metadata', str(path)],
                cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b'')
            self.assertEqual(path.read_bytes(), produced)
        with ZipFile(BytesIO(produced)) as archive:
            self.assertEqual(archive.namelist(), MEMBERS)
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(), [
                f'{sha256(archive.read(name)).hexdigest()}  {name}'
                for name in MEMBERS if name != 'SHA256SUMS'])


if __name__ == '__main__':
    unittest.main()
