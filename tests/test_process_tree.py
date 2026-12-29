"""F02.2: observe a real, non-cooperating descendant after leader exit."""

import ctypes
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from scripts import f01_sandbox as sandbox
from tests.fixtures import process_tree

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "process_tree.py"
SUPERVISOR = FIXTURE.with_name("supervisor_loss.py")
FIXTURE_ENV = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}


@contextmanager
def observed_tree(mode="observe"):
    with tempfile.TemporaryDirectory() as root:
        directory = Path(root)
        with subprocess.Popen(
            [sys.executable, "-I", "-S", str(SUPERVISOR), mode], cwd=directory,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, env=FIXTURE_ENV,
        ) as guard:
            try:
                deadline = time.monotonic() + 15
                while not (directory / "observed").exists():
                    if guard.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("tree not observed")
                    time.sleep(0.01)
                yield directory, guard
            finally:
                if guard.poll() is None:
                    # Preserve the guard until the supervised processes are reaped.
                    (directory / "release").touch()
                    try:
                        guard.wait(timeout=35)
                    except subprocess.TimeoutExpired:
                        guard.kill()
                        guard.wait(timeout=10)
                        raise


class ProcessTreeTests(unittest.TestCase):
    def test_identity_markers_must_be_bounded_and_canonical(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "worker.pid"
            for raw in (b"", b"0", b"1", b"-2", b"02", b"2\n", b"2147483648", b"9" * 1024):
                with self.subTest(raw=raw[:12]):
                    path.write_bytes(raw)
                    with self.assertRaises(RuntimeError):
                        process_tree.read_pid(path)
            path.write_bytes(b"2147483647")
            self.assertEqual(process_tree.read_pid(path), 2147483647)

    def test_loss_of_one_supervisor_preserves_the_other_live_tree(self):
        with ExitStack() as stack:
            first = stack.enter_context(observed_tree())
            second = stack.enter_context(observed_tree())
            for directory, guard in (first, second):
                self.assertIsNone(guard.poll())
                (directory / "release").touch(exist_ok=False)
                self.assertEqual(guard.wait(timeout=30), 0)
                self.assertEqual(guard.stdout.read(64).splitlines(), [b"empty-v1"])

    def test_failed_capture_prevents_entry_and_reaps_the_leader(self):
        with tempfile.TemporaryDirectory() as root:
            result = subprocess.run(
                [sys.executable, "-I", "-S", str(SUPERVISOR), "capture-failure"],
                cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                timeout=25, check=True, env=FIXTURE_ENV,
            )
            self.assertEqual(result.stdout.splitlines(), [b"stopped-before-entry-v1"])
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_lost_confirmation_never_returns_an_empty_tree_receipt(self):
        with observed_tree("observation-failure") as (directory, guard):
            (directory / "release").touch(exist_ok=False)
            self.assertEqual(guard.wait(timeout=30), 3)
            self.assertEqual(guard.stdout.read(64), b"")

    def test_loss_of_supervisor_and_observer_requires_the_preexisting_witness(self):
        with ExitStack() as stack:
            failed = stack.enter_context(observed_tree("witness-failure"))
            complete = stack.enter_context(observed_tree("witness"))
            for directory, guard in (failed, complete):
                for stage in ("observer-ready", "witness-ready", "supervisor-stopped"):
                    self.assertTrue((directory / stage).is_file())
                self.assertIsNone(guard.poll())
                self.assertFalse((directory / "release").exists())
                (directory / "release").touch(exist_ok=False)
                self.assertEqual(guard.wait(timeout=30), 3 if guard is failed[1] else 0)
                expected = b"" if guard is failed[1] else b"observed-pair-v1\n"
                self.assertEqual(guard.stdout.read(64), expected)

    def test_exiting_the_caller_early_still_reaps_the_known_pair_after_observer_loss(self):
        with self.assertRaisesRegex(RuntimeError, "^interromper$"):
            with observed_tree("witness") as (directory, guard):
                self.assertTrue((directory / "supervisor-stopped").is_file())
                raise RuntimeError("interromper")
        self.assertEqual(guard.returncode, 0)
        self.assertFalse(directory.exists())

    def test_deadline_reaps_the_tree_without_a_release_request(self):
        with observed_tree("timeout") as (directory, guard):
            self.assertEqual(guard.wait(timeout=30), 0)
            self.assertFalse((directory / "release").exists())
            self.assertEqual(guard.stdout.read(64).splitlines(), [b"timeout-empty-v1"])

    def test_descendant_survives_leader_then_terminates(self):
        if sys.platform == "win32":
            for close_only in (False, True):
                with self.subTest(close_only=close_only), tempfile.TemporaryDirectory() as root:
                    self.check_windows(Path(root), close_only)
        elif sys.platform == "linux":
            with tempfile.TemporaryDirectory() as root:
                subprocess.run([sys.executable, "-I", "-S", str(FIXTURE), "linux-observer"],
                               cwd=root, stdin=subprocess.DEVNULL, timeout=35, check=True, env=FIXTURE_ENV)
        else:
            self.skipTest("Windows/Linux only")
        guard = FIXTURE.with_name("echo_suite_guard.py")
        command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(guard)]
        expected = b"total=2 ativos=0" if sys.platform == "win32" else b"waitpid=ECHILD"
        with tempfile.TemporaryDirectory() as root:
            for args, code in (
                (["control"], 0), (["verify", "extra"], 64), (["verify"], 1),
                (["verify-git", "extra"], 64), (["verify-fixtures", "extra"], 64),
                (["verify-git"], 1), (["verify-fixtures"], 1),
            ):
                with self.subTest(guard=args):
                    result = subprocess.run(
                        [*command, *args], cwd=root, env=FIXTURE_ENV, stdin=subprocess.DEVNULL,
                        capture_output=True, timeout=35,
                    )
                    self.assertEqual(result.returncode, code)
                    lines = [b"F02 controlo vivo=1 " + expected] if code == 0 else []
                    self.assertEqual(result.stdout.splitlines(), lines)
            self.assertEqual(list(Path(root).iterdir()), [])
        # Exercitar no percurso obrigatório os commits e os clones locais que
        # podem deixar a manutenção do Git a correr depois da saída do líder.
        result = subprocess.run(
            [*command, "verify-git"], cwd=FIXTURE.parents[2], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=300,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2048:])
        self.assertIn(b"descobertos=5; registados=5; ignorados=0", result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], b"F02 controlo vivo=1 " + expected)
        if sys.platform == "win32":
            self.assertRegex(lines[1], rb"^F02 bateria Git total=[1-9][0-9]+ ativos=0$")
        else:
            self.assertEqual(lines[1], b"F02 bateria Git waitpid=ECHILD")

    def check_windows(self, root: Path, close_only: bool):
        from ctypes import wintypes

        job, kernel, _ = sandbox._windows_job()
        owner = None
        worker = None
        try:
            owner = subprocess.Popen([sys.executable, "-I", "-S", str(FIXTURE), "leader"],
                                     cwd=root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=FIXTURE_ENV)
            if not kernel.AssignProcessToJobObject(job, int(owner._handle)):
                raise ctypes.WinError(ctypes.get_last_error())
            owner.stdin.write(b"1")
            owner.stdin.close()
            self.assertEqual(owner.wait(timeout=10), 37)
            pid = process_tree.wait_ready(root)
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
