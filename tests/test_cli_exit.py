"""Provas de transporte em processos reais, sem observar hardware."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import cli_exit, demo_panel, demo_package

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'
FORMATS = ('json', 'html', 'zip')


def metadata_payload():
    return json.dumps({
        'schema_version': 1,
        'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }).encode('utf-8')


def producer_commands():
    # Executar o main e a fronteira reais, mas substituir apenas a observação.
    # Não consultar hardware nem iniciar nvidia-smi nestes testes de transporte.
    for module, fixture in (
            ('hardware_inventory', 'demo_panel.fixture_inventory()'),
            ('nvidia_inventory', 'module.result("unavailable")')):
        source = (f'from scripts import {module} as module, demo_panel; '
                  f'module.inventory = lambda: {fixture}; '
                  'module.exit_cli(module.main())')
        yield module, ['-c', source]


def commands():
    return (
        ('hardware_summary', [str(ROOT / 'scripts/hardware_summary.py')],
         json.dumps(demo_panel.fixture_inventory()).encode('utf-8')),
        ('hardware_compare', [str(ROOT / 'scripts/hardware_compare.py')],
         json.dumps({'schema_version': 1, 'previous': demo_panel.fixture_inventory(),
                     'current': demo_panel.fixture_inventory()}).encode('utf-8')),
        ('demo_panel', [str(ROOT / 'scripts/demo_panel.py')], b''),
        ('demo_package', [str(ROOT / 'scripts/demo_package.py')], b''),
        *((f'metadata_{fmt}', ['-m', 'scripts.metadata_report', '--format', fmt],
           metadata_payload()) for fmt in FORMATS),
        *((name, args, b'') for name, args in producer_commands()),
    )


class CliExitTests(unittest.TestCase):
    def assert_write_failure(self, args, payload, output):
        result = subprocess.run(
            [sys.executable, *args], cwd=ROOT,
            input=payload, stdout=output, stderr=subprocess.PIPE, timeout=15,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b'Falha de escrita.', result.stderr)
        self.assertNotIn(b'Exception ignored', result.stderr)

    def test_producer_json_is_utf8_lf_independent_of_text_encoding(self):
        for name, args in producer_commands():
            expected = (demo_panel.fixture_inventory() if name == 'hardware_inventory'
                        else {'schema_version': 1, 'source': 'nvidia-smi',
                              'status': 'unavailable', 'devices': [],
                              'compute_capabilities_verified': False})
            with self.subTest(producer=name):
                result = subprocess.run(
                    [sys.executable, *args], cwd=ROOT, capture_output=True,
                    env=dict(os.environ, PYTHONIOENCODING='utf-16'), timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertEqual(result.stdout, (json.dumps(
                    expected, indent=2, sort_keys=True) + '\n').encode('utf-8'))

    def test_missing_binary_output_is_a_transport_failure(self):
        for output in (None, io.StringIO()):
            errors = io.StringIO()
            with self.subTest(output=output), \
                 patch.object(sys, 'stdout', output), \
                 patch.object(sys, 'stderr', errors):
                self.assertEqual(cli_exit.write_output(b'result'), 1)
                self.assertEqual(errors.getvalue(), 'Falha de escrita.\n')
                if output is not None:
                    self.assertEqual(output.getvalue(), '')

    def test_closed_output_and_diagnostic_streams_are_transport_failures(self):
        # TextIOWrapper fornece buffer, mas a escrita no buffer fechado falha.
        output = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
        output.close()
        errors = io.StringIO()
        with patch.object(sys, 'stdout', output), patch.object(sys, 'stderr', errors):
            self.assertEqual(cli_exit.write_output(b'result'), 1)
            self.assertEqual(errors.getvalue(), 'Falha de escrita.\n')

        for diagnostic in (None, io.StringIO(),
                           io.TextIOWrapper(io.BytesIO(), encoding='utf-8')):
            if diagnostic is not None:
                diagnostic.close()
            with self.subTest(diagnostic=diagnostic), patch.object(sys, 'stderr', diagnostic):
                self.assertEqual(cli_exit.report_error('Entrada inválida.', 2), 1)

    def test_real_process_without_output_or_diagnostic_stream(self):
        for source in (
                'sys.stdout = None; cli_exit.exit_cli(cli_exit.write_output(b"result"))',
                'sys.stdout.close(); cli_exit.exit_cli(cli_exit.write_output(b"result"))',
                'sys.stderr = None; cli_exit.exit_cli(cli_exit.report_error("invalid", 2))',
                'sys.stderr.close(); cli_exit.exit_cli(cli_exit.report_error("invalid", 2))'):
            with self.subTest(source=source):
                result = subprocess.run(
                    [sys.executable, '-c', 'import sys; from scripts import cli_exit; ' + source],
                    cwd=ROOT, capture_output=True, timeout=15,
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'Traceback', result.stderr)
                self.assertNotIn(b'Exception ignored', result.stderr)
                expected = b'Falha de escrita.\n' if 'sys.stdout' in source else b''
                self.assertEqual(result.stderr, expected)

    def test_input_transport_failure_is_distinct_from_invalid_data(self):
        # Exercitar todos os consumidores de stdin reais, sem consultar hardware.
        for module in ('hardware_summary', 'hardware_compare', 'metadata_report'):
            for setup in ('sys.stdin = None', 'sys.stdin.close()',
                          'sys.stdin = io.StringIO("{}")'):
                with self.subTest(module=module, setup=setup):
                    source = (f'import sys, io; from scripts import {module} as m; '
                              f'{setup}; m.exit_cli(m.main())')
                    result = subprocess.run(
                        [sys.executable, '-c', source], cwd=ROOT, input=b'{}',
                        capture_output=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, b'')
                    self.assertEqual(result.stderr, 'Falha de leitura.\n'.encode('utf-8'))
            # EOF confirmado e conteúdo inválido continuam a ser erros de dados.
            for payload in (b'', b'{}'):
                with self.subTest(module=module, payload=payload):
                    result = subprocess.run(
                        [sys.executable, '-m', f'scripts.{module}'], cwd=ROOT,
                        input=payload, capture_output=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, b'')

    def test_file_modes_do_not_require_stdin(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventory.json'
            path.write_bytes(json.dumps(demo_panel.fixture_inventory()).encode('utf-8'))
            for module, args in (
                    ('hardware_summary', ['--input', str(path), '--format', 'json']),
                    ('hardware_compare', ['--previous', str(path), '--current', str(path)])):
                with self.subTest(module=module):
                    source = (f'import sys; from scripts import {module} as m; '
                              'sys.stdin = None; m.exit_cli(m.main())')
                    result = subprocess.run(
                        [sys.executable, '-c', source, *args], cwd=ROOT,
                        capture_output=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, b'')
                    self.assertIsInstance(json.loads(result.stdout), dict)

    def test_metadata_file_mode_is_byte_identical_without_stdin(self):
        payload = metadata_payload()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'envelope.json'
            path.write_bytes(payload)
            for fmt in FORMATS:
                with self.subTest(format=fmt):
                    expected = subprocess.run(
                        [sys.executable, '-m', 'scripts.metadata_report', '--format', fmt],
                        cwd=ROOT, input=payload, capture_output=True, timeout=15,
                    )
                    source = ('import sys; from scripts import metadata_report as m; '
                              'sys.stdin = None; m.exit_cli(m.main())')
                    actual = subprocess.run(
                        [sys.executable, '-c', source, '--input', str(path), '--format', fmt],
                        cwd=ROOT, capture_output=True, timeout=15,
                    )
                    self.assertEqual(expected.returncode, 0, expected.stderr)
                    self.assertTrue(expected.stdout)
                    self.assertEqual(actual.returncode, 0, actual.stderr)
                    self.assertEqual(actual.stderr, b'')
                    self.assertEqual(actual.stdout, expected.stdout)

    def test_package_verifier_reports_output_transport_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / 'demo.zip'
            package.write_bytes(demo_package.build_package())
            args = ['-m', 'scripts.package_verify', 'demo', str(package)]
            expected = subprocess.run(
                [sys.executable, *args], cwd=ROOT, capture_output=True, timeout=15,
            )
            self.assertEqual(expected.returncode, 0, expected.stderr)
            self.assertTrue(expected.stdout)
            read_fd, write_fd = os.pipe()
            os.close(read_fd)
            with os.fdopen(write_fd, 'wb', buffering=0) as output:
                self.assert_write_failure(args, b'', output)

    def test_real_process_with_no_pipe_reader(self):
        for name, args, payload in commands():
            with self.subTest(script=name):
                read_fd, write_fd = os.pipe()
                os.close(read_fd)
                with os.fdopen(write_fd, 'wb', buffering=0) as output:
                    self.assert_write_failure(args, payload, output)

    def test_real_process_with_both_streams_without_reader(self):
        for name, args, payload in commands():
            with self.subTest(script=name):
                out_read, out_write = os.pipe()
                err_read, err_write = os.pipe()
                os.close(out_read)
                os.close(err_read)
                with os.fdopen(out_write, 'wb', buffering=0) as output, \
                     os.fdopen(err_write, 'wb', buffering=0) as errors:
                    result = subprocess.run(
                        [sys.executable, *args], cwd=ROOT,
                        input=payload, stdout=output, stderr=errors, timeout=15,
                    )
                self.assertEqual(result.returncode, 1)

    def test_invalid_inventory_with_failed_diagnostic(self):
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd, 'wb', buffering=0) as errors:
            result = subprocess.run(
                [sys.executable, str(ROOT / 'scripts' / 'hardware_summary.py')],
                input=b'{}', stdout=subprocess.PIPE, stderr=errors, timeout=15,
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')

    def test_invalid_inventory_diagnostic_utf8_lf(self):
        for encoding in ('utf-8', 'utf-16', 'ascii'):
            with self.subTest(encoding=encoding):
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.hardware_summary'],
                    cwd=ROOT, input=b'{}', capture_output=True,
                    env=dict(os.environ, PYTHONIOENCODING=encoding), timeout=15,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')
                self.assertEqual(result.stderr,
                                 'Inventário inválido ou incoerente.\n'.encode('utf-8'))

    @unittest.skipUnless(os.name == 'posix', 'pipe não bloqueante POSIX')
    def test_invalid_inventory_with_full_nonblocking_stderr(self):
        reader, writer = os.pipe()
        try:
            os.set_blocking(writer, False)
            chunk = b'x' * os.fpathconf(writer, 'PC_PIPE_BUF')
            while True:
                try:
                    os.write(writer, chunk)
                except BlockingIOError:
                    break
            for flags in ([], ['-u']):
                with self.subTest(flags=flags):
                    result = subprocess.run(
                        [sys.executable, *flags, '-m', 'scripts.hardware_summary'],
                        cwd=ROOT, input=b'{}', stdout=subprocess.PIPE,
                        stderr=writer, timeout=15,
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, b'')
        finally:
            os.close(writer)
            os.close(reader)

    @unittest.skipUnless(os.name == 'posix' and Path('/dev/full').exists(),
                         'destino /dev/full indisponível neste sistema')
    def test_real_process_with_full_destination(self):
        for name, args, payload in commands():
            with self.subTest(script=name):
                with open('/dev/full', 'wb', buffering=0) as output:
                    self.assert_write_failure(args, payload, output)


if __name__ == '__main__':
    unittest.main()
