"""Provas do produtor de envelopes; não valida a semântica dos frames."""
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import exchange_log_pack as ep, local_input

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

    def test_scratch_reader_boundaries_and_original_buffer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'frame'
            buffer = bytearray(5)
            for payload in (b'', b'abcd', b'abcde', b'abcdef', b'z'):
                path.write_bytes(payload)
                view = local_input.read_regular_file_into(path, buffer)
                self.assertIs(view.obj, buffer)
                self.assertEqual(bytes(view), payload[:5])
            with self.assertRaises(ValueError):
                local_input.read_regular_file_into(path, bytearray())
            with self.assertRaises(ValueError):
                local_input.read_regular_file_into(Path(directory), buffer)

    def test_scratch_reader_requires_eof_and_rejects_bad_counts(self):
        path = MagicMock()
        path.stat.return_value.st_mode = stat.S_IFREG
        stream = path.open.return_value.__enter__.return_value
        with patch.object(local_input.os, 'fstat', return_value=path.stat.return_value):
            def fragment(window):
                if stream.readinto.call_count == 1:
                    window[:2] = b'ab'
                    return 2
                return 0

            stream.readinto.side_effect = fragment
            self.assertEqual(bytes(local_input.read_regular_file_into(path, bytearray(5))), b'ab')
            self.assertEqual(stream.readinto.call_count, 2)
            for failure in (None, -1, True, 4, OSError('fixture')):
                stream.readinto.reset_mock()

                def broken(window):
                    if stream.readinto.call_count == 1:
                        window[:2] = b'ab'
                        return 2
                    if isinstance(failure, Exception):
                        raise failure
                    return failure

                stream.readinto.side_effect = broken
                with self.subTest(failure=failure), self.assertRaises(OSError):
                    local_input.read_regular_file_into(path, bytearray(5))
                self.assertEqual(stream.readinto.call_count, 2)

    def test_large_mixed_pairs_reuse_two_buffers_and_reject_late_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            descriptor, large, short, last = (root / name for name in ('d', 'big', 'small', 'last'))
            frame = bytes(range(256)) * (ep.MAX_FRAME_BYTES // 256)
            descriptor.write_bytes(b'd')
            large.write_bytes(frame)
            short.write_bytes(b'\x00\xff')
            last.write_bytes(b'last')
            pairs = [(large, short)] + [(short, large)] * 6 + [(large, last)]
            expected = ep.pack(b'd', [(frame, b'\x00\xff')]
                               + [(b'\x00\xff', frame)] * 6 + [(frame, b'last')])
            with patch.object(ep, 'read_regular_file_into',
                              wraps=local_input.read_regular_file_into) as read:
                self.assertEqual(ep.pack_files(descriptor, pairs), expected)
                buffers = [call.args[1] for call in read.call_args_list]
                self.assertEqual(len(buffers), 14)
                self.assertIsNot(buffers[0], buffers[1])
                for index, buffer in enumerate(buffers):
                    self.assertIs(buffer, buffers[index % 2])

            command = [sys.executable, '-m', 'scripts.exchange_log_pack',
                       '--descriptor', str(descriptor)]
            for left, right in pairs:
                command.extend(['--pair', str(left), str(right)])
            for payload, code in ((b'last', 0), (b'', 2),
                                  (frame + b'x', 2), (None, 1)):
                if payload is None:
                    last.unlink()
                else:
                    last.write_bytes(payload)
                result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, expected if code == 0 else b'')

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


    def test_explicit_output_preserves_frames_and_rejects_late_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            descriptor, request, response, target = (root / name for name in ('d', 'q', 'r', 'log'))
            originals = {descriptor: b'd', request: b'q\x00\xff', response: b'r\n'}
            for path, data in originals.items():
                path.write_bytes(data)
            for prefix in ([str(ROOT / 'scripts' / 'exchange_log_pack.py')],
                           ['-m', 'scripts.exchange_log_pack']):
                command = [sys.executable, *prefix, '--descriptor', str(descriptor),
                           '--pair', str(request), str(response)]
                def run(*extra):
                    return subprocess.run(command + list(extra), cwd=ROOT,
                                          capture_output=True, timeout=15)
                legacy = run()
                self.assertEqual(legacy.returncode, 0, legacy.stderr)
                result = run('--output', str(target))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                self.assertEqual(target.read_bytes(), legacy.stdout)
                for path, expected in {**originals, target: legacy.stdout}.items():
                    self.assertEqual(run('--output', str(path)).returncode, 1)
                    self.assertEqual(path.read_bytes(), expected)
                target.unlink()
                response.write_bytes(b'')
                self.assertEqual(run('--output', str(target)).returncode, 2)
                self.assertEqual(set(root.iterdir()), set(originals))
                response.write_bytes(originals[response])


if __name__ == '__main__':
    unittest.main()
