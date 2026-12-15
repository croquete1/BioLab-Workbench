"""Provas do produtor de envelopes; não valida a semântica dos frames."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import exchange_log_pack as ep

ROOT = Path(__file__).resolve().parents[1]


class ExchangeLogPackTests(unittest.TestCase):
    def test_exact_framing_binary_payload_and_order(self):
        descriptor = b'd\r\n'
        pairs = [(b'a\x00\xff\n', b'---\n'), (b'q', b'r')]
        expected = (b'biolab-exchange-log\t1\ndescriptor_bytes\t3\npair_count\t2\n'
                    b'd\r\nrequest_bytes\t4\nresponse_bytes\t4\na\x00\xff\n---\n'
                    b'request_bytes\t1\nresponse_bytes\t1\nqr')
        self.assertEqual(ep.pack(descriptor, pairs), expected)
        self.assertEqual(ep.pack(descriptor, pairs), expected)

    def test_limits_and_empty_blocks(self):
        frame = b'x' * ep.MAX_FRAME_BYTES
        result = ep.pack(b'd' * ep.MAX_DESCRIPTOR_BYTES, [(frame, frame)] * ep.MAX_PAIRS)
        self.assertLessEqual(len(result), ep.MAX_LOG_BYTES)
        for descriptor, pairs in ((b'', [(b'a', b'b')]),
                                  (b'x' * (ep.MAX_DESCRIPTOR_BYTES + 1), [(b'a', b'b')]),
                                  (b'd', []), (b'd', [(b'a', b'b')] * (ep.MAX_PAIRS + 1)),
                                  (b'd', [(b'', b'b')]), (b'd', [(b'a', b'')]),
                                  (b'd', [(frame + b'x', b'b')]),
                                  (b'd', [(b'a', frame + b'x')]),
                                  (b'd', [(bytearray(b'a'), b'b')])):
            with self.subTest(descriptor_size=len(descriptor), pairs=len(pairs)):
                with self.assertRaises(ValueError):
                    ep.pack(descriptor, pairs)
        with patch.object(ep, 'read_regular_file') as read:
            with self.assertRaises(ValueError):
                ep.pack_files(Path('d'), [(Path('q'), Path('r'))] * (ep.MAX_PAIRS + 1))
            read.assert_not_called()

    def test_files_append_each_pair_before_reading_next(self):
        descriptor = Path('d')
        pairs = [(Path('q1'), Path('r1')), (Path('q2'), Path('r2'))]
        events = []
        append = ep.append_pair

        def read(path, limit):
            events.append(str(path))
            return str(path).encode('ascii')

        def record(output, request, response):
            events.append('append')
            return append(output, request, response)

        expected = ep.pack(b'd', [(b'q1', b'r1'), (b'q2', b'r2')])
        with patch.object(ep, 'read_regular_file', side_effect=read):
            with patch.object(ep, 'append_pair', side_effect=record):
                self.assertEqual(ep.pack_files(descriptor, pairs), expected)
        self.assertEqual(events, ['d', 'q1', 'r1', 'append', 'q2', 'r2', 'append'])

    def test_file_producer_matches_maximum_in_memory_envelope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            descriptor, request, response = (root / name for name in ('d', 'q', 'r'))
            descriptor_bytes = b'd' * ep.MAX_DESCRIPTOR_BYTES
            frame = bytes(range(256)) * (ep.MAX_FRAME_BYTES // 256)
            descriptor.write_bytes(descriptor_bytes)
            request.write_bytes(frame)
            response.write_bytes(frame[::-1])
            paths = [(request, response)] * ep.MAX_PAIRS
            expected = ep.pack(descriptor_bytes, [(frame, frame[::-1])] * ep.MAX_PAIRS)
            self.assertEqual(ep.pack_files(descriptor, paths), expected)

    def test_demo_is_deterministic_and_does_not_read_files(self):
        with patch.object(ep, 'read_regular_file') as read:
            first = ep.demo_log()
            self.assertEqual(first, ep.demo_log())
            read.assert_not_called()
        self.assertTrue(first.startswith(ep.MAGIC))
        self.assertIn(b'pair_count\t3\n', first)
        self.assertIn(b'\x00\xff\n---\n', first)

    def test_cli_files_and_late_errors_without_partial_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            descriptor, q1, r1, q2, r2 = [root / name for name in
                                         ('descritor privado', 'q1', 'r1', 'q2', 'r2')]
            for path, content in ((descriptor, b'd'), (q1, b'a'), (r1, b'b'),
                                  (q2, b'c'), (r2, b'd')):
                path.write_bytes(content)
            command = [sys.executable, '-m', 'scripts.exchange_log_pack',
                       '--descriptor', str(descriptor), '--pair', str(q1), str(r1),
                       '--pair', str(q2), str(r2)]
            def invoke(args):
                return subprocess.run(args, cwd=ROOT, input=b'ignored',
                                      capture_output=True, timeout=15)

            result = invoke(command)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, ep.pack(b'd', [(b'a', b'b'), (b'c', b'd')]))
            self.assertEqual(result.stderr, b'')
            for invalid in (b'', b'x' * (ep.MAX_FRAME_BYTES + 1)):
                r2.write_bytes(invalid)
                result = invoke(command)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b'')
            r2.unlink()
            result = invoke(command)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(result.stdout, b'')
            self.assertNotIn(b'privado', result.stderr)
            r2.mkdir()
            result = invoke(command)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b'')

    def test_cli_demo_and_conflicting_modes(self):
        command = [sys.executable, '-m', 'scripts.exchange_log_pack']
        def invoke(args):
            return subprocess.run(command + args, cwd=ROOT, input=b'ignored',
                                  capture_output=True, timeout=15)
        result = invoke(['--demo'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, ep.demo_log())
        for args in ([], ['--descriptor', 'missing'],
                     ['--demo', '--descriptor', 'missing'],
                     ['--demo', '--pair', 'missing', 'missing']):
            result = invoke(args)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
