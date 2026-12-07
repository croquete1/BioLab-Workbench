from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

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
