import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from scripts import probe_capture


class ProbeCaptureTests(unittest.TestCase):
    def invoke(self, code, limit=64, timeout=10):
        return probe_capture.capture_probe(
            [sys.executable, '-I', '-c', code],
            cwd=Path(sys.executable).parent, timeout=timeout, max_bytes=limit,
        )

    def test_exact_limit_and_empty_output(self):
        self.assertEqual(self.invoke("import sys; sys.stdout.buffer.write(b'x'*64)"),
                         b'x' * 64)
        self.assertEqual(self.invoke("pass"), b'')

    def test_fragmented_capture_and_missing_eof(self):
        class Fragmented(io.BytesIO):
            def __init__(self, fragments):
                super().__init__()
                self.fragments = iter(fragments)

            def readinto(self, buffer):
                chunk = next(self.fragments)
                if chunk is None:
                    return None
                buffer[:len(chunk)] = chunk
                return len(chunk)

        for fragments in ((b'ab', b'c', b''), (b'ab', b'c', None)):
            with self.subTest(fragments=fragments):
                process = Mock()
                process.stdout = Fragmented(fragments)
                process.poll.return_value = 0
                process.wait.return_value = 0
                with patch.object(probe_capture.subprocess, 'Popen', return_value=process):
                    if fragments[-1] is None:
                        with self.assertRaises(OSError):
                            self.invoke("pass")
                        process.wait.assert_not_called()
                    else:
                        self.assertEqual(self.invoke("pass"), b'abc')
                        process.wait.assert_called_once()
                self.assertTrue(process.stdout.closed)

    def test_multiblock_exact_limit_and_excess(self):
        size = 2 * 65536 + 17
        code = ("import sys; sys.stdout.buffer.write("
                "b'a'*65536 + b'b'*65536 + b'c'*17)")
        self.assertEqual(self.invoke(code, limit=size),
                         b'a' * 65536 + b'b' * 65536 + b'c' * 17)
        with self.assertRaises(ValueError):
            self.invoke(code, limit=size - 1)

    def test_discard_stderr_and_close_stdin(self):
        self.assertEqual(self.invoke(
            "import sys; assert sys.stdin.buffer.read() == b''; "
            "sys.stderr.buffer.write(b'e'*200000); sys.stdout.buffer.write(b'ok')"),
            b'ok')

    def test_nonzero_exit_not_success(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke("import sys; sys.stdout.write('ok'); sys.exit(7)")

    def test_excess_output_rejected(self):
        with self.assertRaises(ValueError):
            self.invoke("import sys; sys.stdout.buffer.write(b'x'*1000000)")

    def test_timeout_reaps_direct_child(self):
        processes = []
        original = subprocess.Popen

        def start(*args, **kwargs):
            process = original(*args, **kwargs)
            processes.append(process)
            return process

        with patch.object(probe_capture.subprocess, 'Popen', side_effect=start):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.invoke("import time; time.sleep(20)", timeout=0.25)
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].poll())

    def test_output_limit_reaps_direct_child(self):
        processes = []
        original = subprocess.Popen

        def start(*args, **kwargs):
            process = original(*args, **kwargs)
            processes.append(process)
            return process

        with patch.object(probe_capture.subprocess, 'Popen', side_effect=start):
            with self.assertRaises(ValueError):
                self.invoke("import sys,time; sys.stdout.buffer.write(b'x'*65); "
                            "sys.stdout.buffer.flush(); time.sleep(20)")
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].poll())

    def test_invalid_limits_rejected_before_starting_process(self):
        cases = ((True, 1), (0, 1), (-1, 1), (1.5, 1), ('64', 1),
                 (64, True), (64, 0), (64, -1), (64, float('nan')),
                 (64, float('inf')), (64, float('-inf')),
                 (64, '10'), (64, 10 ** 400))
        for max_bytes, timeout in cases:
            with self.subTest(max_bytes=max_bytes, timeout=timeout), \
                 patch.object(probe_capture.subprocess, 'Popen') as start:
                with self.assertRaises(ValueError):
                    self.invoke("pass", limit=max_bytes, timeout=timeout)
                start.assert_not_called()

    def test_deadline_includes_startup_and_rejects_late_results(self):
        # Relógio determinístico e leitor síncrono: sem sleeps nem corridas de CI.
        # Instantes: início, antes de Popen, antes de iniciar o leitor,
        # antes da fila, após a fila, antes e após a espera do processo.
        for ticks, wait_expected, late in (
                ([0, 0.1, 2], False, True),
                ([0, 0.1, 0.2, 0.3, 1.1], False, True),
                ([0, 0.1, 0.2, 0.3, 0.4, 0.5, 1.1], True, True),
                ([0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6], True, False)):
            with self.subTest(ticks=ticks):
                process = Mock()
                process.stdout = io.BytesIO(b'ok')
                process.poll.return_value = 0
                process.wait.return_value = 0

                def synchronous_reader(*, target, daemon):
                    reader = Mock()
                    reader.start.side_effect = target
                    return reader

                with patch.object(probe_capture.subprocess, 'Popen', return_value=process), \
                     patch.object(probe_capture.threading, 'Thread', side_effect=synchronous_reader), \
                     patch.object(probe_capture.time, 'monotonic', side_effect=ticks):
                    if late:
                        with self.assertRaises(subprocess.TimeoutExpired):
                            self.invoke("pass", timeout=1)
                    else:
                        self.assertEqual(self.invoke("pass", timeout=1), b'ok')
                self.assertEqual(process.wait.called, wait_expected)
                self.assertTrue(process.stdout.closed)

    def test_reader_preparation_failure_never_starts_process(self):
        with patch.object(probe_capture.threading, 'Thread', side_effect=RuntimeError), \
             patch.object(probe_capture.subprocess, 'Popen') as start:
            with self.assertRaises(OSError) as error:
                self.invoke("pass")
            self.assertIsInstance(error.exception.__cause__, RuntimeError)
            start.assert_not_called()

    def test_reader_start_failure_reaps_child_and_closes_pipe(self):
        process = Mock()
        process.stdout = io.BytesIO()
        process.poll.return_value = None
        reader = Mock()
        reader.start.side_effect = RuntimeError('fixture de falha de thread')
        with patch.object(probe_capture.threading, 'Thread', return_value=reader), \
             patch.object(probe_capture.subprocess, 'Popen', return_value=process):
            with self.assertRaises(OSError):
                self.invoke("pass")
        process.kill.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=2)
        reader.join.assert_not_called()
        self.assertTrue(process.stdout.closed)
