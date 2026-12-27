"""Provas de quota real. Os limites irreversíveis ficam no processo descartável."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from tests.fixtures import echo_storage as storage
from tests.fixtures.echo_limits import read_control

FIXTURE = Path(storage.__file__).resolve()
CAPACITY = 2 * 1024 * 1024


def _environment() -> dict[str, str]:
    return {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}


def _command(mode: str) -> list[str]:
    return [sys.executable, "-I", "-S", "-B", str(FIXTURE), mode]


def _free_in_test_volume(root: Path) -> int | None:
    if sys.platform != "linux":
        return None
    status = os.statvfs(root)
    if status.f_blocks * status.f_frsize != CAPACITY:
        return None
    return status.f_bavail * status.f_frsize


class EchoStorageTests(unittest.TestCase):
    def invoke(self, mode: str, expected: int) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            marker = root / "foreign"
            marker.mkdir()
            identity = marker.stat()
            result = subprocess.run(
                _command(mode), cwd=root, env=_environment(), stdin=subprocess.DEVNULL,
                capture_output=True, timeout=60,
            )
            self.assertEqual((result.returncode, result.stdout, result.stderr), (expected, b"", b""))
            self.assertEqual(list(root.iterdir()), [marker])
            self.assertTrue(os.path.samestat(identity, marker.stat()))
            self.assertEqual(list(marker.iterdir()), [])

    def test_fixed_capacity_denies_growth_and_single_use_survives_rejection(self):
        self.assertEqual((storage.MAX_SLOTS, storage.SIZE), (32, 65_536))
        self.invoke("check", 0)

    def test_exit_with_an_incomplete_reservation_releases_only_owned_objects(self):
        self.invoke("fail", 24)
        self.invoke("unknown", 64)

    def test_killing_owner_releases_every_live_mapping(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            before = _free_in_test_volume(root)
            if before is not None:
                self.assertEqual(before, CAPACITY)
            with subprocess.Popen(
                _command("hold"), cwd=root, env=_environment(), stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True,
            ) as child:
                try:
                    deadline = time.monotonic() + 45
                    while (proof := read_control(1, source=child.stdout)) is None:
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.01)
                    self.assertEqual(proof, b"R")
                    self.assertIsNone(child.poll())
                    entries = list(root.iterdir())
                    if sys.platform == "win32":
                        self.assertEqual(len(entries), storage.MAX_SLOTS)
                        for entry in entries:
                            self.assertRegex(entry.name, r"^extent-[0-9a-f]{32}$")
                            with self.assertRaises(PermissionError):
                                entry.read_bytes()
                    else:
                        self.assertEqual(entries, [])
                        if before is not None:
                            self.assertEqual(_free_in_test_volume(root), 0)
                finally:
                    if child.poll() is None:
                        child.kill()
                    code = child.wait(timeout=5)
                self.assertEqual(code, 1 if sys.platform == "win32" else -9)
                self.assertEqual(child.stdout.read(1), b"")
                self.assertEqual(child.stderr.read(1), b"")
            self.assertEqual(list(root.iterdir()), [])
            if before is not None:
                self.assertEqual(_free_in_test_volume(root), CAPACITY)
                print("F02 tmpfs bytes 2097152 -> 0 -> 2097152")
