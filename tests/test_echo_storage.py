"""Provas de quota real. Os limites irreversíveis ficam no processo descartável."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from tests.fixtures import echo_storage as storage
from tests.fixtures.echo_limits import ObservationError, read_control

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

    def test_aggregate_capacity_is_fixed_before_the_first_delivery(self):
        self.assertEqual(storage.CAPACITY, CAPACITY)
        self.invoke("batch-check", 0)
        self.invoke("batch-fail", 24)
        self._verify_volume_controls()
        if sys.platform == "linux":
            from tests.fixtures.delivery_space import _check_mount

            line = b"74 15 0:52 / /scratch rw,nosuid,nodev,noexec - tmpfs tmpfs rw,size=2048k\n"
            volume = os.makedev(0, 52)
            _check_mount(line, volume)
            for record in (
                b"", line * 2, line.replace(b"0:52", b"0:53"),
                line.replace(b"tmpfs", b"ext4"), line.replace(b"noexec", b"exec"),
                line.replace(b" / ", b" /part "), line + line.replace(b"/scratch ", b"/scratch/shared "),
            ):
                with self.subTest(mount=record), self.assertRaises(ObservationError):
                    _check_mount(record, volume)

    def _verify_volume_controls(self):
        from tests.fixtures import ntfs_probe as probe
        from unittest.mock import patch

        # A contabilidade por utilizador não comprova o tamanho do volume.
        # Estas entradas verificam a decisão, sem consultar um disco real.
        fields = dict(total=8192, caller_total=8192, free=512, caller_free=512,
                      sectors=8, bytes_per_sector=512)
        info = probe._Information(**fields)
        self.assertEqual(probe._space(info), (32 * 1024 * 1024, CAPACITY, 4096))
        for change in (
            dict(total=65536), dict(caller_total=4096), dict(caller_free=511),
            dict(total=65536, caller_total=65536), dict(free=529, caller_free=529),
            dict(pool=1), dict(pool_unavailable=1), dict(caller_pool_unavailable=1),
            dict(sectors=0), dict(sectors=7), dict(bytes_per_sector=0),
        ):
            with self.subTest(change=change), self.assertRaises(probe.Unavailable):
                probe._space(probe._Information(**(fields | change)))
        blocked = ["", "c", "A:", "\\\\network", "..", "F:\\", "1"]
        if sys.platform == "win32":
            blocked.append(Path(os.environ["SystemRoot"]).drive[0].upper())
        with patch.object(probe, "_query") as query:
            for drive in blocked:
                with self.subTest(drive=drive), self.assertRaises(probe.Unavailable):
                    with probe.prepared(drive):
                        self.fail("unexpected drive")
            query.assert_not_called()

        # Só a recusa exata, sem escrita parcial num objeto distinto,
        # pode ser combinada com os contadores nativos de volume cheio.
        from tests.fixtures import extent_windows as files

        class Writer:
            def __init__(self, accepted, count):
                self.accepted = accepted
                self.count = count

            def WriteFile(self, handle, data, size, written, overlapped):
                probe.ctypes.cast(written, probe.ctypes.POINTER(probe.w.DWORD))[0] = self.count
                return self.accepted

        for accepted, error, count in ((False, 112, 0), (False, 5, 0), (False, 0, 0),
                                       (True, 112, 0), (False, 112, 1)):
            with (self.subTest(accepted=accepted, error=error, count=count),
                  patch.object(probe.ctypes, "set_last_error", create=True),
                  patch.object(probe.ctypes, "get_last_error", return_value=error, create=True),
                  patch.object(files, "_verify") as verify):
                kernel = Writer(accepted, count)
                if (accepted, error, count) == (False, 112, 0):
                    probe._overflow(kernel, 42, 4096)
                    verify.assert_called_once_with(kernel, 42, 0)
                else:
                    with self.assertRaises(ObservationError):
                        probe._overflow(kernel, 42, 4096)
                    verify.assert_not_called()

    def test_delayed_change_of_an_earlier_view_prevents_confirmation(self):
        buffers = [bytearray(storage.INITIAL) for _ in range(storage.MAX_SLOTS)]

        def write(index: int, data: bytes) -> None:
            buffers[index][:len(data)] = data

        def read(index: int) -> bytes:
            return bytes(buffers[index])

        with self.assertRaises(ObservationError):
            with storage.deliveries(storage.MAX_SLOTS, read, write) as batch:
                self.assertEqual(batch[0](b"first"), b"first")
                self.assertEqual(batch[-1](b"last"), b"last")
                buffers[0][-1] ^= 1
        with self.assertRaises(ObservationError):
            batch[1](b"closed")

    def test_killing_owner_releases_every_live_mapping(self):
        self.hold("hold", storage.MAX_SLOTS)

    def test_killing_owner_returns_all_aggregate_capacity(self):
        self.hold("batch-hold", 1)

    def hold(self, mode: str, expected: int) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            before = _free_in_test_volume(root)
            if before is not None:
                self.assertEqual(before, CAPACITY)
            with subprocess.Popen(
                _command(mode), cwd=root, env=_environment(), stdin=subprocess.PIPE,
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
                        self.assertEqual(len(entries), expected)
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
                print(f"F02 {mode} tmpfs bytes 2097152 -> 0 -> 2097152")
