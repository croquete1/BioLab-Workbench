"""Provas da publicação integral de bytes e da fronteira real do processo."""
import io
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from scripts import cli_exit

ROOT = Path(__file__).resolve().parents[1]


class CliOutputTests(unittest.TestCase):
    def test_complete_output_preserves_bytes_and_flushes(self):
        payload = 'relatório\n'.encode('utf-8')
        stream = Mock(wraps=io.BytesIO())
        with patch.object(cli_exit.sys, 'stdout', Mock(buffer=stream)):
            self.assertEqual(cli_exit.write_output(payload), 0)
        self.assertEqual(stream.getvalue(), payload)
        stream.flush.assert_called_once_with()

    def test_short_or_missing_write_never_reports_success(self):
        payload = b'abcdef'
        for count in (0, 3, None):
            with self.subTest(count=count):
                stream = Mock()
                stream.write.return_value = count
                with (patch.object(cli_exit.sys, 'stdout', Mock(buffer=stream)),
                      patch.object(cli_exit.sys, 'stderr', Mock(buffer=io.BytesIO())) as errors):
                    self.assertEqual(cli_exit.write_output(payload), 1)
                    self.assertIn(b'Falha de escrita.', errors.buffer.getvalue())
                stream.write.assert_called_once_with(payload)
                stream.flush.assert_not_called()

    def test_invalid_count_equal_to_length_is_not_success(self):
        for payload, count in ((b'', False), (b'', 0.0), (b'x', True),
                               (b'x', 1.0), (b'abc', 3.0)):
            with self.subTest(payload=payload, count=count):
                stream = Mock()
                stream.write.return_value = count
                errors = io.BytesIO()
                with (patch.object(cli_exit.sys, 'stdout', Mock(buffer=stream)),
                      patch.object(cli_exit.sys, 'stderr', Mock(buffer=errors))):
                    self.assertEqual(cli_exit.write_output(payload), 1)
                self.assertIn(b'Falha de escrita.', errors.getvalue())
                stream.write.assert_called_once_with(payload)
                stream.flush.assert_not_called()

    def test_invalid_diagnostic_count_is_transport_failure(self):
        for binary in (False, True):
            with self.subTest(binary=binary):
                stream = Mock() if binary else Mock(spec=io.StringIO)
                stream.write.return_value = 4.0
                errors = Mock(buffer=stream) if binary else stream
                with patch.object(cli_exit.sys, 'stderr', errors):
                    self.assertEqual(cli_exit.report_error('abc', 2), 1)
                stream.write.assert_called_once_with(b'abc\n' if binary else 'abc\n')
                stream.flush.assert_not_called()

    def test_write_and_flush_errors(self):
        for operation in ('write', 'flush'):
            with self.subTest(operation=operation):
                stream = Mock()
                stream.write.return_value = 3
                getattr(stream, operation).side_effect = OSError('fixture')
                with (patch.object(cli_exit.sys, 'stdout', Mock(buffer=stream)),
                      patch.object(cli_exit.sys, 'stderr', Mock(buffer=io.BytesIO()))):
                    self.assertEqual(cli_exit.write_output(b'abc'), 1)

    def test_inventory_uses_the_same_publication_contract(self):
        stream = Mock()
        stream.write.return_value = None
        with (patch.object(cli_exit.sys, 'stdout', Mock(buffer=stream)),
              patch.object(cli_exit.sys, 'stderr', Mock(buffer=io.BytesIO()))):
            self.assertEqual(cli_exit.write_inventory_json({'fixture': True}), 1)

    def test_diagnostic_complete_utf8_lf(self):
        stream = Mock(wraps=io.BytesIO())
        with patch.object(cli_exit.sys, 'stderr', Mock(buffer=stream)):
            self.assertEqual(cli_exit.report_error('Inválido.', 2), 2)
        self.assertEqual(stream.getvalue(), 'Inválido.\n'.encode('utf-8'))
        stream.flush.assert_called_once_with()

    def test_diagnostic_short_write_and_flush_failure(self):
        for count, operation in ((0, None), (1, None), (None, None),
                                 (None, 'write'), (4, 'flush')):
            with self.subTest(count=count, operation=operation):
                stream = Mock()
                stream.write.return_value = count
                if operation:
                    getattr(stream, operation).side_effect = OSError('fixture')
                with patch.object(cli_exit.sys, 'stderr', Mock(buffer=stream)):
                    self.assertEqual(cli_exit.report_error('abc', 2), 1)
                stream.write.assert_called_once_with(b'abc\n')
                if operation == 'flush':
                    stream.flush.assert_called_once_with()
                else:
                    stream.flush.assert_not_called()

    def test_diagnostic_text_only_stream_preserves_library_contract(self):
        errors = io.StringIO()
        with patch.object(cli_exit.sys, 'stderr', errors):
            self.assertEqual(cli_exit.report_error('Inválido.', 2), 2)
        self.assertEqual(errors.getvalue(), 'Inválido.\n')

    def test_diagnostic_text_only_stream_failure_and_absence(self):
        for count, operation in ((0, None), (1, None), (None, None),
                                 (4, 'flush'), (None, 'write')):
            with self.subTest(count=count, operation=operation):
                stream = Mock(spec=io.StringIO)
                stream.write.return_value = count
                if operation:
                    getattr(stream, operation).side_effect = OSError('fixture')
                with patch.object(cli_exit.sys, 'stderr', stream):
                    self.assertEqual(cli_exit.report_error('abc', 2), 1)
                stream.write.assert_called_once_with('abc\n')
        with patch.object(cli_exit.sys, 'stderr', None):
            self.assertEqual(cli_exit.report_error('abc', 2), 1)

    @unittest.skipUnless(os.name == 'posix', 'pipe não bloqueante POSIX')
    def test_real_demo_zip_rejects_short_unbuffered_write(self):
        reader, writer = os.pipe()
        try:
            os.set_blocking(writer, False)
            # Encher o pipe sem leitor concorrente. Libertar apenas PIPE_BUF
            # bytes para forçar uma escrita curta do ZIP de demonstração.
            chunk = b'x' * os.fpathconf(writer, 'PC_PIPE_BUF')
            while True:
                try:
                    os.write(writer, chunk)
                except BlockingIOError:
                    break
            self.assertEqual(os.read(reader, len(chunk)), chunk)
            result = subprocess.run(
                [sys.executable, '-u', '-m', 'scripts.demo_package'],
                cwd=ROOT, stdout=writer, stderr=subprocess.PIPE, timeout=15,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(b'Falha de escrita.', result.stderr)
        finally:
            os.close(writer)
            os.close(reader)


if __name__ == '__main__':
    unittest.main()
