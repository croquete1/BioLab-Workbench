"""F02.2: observe a real, non-cooperating descendant after leader exit."""

import ctypes
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from scripts import f01_sandbox as sandbox

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "process_tree.py"


class ProcessTreeTests(unittest.TestCase):
    def test_descendant_survives_leader_then_terminates(self):
        if sys.platform == "win32":
            for close_only in (False, True):
                with self.subTest(close_only=close_only), tempfile.TemporaryDirectory() as root:
                    self.check_windows(Path(root), close_only)
        elif sys.platform == "linux":
            with tempfile.TemporaryDirectory() as root:
                subprocess.run([sys.executable, "-I", "-S", str(FIXTURE), "linux-observer"],
                               cwd=root, stdin=subprocess.DEVNULL, timeout=35, check=True)
        else:
            self.skipTest("Windows/Linux only")

    def check_windows(self, root: Path, close_only: bool):
        from ctypes import wintypes

        job, kernel, _ = sandbox._windows_job()
        owner = None
        worker = None
        try:
            owner = subprocess.Popen([sys.executable, "-I", "-S", str(FIXTURE), "leader"],
                                     cwd=root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
            if not kernel.AssignProcessToJobObject(job, int(owner._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            owner.stdin.write(b"1")
            owner.stdin.close()
            self.assertEqual(owner.wait(timeout=10), 37)
            deadline = time.monotonic() + 10
            while not (root / "ready").exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue((root / "ready").exists())
            pid = int((root / "worker.pid").read_text(encoding="ascii"))
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            synchronize = 0x00100000
            worker = kernel.OpenProcess(synchronize, False, pid)
            if not worker:
                raise ctypes.WinError(ctypes.get_last_error())
            self.assertEqual(kernel.WaitForSingleObject(worker, 0), 258)
            self.assertEqual(sandbox._windows_job_active_processes(job, kernel), 1)
            if close_only:
                self.assertTrue(kernel.CloseHandle(job))
                job = None
            else:
                self.assertTrue(sandbox._wait_for_empty_windows_job(job, kernel))
                self.assertEqual(sandbox._windows_job_active_processes(job, kernel), 0)
                self.assertFalse(sandbox._wait_for_empty_windows_job(job, kernel))
            self.assertEqual(kernel.WaitForSingleObject(worker, 5000), 0)
        finally:
            if job:
                kernel.CloseHandle(job)
            if worker:
                kernel.CloseHandle(worker)
            if owner is not None:
                owner.stdin.close()
                if owner.poll() is None:
                    owner.kill()
                owner.wait(timeout=10)

    def test_nonempty_job_after_deadline_is_not_success(self):
        with patch.object(sandbox, "_windows_job_active_processes", return_value=1), \
                patch.object(sandbox.time, "monotonic", side_effect=[0, 4]):
            with self.assertRaises(sandbox.SandboxError):
                sandbox._wait_for_empty_windows_job(1, Mock())
