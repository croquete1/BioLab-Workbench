"""Descritor de adaptador v1 no relatório A2: validação e apresentação declarativas.

Fixtures sem valor biológico; nenhum adaptador é localizado ou executado.
"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import metadata_report, package_verify
from scripts.panel_contract import validate_adapter

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures'


def adapter():
    return json.loads((FIXTURES / 'adapter-describe-v1.json').read_text(encoding='utf-8'))


def envelope():
    from tests.test_metadata_report import fixture
    return fixture()


def encode(data):
    return json.dumps(data).encode('utf-8')


class AdapterContractTests(unittest.TestCase):
    def test_fixture_and_variants_accepted(self):
        validate_adapter(adapter())
        cpu = adapter()
        cpu['backend'] = 'cpu'
        cpu['requirements']['vram_mib'] = 0
        validate_adapter(cpu)
        limits = adapter()
        limits['adapter_version'] = '999999.0.0'
        limits['requirements'] = {'cpu_threads': 1_024, 'memory_mib': 1_048_576,
                                  'vram_mib': 1_048_576, 'disk_mib': 16_777_216,
                                  'timeout_s': 604_800}
        validate_adapter(limits)

    def test_rejects_every_contract_violation(self):
        mutations = [
            lambda d: d.update(extra=1),
            lambda d: d.pop('network'),
            lambda d: d['requirements'].pop('disk_mib'),
            lambda d: d['requirements'].update(gpu_count=1),
            lambda d: d.update(schema_version=True),
            lambda d: d.update(schema_version=2),
            lambda d: d.update(format_valid=False),
            lambda d: d.update(artifact_verified=True),
            lambda d: d.update(resources_reserved=True),
            lambda d: d.update(execution_authorized=True),
            lambda d: d.update(review_verified=True),
            lambda d: d.update(execution_authorized=0),
            lambda d: d.update(adapter_id='../escape'),
            lambda d: d.update(adapter_version='1.2'),
            lambda d: d.update(adapter_version='01.2.3'),
            lambda d: d.update(adapter_version='1.2.3-rc1'),
            lambda d: d.update(adapter_version='1000000.0.0'),
            lambda d: d.update(backend='metal'),
            lambda d: d.update(backend='CUDA'),
            lambda d: d.update(network='host'),
            lambda d: d.update(artifact_sha256='0' * 64),
            lambda d: d.update(artifact_sha256='A' * 64),
            lambda d: d['requirements'].update(cpu_threads=0),
            lambda d: d['requirements'].update(cpu_threads=1_025),
            lambda d: d['requirements'].update(cpu_threads=True),
            lambda d: d['requirements'].update(memory_mib=2048.0),
            lambda d: d['requirements'].update(timeout_s=604_801),
            lambda d: d['requirements'].update(vram_mib=0),
            lambda d: d.update(backend='cpu'),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                data = adapter()
                mutate(data)
                with self.assertRaises(ValueError):
                    validate_adapter(data)


class AdapterReportTests(unittest.TestCase):
    def test_report_adds_only_the_adapter_and_keeps_other_fields(self):
        base = json.loads(metadata_report.parse_report(encode(envelope())))
        result = json.loads(metadata_report.parse_report(
            encode(envelope()), adapter_payload=encode(adapter())))
        self.assertEqual(result.pop('adapter'), adapter())
        self.assertEqual(result, base)

    def test_html_presents_declared_requirements_without_verdict(self):
        html = metadata_report.parse_report(
            encode(envelope()), output_format='html',
            adapter_payload=encode(adapter())).decode('utf-8')
        self.assertIn('id="adaptador"', html)
        self.assertIn('href="#adaptador"', html)
        self.assertIn('<code>fixture-adapter</code>', html)
        self.assertIn('CUDA (NVIDIA)', html)
        for value in ('4 threads', '2048 MiB', '1024 MiB', '512 MiB', '600 s'):
            self.assertIn(value, html)
        self.assertIn('não confrontados', html)
        # Nenhuma conclusão de compatibilidade é publicada.
        for word in ('compatível', 'suficiente', 'aprovado', 'elegível'):
            self.assertNotIn(word, html.lower())
        plain = metadata_report.parse_report(encode(envelope()), output_format='html')
        self.assertNotIn(b'adaptador', plain.lower())

    def test_package_contains_both_representations_and_verifies(self):
        package = metadata_report.parse_report(
            encode(envelope()), output_format='zip', adapter_payload=encode(adapter()))
        package_verify.verify_package(package, 'metadata')
        self.assertEqual(package, metadata_report.parse_report(
            encode(envelope()), output_format='zip', adapter_payload=encode(adapter())))

    def test_invalid_or_ambiguous_adapter_yields_no_report(self):
        flagged = adapter()
        flagged['execution_authorized'] = True
        for payload in (b'{', b'[]', encode(flagged),
                        b'{"schema_version":1,"schema_version":1}',
                        encode(adapter()).replace(b'4', b'NaN', 1)):
            with self.subTest(payload=payload[:40]):
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(encode(envelope()), adapter_payload=payload)

    def test_explicit_null_or_scalar_is_rejected_not_treated_as_absent(self):
        # Revisão da #113: JSON null com a opção presente não equivale a omitir a opção.
        for payload in (b'null', b' null\n', b'false', b'0', b'""', b'[]', b'{}'):
            for output_format in ('json', 'html', 'zip'):
                with self.subTest(payload=payload, output_format=output_format):
                    with self.assertRaises(ValueError):
                        metadata_report.parse_report(encode(envelope()),
                                                     output_format=output_format,
                                                     adapter_payload=payload)
        with self.assertRaises(ValueError):
            metadata_report.build_report(envelope(), adapter=None)
        # Sem a opção, o relatório não tem o campo e mantém o contrato anterior.
        self.assertNotIn('adapter', metadata_report.build_report(envelope()))

    def test_combined_limit_includes_adapter(self):
        data = encode(envelope())
        padding = b' ' * (metadata_report.MAX_INPUT - len(data) - len(encode(adapter())) + 1)
        with self.assertRaises(ValueError):
            metadata_report.parse_report(data, adapter_payload=encode(adapter()) + padding)
        metadata_report.parse_report(data, adapter_payload=encode(adapter()) + padding[:-1])


class AdapterReportProcessTests(unittest.TestCase):
    def run_report(self, *args, payload):
        return subprocess.run([sys.executable, str(ROOT / 'scripts/metadata_report.py'), *args],
                              cwd=ROOT, input=payload, capture_output=True, timeout=15)

    def test_saved_adapter_matches_library_in_all_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'adaptador.json'
            path.write_bytes(encode(adapter()))
            for output_format in ('json', 'html', 'zip'):
                with self.subTest(output_format=output_format):
                    result = self.run_report('--format', output_format, '--adapter', str(path),
                                             payload=encode(envelope()))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, b'')
                    self.assertEqual(result.stdout, metadata_report.parse_report(
                        encode(envelope()), output_format=output_format,
                        adapter_payload=encode(adapter())))

    def test_adapter_file_failures_do_not_publish_output(self):
        flagged = adapter()
        flagged['resources_reserved'] = True
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            invalid = root / 'invalid.json'
            invalid.write_bytes(encode(flagged))
            oversized = root / 'oversized.json'
            oversized.write_bytes(b' ' * metadata_report.MAX_INPUT)
            null = root / 'null.json'
            null.write_bytes(b'null')
            for path, code in [(root / 'missing.json', 1), (root, 2),
                               (invalid, 2), (oversized, 2), (null, 2)]:
                with self.subTest(path=path.name):
                    result = self.run_report('--adapter', str(path), payload=encode(envelope()))
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(str(path).encode('utf-8'), result.stderr)


    def test_null_adapter_file_fails_in_every_format(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'null.json'
            path.write_bytes(b'null')
            for output_format in ('json', 'html', 'zip'):
                with self.subTest(output_format=output_format):
                    result = self.run_report('--format', output_format, '--adapter', str(path),
                                             payload=encode(envelope()))
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
