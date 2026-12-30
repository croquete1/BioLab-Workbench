"""Publicação de diagnósticos próprios sem sobrescrever dados existentes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests.test_hardware_summary import fixture
from tests.test_a2_verify import inputs
from scripts import a2_verify, metadata_report

ROOT = Path(__file__).resolve().parents[1]


def encoded(data):
    return json.dumps(data).encode('utf-8')


class A2PublicationTests(unittest.TestCase):
    def exercise(self, module, arguments, formats, sources, directory, *, stdin=None):
        for direct in (False, True):
            prefix = [sys.executable, '-X', 'faulthandler']
            prefix += ([str(ROOT / 'scripts' / (module + '.py'))]
                       if direct else ['-m', 'scripts.' + module])
            for fmt in formats:
                with self.subTest(module=module, direct=direct, fmt=fmt):
                    cmd = prefix + arguments + ['--format', fmt]
                    def run(*extra):
                        result = subprocess.run(cmd + list(extra), cwd=ROOT, input=stdin,
                                                capture_output=True, timeout=30)
                        if result.returncode not in (0, 1, 2):
                            # Só indicar a etapa e a linha de código própria,
                            # nunca argumentos, caminhos locais ou dados A2.
                            import re
                            frames = re.findall(rb'[/\\]([a-zA-Z0-9_]+\.py)", line ([0-9]+)',
                                                result.stderr[:8192])
                            trace = ' '.join((file + b':' + line).decode('ascii')
                                             for file, line in frames[:6])
                            self.fail(f'Python {sys.version.split()[0]} '
                                      f'0x{result.returncode & 0xffffffff:08X} {trace}')
                        return result
                    expected = run()
                    self.assertEqual((expected.returncode, expected.stderr), (0, b''))
                    target = directory / 'novo.bin'
                    result = run('--output', str(target))
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (0, b'', b''))
                    self.assertEqual(target.read_bytes(), expected.stdout)
                    result = run('--output', str(target))
                    refusal = 'Destino existente; nenhum ficheiro substituído.\n'.encode()
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (1, b'', refusal))
                    self.assertEqual(target.read_bytes(), expected.stdout)
                    for path, data in sources.items():
                        result = run('--output', str(path))
                        self.assertEqual((result.returncode, result.stdout, result.stderr),
                                         (1, b'', refusal))
                        self.assertEqual(path.read_bytes(), data)
                    target.unlink()
                    self.assertEqual(list(directory.glob('.biolab-output-*')), [])

    def test_inventory_formats_and_transports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'inventory.json'
            data = encoded(fixture())
            path.write_bytes(data)
            self.exercise('hardware_summary', ['--input', str(path)],
                          ('json', 'text'), {path: data}, root)
            self.exercise('hardware_summary', [], ('json', 'text'), {path: data},
                          root, stdin=data)

    def test_hardware_comparison_formats_and_transports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            previous, current = root / 'previous.json', root / 'current.json'
            a, b = fixture(), fixture()
            b['memory']['available_bytes'] = 1
            previous.write_bytes(encoded(a))
            current.write_bytes(encoded(b))
            sources = {previous: previous.read_bytes(), current: current.read_bytes()}
            self.exercise('hardware_compare', ['--previous', str(previous),
                                               '--current', str(current)],
                          ('json', 'text', 'html'), sources, root)
            self.exercise('hardware_compare', [], ('json', 'text', 'html'), sources,
                          root, stdin=encoded({'schema_version': 1, 'previous': a, 'current': b}))

    def test_a2_export_and_compare_formats(self):
        raw, options = inputs()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            envelope, adapter = root / 'envelope.json', root / 'adapter.json'
            envelope.write_bytes(raw)
            adapter.write_bytes(options['adapter_payload'])
            sources = {envelope: raw, adapter: adapter.read_bytes()}
            self.exercise('metadata_report', ['--input', str(envelope), '--adapter',
                                             str(adapter), '--structured-inventory',
                                             '--resource-comparison'],
                          ('json', 'html', 'zip'), sources, root)
            previous, current = root / 'previous.json', root / 'current.zip'
            previous.write_bytes(metadata_report.parse_report(raw))
            current.write_bytes(metadata_report.parse_report(
                raw, output_format='zip', adapter_payload=adapter.read_bytes(),
                structured_inventory=True, resource_comparison=True))
            self.assertIn('resource_comparison', a2_verify.verified_zip_model(current.read_bytes()))
            self.exercise('a2_compare', ['--previous', str(previous), '--current', str(current),
                                        '--previous-kind', 'json', '--current-kind', 'zip'],
                          ('json', 'text'), {previous: previous.read_bytes(),
                                            current: current.read_bytes()}, root)

    def test_invalid_missing_and_unwritable_destinations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, destination = root / 'source.json', root / 'result.json'
            cmd = [sys.executable, '-m', 'scripts.hardware_summary', '--input', str(source)]
            def run(target):
                return subprocess.run(cmd + ['--output', str(target)], cwd=ROOT,
                                      capture_output=True, timeout=30)
            source.write_bytes(b'null')
            self.assertEqual(run(destination).returncode, 2)
            self.assertFalse(destination.exists())
            self.assertEqual(run(source).returncode, 2)
            self.assertEqual(source.read_bytes(), b'null')
            source.unlink()
            self.assertEqual(run(destination).returncode, 1)
            self.assertFalse(destination.exists())
            source.write_bytes(encoded(fixture()))
            self.assertEqual(run(root / 'missing' / 'result.json').returncode, 1)
            self.assertEqual(run(root).returncode, 1)
            self.assertEqual(list(root.glob('.biolab-output-*')), [])


if __name__ == '__main__':
    unittest.main()
