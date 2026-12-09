"""Prova integral A2: processos reais, apenas metadados sintéticos próprios."""
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import demo_panel, hardware_summary

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'
CORE = ROOT / 'target' / 'debug' / ('biolab-core.exe' if sys.platform == 'win32' else 'biolab-core')


def run(command, payload):
    return subprocess.run(command, input=payload, capture_output=True,
                          cwd=ROOT, timeout=15)


class MetadataEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CORE.is_file(), 'Compilar primeiro cargo build --locked --offline')
        self.pair = (FIXTURES / 'panel-comparison-v1.tsv').read_bytes().replace(b'\r\n', b'\n')
        _, self.current = self.pair.split(b'\n---\n', 1)

    def producer(self, command, payload):
        result = run([str(CORE), command, '1'], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        return json.loads(result.stdout)

    def envelope(self):
        return {
            'schema_version': 1,
            'references': self.producer('describe-manifest', self.current),
            'comparison': self.producer('describe-comparison', self.pair),
            'inventory': demo_panel.fixture_inventory(),
        }

    def consume(self, data):
        return run([sys.executable, '-m', 'scripts.metadata_report'],
                   json.dumps(data).encode('utf-8'))

    def test_real_producers_and_consumer_preserve_complete_contract(self):
        data = self.envelope()
        result = self.consume(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        expected = {
            'schema_version': 1,
            'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory_summary': hardware_summary.summarize(data['inventory']),
            'content_verified': False,
            'review_verified': False,
            'compute_capabilities_verified': False,
        }
        self.assertEqual(json.loads(result.stdout), expected)
        self.assertEqual(result.stdout, self.consume(data).stdout)

    def test_combined_producer_matches_existing_json_and_html(self):
        combined = self.producer('describe-pair', self.pair)
        self.assertEqual(set(combined), {'schema_version', 'references', 'comparison'})
        combined['inventory'] = demo_panel.fixture_inventory()
        separate = self.envelope()
        self.assertEqual(combined, separate)
        for output_format in ('json', 'html'):
            command = [sys.executable, '-m', 'scripts.metadata_report', '--format', output_format]
            left = run(command, json.dumps(combined).encode('utf-8'))
            right = run(command, json.dumps(separate).encode('utf-8'))
            self.assertEqual(left.returncode, 0, left.stderr)
            self.assertEqual(right.returncode, 0, right.stderr)
            self.assertEqual(left.stdout, right.stdout)
            self.assertEqual(left.stderr, b'')

    def test_pair_stdout_and_saved_inventory_feed_report_directly(self):
        result = run([str(CORE), 'describe-pair', '1'], self.pair)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário.json'
            path.write_bytes(json.dumps(demo_panel.fixture_inventory()).encode('utf-8'))
            for output_format in ('json', 'html'):
                command = [sys.executable, '-m', 'scripts.metadata_report',
                           '--format', output_format]
                expected = run(command, json.dumps(self.envelope()).encode('utf-8'))
                actual = run(command + ['--inventory', str(path)], result.stdout)
                self.assertEqual(expected.returncode, 0, expected.stderr)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertEqual(actual.stdout, expected.stdout)
                self.assertEqual(actual.stderr, b'')
            invalid = run([str(CORE), 'describe-pair', '1'], b'broken')
            self.assertEqual(invalid.returncode, 2)
            rejected = run(command + ['--inventory', str(path)], invalid.stdout)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b'')

    def test_real_pair_produces_portable_report_package(self):
        result = run([str(CORE), 'describe-pair', '1'], self.pair)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário.json'
            path.write_bytes(json.dumps(demo_panel.fixture_inventory()).encode('utf-8'))
            command = [sys.executable, '-m', 'scripts.metadata_report', '--inventory', str(path)]
            package = run(command + ['--format', 'zip'], result.stdout)
            self.assertEqual(package.returncode, 0, package.stderr)
            self.assertEqual(package.stderr, b'')
            self.assertEqual(package.stdout, run(command + ['--format', 'zip'], result.stdout).stdout)
            # Validar a mesma CLI disponível ao operador, antes de ler o ZIP.
            saved = Path(directory) / 'relatório.zip'
            saved.write_bytes(package.stdout)
            verified = run([sys.executable, '-m', 'scripts.package_verify',
                            'metadata', str(saved)], b'')
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertEqual(verified.stderr, b'')
            self.assertIn(b'Checksums e membros coerentes', verified.stdout)
            self.assertEqual(saved.read_bytes(), package.stdout)
            print(f'A2_PACKAGE_VERIFY system={sys.platform} result=PASS '
                  f'bytes={len(package.stdout)}', flush=True)
            with ZipFile(BytesIO(package.stdout)) as archive:
                self.assertEqual(archive.namelist(),
                                 ['LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json'])
                self.assertIsNone(archive.testzip())
                for output_format in ('json', 'html'):
                    expected = run(command + ['--format', output_format], result.stdout)
                    self.assertEqual(expected.returncode, 0, expected.stderr)
                    self.assertEqual(archive.read('relatorio.' + output_format), expected.stdout)
                expected_hashes = [
                    f'{sha256(archive.read(name)).hexdigest()}  {name}'
                    for name in archive.namelist() if name != 'SHA256SUMS'
                ]
                self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(),
                                 expected_hashes)
            print(f'A2_PACKAGE system={sys.platform} bytes={len(package.stdout)} '
                  f'sha256={sha256(package.stdout).hexdigest()}', flush=True)

    def test_real_producers_generate_the_readable_report(self):
        data = self.envelope()
        command = [sys.executable, '-m', 'scripts.metadata_report', '--format', 'html']
        result = run(command, json.dumps(data).encode('utf-8'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        page = result.stdout.decode('utf-8')
        self.assertIn('Relatório local de metadados', page)
        self.assertIn('Referências: 3.', page)
        self.assertEqual(page.count('Ausente no manifesto'), 2)
        for entry in data['comparison']['entries']:
            self.assertIn(entry['identifier'], page)
        data['references'] = self.producer(
            'describe-manifest', b'other-fixture\t' + b'a' * 64 + b'\n')
        rejected = run(command, json.dumps(data).encode('utf-8'))
        self.assertEqual(rejected.returncode, 2)
        self.assertEqual(rejected.stdout, b'')

    def test_two_individually_valid_producer_outputs_can_be_incompatible(self):
        data = self.envelope()
        data['references'] = self.producer(
            'describe-manifest', b'other-fixture\t' + b'a' * 64 + b'\n')
        result = self.consume(data)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')
        self.assertIn(b'Metadados', result.stderr)

    def test_producer_failure_does_not_yield_a_report(self):
        failed = run([str(CORE), 'describe-manifest', '1'], b'broken\n')
        self.assertEqual(failed.returncode, 2)
        self.assertEqual(failed.stdout, b'')
        self.assertTrue(failed.stderr)
        # Simular integração defeituosa que passa ausência de resposta ao consumidor.
        data = self.envelope()
        data['references'] = None
        result = self.consume(data)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
