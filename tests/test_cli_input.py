"""Provas de EOF, fronteiras e falhas de transporte na leitura de metadados."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

from scripts import demo_panel, local_input

ROOT = Path(__file__).resolve().parents[1]


class CliInputTests(unittest.TestCase):
    def test_exact_limit_and_excess(self):
        for limit in (0, 3, 16383, 16384, 16385, 65536, 65537, 2 * 1024 * 1024):
            for size in (0, limit, limit + 1, limit + 2):
                with self.subTest(limit=limit, size=size):
                    stream = io.BytesIO(b'x' * size)
                    expected = min(size, limit + 1)
                    self.assertEqual(local_input.read_bounded(stream, limit), b'x' * expected)
                    self.assertEqual(stream.tell(), expected)

    def test_buffer_growth_preserves_fragmented_bytes_and_limit(self):
        payload = bytes(range(256)) * 400
        for limit in (len(payload) - 1, len(payload), len(payload) + 1):
            with self.subTest(limit=limit):
                stream = io.BytesIO(payload)
                windows = []

                def fragment(buffer):
                    windows.append(len(buffer))
                    # Encher o primeiro buffer, depois devolver fragmentos.
                    return stream.readinto(buffer if len(windows) == 1 else buffer[:997])

                result = local_input.read_bounded(Mock(readinto=fragment), limit)
                self.assertIs(type(result), bytes)
                self.assertEqual(result, payload[:limit + 1])
                self.assertEqual(stream.tell(), min(len(payload), limit + 1))
                self.assertEqual(windows[:2], [16384, 65536])
                self.assertTrue(all(0 < size <= 65536 for size in windows))

    def test_failure_after_buffer_growth_does_not_return_prefix(self):
        for failure in (None, OSError('fixture'), -1, True):
            with self.subTest(failure=failure):
                windows = []

                def fragment(buffer):
                    windows.append(len(buffer))
                    if len(windows) == 1:
                        buffer[:] = b'x' * len(buffer)
                        return len(buffer)
                    if isinstance(failure, Exception):
                        raise failure
                    return failure

                with self.assertRaises(OSError):
                    local_input.read_bounded(Mock(readinto=fragment), 131072)
                self.assertEqual(windows, [16384, 65536])

    def test_fragmented_input_requires_eof(self):
        stream = Mock()

        def fragment(buffer):
            chunk = next(chunks)
            buffer[:len(chunk)] = chunk
            return len(chunk)

        chunks = iter((b'ab', b'c', b''))
        stream.readinto.side_effect = fragment
        self.assertEqual(local_input.read_bounded(stream, 10), b'abc')
        self.assertEqual(stream.readinto.call_count, 3)

    def test_temporary_no_progress_and_errors_after_prefix(self):
        for failure in (None, OSError('fixture'), BlockingIOError('fixture')):
            with self.subTest(failure=failure):
                stream = Mock()

                def fragment(buffer):
                    if stream.readinto.call_count == 1:
                        buffer[:3] = b'abc'
                        return 3
                    if isinstance(failure, Exception):
                        raise failure
                    return failure

                stream.readinto.side_effect = fragment
                with self.assertRaises(OSError):
                    local_input.read_bounded(stream, 10)
                self.assertEqual(stream.readinto.call_count, 2)

    def test_invalid_read_counts_never_accept_a_prefix(self):
        for count in (False, True, 0.0, 1.0, -1, 5, '0', object()):
            with self.subTest(count=count):
                stream = Mock()

                def fragment(buffer):
                    if stream.readinto.call_count == 1:
                        buffer[:3] = b'abc'
                        return 3
                    # A janela final tem apenas dois bytes (limite + 1).
                    if stream.readinto.call_count == 2:
                        return count
                    # Uma regressão não deve bloquear indefinidamente o teste.
                    return 0

                stream.readinto.side_effect = fragment
                with self.assertRaises(OSError):
                    local_input.read_bounded(stream, 4)
                self.assertEqual(stream.readinto.call_count, 2)

    def test_invalid_read_limits_are_rejected_without_transport(self):
        for limit in (-1, True, 1.0, None):
            with self.subTest(limit=limit):
                stream = Mock()
                with self.assertRaises(ValueError):
                    local_input.read_bounded(stream, limit)
                stream.readinto.assert_not_called()

    @unittest.skipUnless(os.name == 'posix', 'pipe não bloqueante POSIX')
    def test_real_consumers_require_eof_even_after_valid_document(self):
        inventory = demo_panel.fixture_inventory()
        comparison = demo_panel.fixture_comparison()
        references = demo_panel.fixture_references()
        references['references'] = [
            {'identifier': entry['identifier'], 'sha256': entry['current_sha256']}
            for entry in comparison['entries'] if entry['current_sha256'] is not None
        ]
        references['reference_count'] = len(references['references'])
        cases = (
            ('scripts.hardware_summary', inventory),
            ('scripts.hardware_compare', {
                'schema_version': 1, 'previous': inventory, 'current': inventory,
            }),
            ('scripts.metadata_report', {
                'schema_version': 1, 'inventory': inventory,
                'references': references, 'comparison': comparison,
            }),
        )
        for module, data in cases:
            with self.subTest(module=module):
                payload = json.dumps(data).encode('utf-8')
                command = [sys.executable, '-m', module]
                # Confirmar que os mesmos bytes são válidos com EOF real.
                valid = subprocess.run(command, input=payload, cwd=ROOT,
                                       capture_output=True, timeout=15)
                self.assertEqual(valid.returncode, 0, valid.stderr)
                self.assertTrue(valid.stdout)
                reader, writer = os.pipe()
                try:
                    os.set_blocking(reader, False)
                    self.assertEqual(os.write(writer, payload), len(payload))
                    # Manter escritor aberto: não há EOF, mesmo com JSON completo.
                    failed = subprocess.run(command, stdin=reader, cwd=ROOT,
                                            capture_output=True, timeout=15)
                    self.assertEqual(failed.returncode, 1, failed.stderr)
                    self.assertEqual(failed.stdout, b'')
                    self.assertIn(b'Falha de leitura.', failed.stderr)
                finally:
                    os.close(writer)
                    os.close(reader)


if __name__ == '__main__':
    unittest.main()
