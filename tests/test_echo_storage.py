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
    def _verify_windows_reservation(self):
        from unittest.mock import Mock
        from tests.fixtures import echo_loss, extent_windows as files

        # No mesmo objeto, a reserva não pode aumentar o comprimento lógico.
        for allocated, length, accepted in ((65536, 0, True), (61440, 0, False),
                                            (69632, 0, False), (65536, 65536, False)):
            kernel = Mock()

            def reserve(handle, kind, size, count):
                self.assertEqual((handle, kind, size._obj.value, count), (42, 5, 65536, 8))
                return True

            def inspect(handle, kind, data, count):
                if kind == files.FILE_STANDARD_INFO:
                    data._obj.allocation = allocated
                    data._obj.length = length
                    data._obj.links = 1
                return True

            kernel.SetFileInformationByHandle.side_effect = reserve
            kernel.GetFileInformationByHandleEx.side_effect = inspect
            if accepted:
                files._preallocate(kernel, 42, storage.SIZE)
            else:
                try:
                    files._preallocate(kernel, 42, storage.SIZE)
                except ObservationError as error:
                    self.assertEqual(echo_loss._failure_code(error), 60)
                else:
                    self.fail("unexpected allocation")
            kernel.SetFileInformationByHandle.assert_called_once()
            kernel.WriteFile.assert_not_called()

        kernel = Mock()
        kernel.WriteFile.return_value = True
        try:
            files._initialize(kernel, 42, 1)
        except ObservationError as error:
            self.assertEqual(echo_loss._failure_code(error), 61)
        else:
            self.fail("short write accepted")
        kernel.WriteFile.assert_called_once()
        kernel.FlushFileBuffers.assert_not_called()

    def test_ntfs_counter_loss_after_start_is_a_failed_proof(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        from tests.fixtures import extent_windows as files, ntfs_probe as probe

        self._verify_windows_reservation()
        candidate = probe._Candidate(Path("fixture"), "native", 32 * 1024 * 1024, 4096, (42, 71))
        for stage in ("initial", "running", "final", "closed", "success"):
            kernel = Mock()
            kernel.CreateFileW.return_value = 123
            error = probe.Unavailable("counters unavailable")

            def check(*, expected_free):
                self.assertEqual(expected_free, CAPACITY)
                phase = "closed" if closed.called else ("final" if started else "initial")
                if phase == stage:
                    raise error

            started = False
            with (self.subTest(stage=stage),
                  patch.object(probe, "_candidate", return_value=nullcontext(candidate)),
                  patch.object(probe.os, "listdir", return_value=[]),
                  patch.object(files, "_api", return_value=kernel),
                  patch.object(probe.os, "get_handle_inheritable", create=True, return_value=False),
                  patch.object(files, "_verify"), patch.object(files, "_closed") as closed,
                  patch.object(probe.Volume, "check", side_effect=check) as observe):
                try:
                    with probe.prepared("X"):
                        started = True
                        if stage == "running":
                            raise error
                except ObservationError as failure:
                    self.assertNotEqual(stage, "success")
                    self.assertEqual(isinstance(failure, probe.Unavailable), stage == "initial")
                else:
                    self.assertEqual(stage, "success")
                self.assertEqual(started, stage != "initial")
                kernel.CloseHandle.assert_called_once_with(123)
                closed.assert_called_once()
                self.assertEqual(observe.call_count, {
                    "initial": 1, "running": 1, "final": 2, "closed": 3, "success": 3,
                }[stage])

    def test_ntfs_held_requires_one_released_extent_on_the_original_volume(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space, ntfs_probe as probe, volume_windows

        root = Path("fixture")
        total = 32 * 1024 * 1024
        volume = probe.Volume(root, "\\\\?\\Volume{test}\\", total, 4096, 12, (42, 71))
        directory = volume_windows.Directory("test", 42, 71)
        layout = directory._replace(index=72)
        for free, current, serial, valid in (
                (storage.SIZE, layout, 42, True), (0, layout, 42, False),
                (storage.SIZE - 4096, layout, 42, False), (2 * storage.SIZE, layout, 42, False),
                (storage.SIZE, layout._replace(guid="other"), 42, False),
                (storage.SIZE, layout._replace(serial=43), 42, False),
                (storage.SIZE, layout, 43, False)):
            slots = frozenset((serial, i) for i in range(1, storage.MAX_SLOTS))
            site = space.Site(root, root / "shared", root / "other", volume, (1, 1), lambda: None)
            site.occupied = space.Occupancy(slots, (serial, storage.MAX_SLOTS))
            with (self.subTest(free=free, current=current, serial=serial),
                  patch.object(volume_windows, "directory", return_value=nullcontext(directory)),
                  patch.object(volume_windows, "layout", return_value=nullcontext(current)),
                  patch.object(space, "_measure", return_value=space.Occupancy(slots, None)),
                  patch.object(space, "_compete"), patch.object(probe, "_overflow") as overflow,
                  patch.object(probe, "_query", return_value=(total, free, 4096)) as query):
                with nullcontext() if valid else self.assertRaises(ObservationError):
                    site.held()
                if valid:
                    query.assert_called_once_with(volume.native)
                overflow.assert_not_called()

        with (patch.object(volume_windows, "directory", return_value=nullcontext(directory)),
              patch.object(volume_windows, "layout", return_value=nullcontext(layout)),
              patch.object(space.os, "listdir", side_effect=[["slots", "delivery"], [], []]),
              patch.object(probe, "_query", return_value=(total, storage.SIZE, 4096)),
              patch.object(space, "_compete") as compete, self.assertRaises(ObservationError)):
            site.empty()
        compete.assert_not_called()

    def test_ntfs_preparation_rejects_all_ordinary_aliases_without_writing(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        from tests.fixtures import extent_windows, ntfs_probe as probe, volume_windows

        def mount(drive, buffer, length):
            buffer.value = "\\\\?\\Volume{fixture}\\"
            return True

        kernel = Mock()
        kernel.GetDriveTypeW.return_value = probe.DRIVE_FIXED
        kernel.GetVolumeNameForVolumeMountPointW.side_effect = mount
        root = volume_windows.Directory("fixture", 123, 1)
        site = root._replace(index=2)
        other = volume_windows.Directory("ordinary", 456, 3)
        paths = (Path.cwd(),) * 5
        for alias in (None, *range(len(paths))):
            dirs = [root, site, *(site if i == alias else other for i in range(len(paths)))]
            if alias is None:
                dirs.append(site)
            with (self.subTest(alias=alias), patch.object(probe, "_drive", return_value=Path.cwd()),
                  patch.object(probe, "_ordinary", return_value=paths),
                  patch.object(extent_windows, "_api", return_value=kernel),
                  patch.object(volume_windows, "directory", side_effect=[nullcontext(d) for d in dirs]),
                  patch.object(probe.os, "listdir", return_value=[]),
                  patch.object(probe, "_query", return_value=(32 * 1024 * 1024, CAPACITY, 4096)) as query):
                if alias is None:
                    probe.check_preparation("X")
                    query.assert_called_once()
                else:
                    with self.assertRaises(probe.Unavailable) as blocked:
                        probe.check_preparation("X")
                    self.assertEqual(blocked.exception.stage, "separação das unidades de uso corrente")
                    query.assert_not_called()
                kernel.CreateFileW.assert_not_called()

        for failure in (PermissionError("private"), nullcontext(site._replace(index=99))):
            opened = [nullcontext(item) for item in (root, site, *([other] * len(paths)))]
            with (patch.object(probe, "_drive", return_value=Path.cwd()),
                  patch.object(probe, "_ordinary", return_value=paths),
                  patch.object(extent_windows, "_api", return_value=kernel),
                  patch.object(volume_windows, "directory", side_effect=[*opened, failure]) as directory,
                  patch.object(probe.os, "listdir", return_value=[]),
                  patch.object(probe, "_query", return_value=(32 * 1024 * 1024, CAPACITY, 4096)),
                  self.assertRaises(probe.Unavailable) as blocked):
                probe.check_preparation("X")
            self.assertEqual(blocked.exception.stage, "permissões de criação na pasta de ensaio")
            directory.assert_called_with(Path.cwd() / probe.ROOT, check_creation=True)
            kernel.CreateFileW.assert_not_called()

    def test_ntfs_preflight_never_runs_the_proof(self):
        from io import StringIO
        from types import SimpleNamespace
        from unittest.mock import patch
        from scripts import verify_local_delivery as delivery

        flags = SimpleNamespace(isolated=True, no_site=True)
        for args, code in (([], 64), (["x"], 64), (["X:"], 64), (["X", "Y"], 64),
                           (["X"], 3), (["X"], 0)):
            runtime = SimpleNamespace(flags=flags, dont_write_bytecode=True, platform="win32",
                                      argv=["verify", "--check-ntfs", *args], stdout=StringIO())
            error = delivery.Unavailable("private-path") if code == 3 else None
            with (self.subTest(args=args, code=code), patch.object(delivery, "sys", runtime),
                  patch.object(delivery, "ROOT", Path.cwd().resolve()),
                  patch.object(delivery, "check_preparation", side_effect=error) as check,
                  patch.object(delivery, "report_error", return_value=3) as report,
                  patch.object(delivery, "prepared") as proof,
                  patch.object(delivery, "build_producers") as build):
                self.assertEqual(delivery.main(), code)
                self.assertEqual(check.call_count, int(code != 64))
                proof.assert_not_called()
                build.assert_not_called()
                if code == 3:
                    report.assert_called_once_with("BLOCKED_ENVIRONMENT · NTFS · unidade", 3)
                if code == 0:
                    self.assertIn("ensaio físico não executado", runtime.stdout.getvalue())
                else:
                    self.assertEqual(runtime.stdout.getvalue(), "")

    def test_ntfs_area_checks_external_parent_before_creation_and_cleanup(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space, ntfs_probe as probe, volume_windows

        original = volume_windows.Directory("fixture", 123, 1)
        runtime = SimpleNamespace(platform="win32", exception=sys.exception)
        for stage in ("before", "after", "stable"):
            for changed in (original._replace(guid="other"), original._replace(serial=456),
                            original._replace(index=2)):
                with self.subTest(stage=stage, changed=changed), tempfile.TemporaryDirectory() as parent:
                    folder = Path(parent).resolve()
                    volume = probe.Volume(folder, "\\\\?\\Volume{fixture}\\", 32 * 1024 * 1024,
                                          4096, 123, (123, 1))
                    current = changed if stage == "before" else original

                    def directory(path):
                        self.assertEqual(path, folder)
                        return nullcontext(current)

                    with (patch.object(space, "sys", runtime), patch.object(space.Site, "empty"),
                          patch.object(volume_windows, "directory", side_effect=directory),
                          nullcontext() if stage == "stable" else self.assertRaises(ObservationError),
                          space.area(tmpfs=False, volume=volume)):
                        self.assertNotEqual(stage, "before")
                        if stage == "after":
                            current = changed
                    if stage == "after":
                        for root in (folder / "shared", folder / "contender" / "shared"):
                            self.assertEqual(set(os.listdir(root)), {"slots", "delivery"})
                    else:
                        self.assertEqual(os.listdir(folder), [])

    def test_storage_observations_require_original_trees(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space

        runtime = SimpleNamespace(platform="win32", exception=sys.exception)
        slots = frozenset((7, i) for i in range(1, storage.MAX_SLOTS))
        full = space.Occupancy(slots, (7, storage.MAX_SLOTS))
        with (patch.object(space, "sys", runtime), patch.object(space, "_compete") as compete,
              patch.object(space, "_measure") as measure, space.area(tmpfs=False) as site):
            for observe in (site.empty, site.full, site.held):
                measure.return_value = space.Occupancy(slots, None) if observe == site.held else full
                for tree in (site.storage, site.contender):
                    for name in ("slots", "delivery"):
                        path = tree / name
                        saved = tree / "original"
                        for during in (False, True):
                            def replace(*args, **kwargs):
                                path.rename(saved)
                                path.mkdir()

                            with self.subTest(method=observe.__name__, tree=tree, name=name, during=during):
                                site.occupied = full if observe == site.held else None
                                compete.reset_mock()
                                compete.side_effect = replace if during else None
                                if not during:
                                    replace()
                                try:
                                    with self.assertRaises(ObservationError):
                                        observe()
                                    self.assertEqual(compete.call_count, int(during))
                                    if observe == site.full:
                                        self.assertIsNone(site.occupied)
                                finally:
                                    if saved.exists():
                                        path.rmdir()
                                        saved.rename(path)
            compete.side_effect = None
            site.empty()

    def test_tmpfs_observations_preserve_external_tree(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space

        runtime = SimpleNamespace(platform="linux", exception=sys.exception)
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent).resolve()
            shared = root / "shared"
            shared.mkdir()
            for name in ("slots", "delivery"):
                (shared / name).mkdir()
            with (patch.object(space, "sys", runtime), patch.object(space, "TMPFS", root),
                  patch.object(space, "_tmpfs") as read, space.area(tmpfs=True) as site):
                for observe in (site.empty, site.full, site.held):
                    observe()
                    read.reset_mock()
                    path = shared / "slots"
                    saved = root / "original"
                    path.rename(saved)
                    path.mkdir()
                    with self.assertRaises(ObservationError):
                        observe()
                    read.assert_not_called()
                    path.rmdir()
                    saved.rename(path)
            self.assertEqual(set(os.listdir(shared)), {"slots", "delivery"})

    def test_queue_cleanup_preserves_children_under_replaced_storage(self):
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space

        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent).resolve()
            folder = root / "queue"
            folder.mkdir()
            original = root / "original"
            with (patch.object(space.tempfile, "mkdtemp", return_value=str(folder)),
                  patch.object(space.Site, "empty"), self.assertRaises(ObservationError),
                  space.area(tmpfs=False) as site):
                site.storage.rename(original)
                site.storage.mkdir()
                for child in list(original.iterdir()):
                    child.rename(site.storage / child.name)
            self.assertEqual(set(os.listdir(folder / "shared")), {"slots", "delivery"})

    def test_queue_cleanup_requires_original_root_even_with_original_children(self):
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space

        unlink = Path.unlink
        for stage in ("before", "after", "during", "stable"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as parent:
                root = Path(parent).resolve()
                folder = root / "queue"
                folder.mkdir()
                original = root / "original"
                payloads = (b"state\n", b"proof\n", b"biolab-queue-lock\t2\n")

                def swap():
                    folder.rename(original)
                    folder.mkdir()
                    for child in list(original.iterdir()):
                        child.rename(folder / child.name)

                def remove(path):
                    unlink(path)
                    if stage == "during" and path == folder / "state":
                        swap()

                def exercise():
                    with (patch.object(space.tempfile, "mkdtemp", return_value=str(folder)),
                          patch.object(space.Site, "empty"), patch.object(Path, "unlink", remove),
                          space.area(tmpfs=False) as site):
                        for name, data in zip(space.RECORDS, payloads, strict=True):
                            (folder / name).write_bytes(data)
                        if stage == "before":
                            swap()
                        site.confirm_records(space.snapshot(folder))
                        if stage == "after":
                            swap()

                if stage == "stable":
                    exercise()
                    self.assertFalse(folder.exists())
                    continue
                with self.assertRaises(ObservationError):
                    exercise()
                for name, data in zip(space.RECORDS, payloads, strict=True):
                    if stage != "during" or name != "state":
                        self.assertEqual((folder / name).read_bytes(), data)
                self.assertTrue((folder / "shared" / "slots").is_dir())
                self.assertTrue((folder / "shared" / "delivery").is_dir())

    def test_retained_publications_are_measured_after_replacement(self):
        from contextlib import nullcontext
        from tests.fixtures import delivery_space as space

        for changed in (None, 0, 1):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as parent:
                folder = Path(parent).resolve()
                for name, data in zip(space.RECORDS, (b"a", b"b", b"biolab-queue-lock\t2\n"), strict=True):
                    (folder / name).write_bytes(data)
                original = space.snapshot(folder)
                expected = nullcontext() if changed is None else self.assertRaises(ObservationError)
                with expected, space.retain(folder, original):
                    for index, name in enumerate(space.RECORDS[:2]):
                        if index == changed:
                            (folder / name).write_bytes(b"x" * (space.MAX_RECORD + 1))
                        replacement = folder / "new"
                        replacement.write_bytes(b"ok")
                        if sys.platform == "win32":
                            (folder / name).rename(folder / f"retained-{index}")
                        replacement.replace(folder / name)
                self.assertEqual(space.snapshot(folder).contents[:2], (b"ok", b"ok"))

    def test_retained_allocation_changes_without_logical_growth(self):
        from tests.fixtures import delivery_space as space

        with tempfile.TemporaryDirectory() as parent:
            folder = Path(parent).resolve()
            for name, data in zip(space.RECORDS, (b"", b"b", b"biolab-queue-lock\t2\n"), strict=True):
                (folder / name).write_bytes(data)
            # Linux reserva os blocos de um ficheiro esparso sem deslocar o EOF.
            if sys.platform == "linux":
                with (folder / "state").open("r+b") as writer:
                    writer.truncate(space.MAX_RECORD)
            original = space.snapshot(folder)
            self.assertLess(original.allocated[0], space.MAX_RECORD)
            measured = None
            with self.assertRaises(ObservationError), space.retain(folder, original):
                for name in space.RECORDS[:2]:
                    (folder / name).rename(folder / ("old-" + name))
                    (folder / name).write_bytes(b"ok")
                with (folder / "old-state").open("r+b") as writer:
                    if sys.platform == "linux":
                        os.posix_fallocate(writer.fileno(), 0, space.MAX_RECORD)
                        info = os.fstat(writer.fileno())
                        measured = info.st_size, info.st_blocks * 512
                    else:
                        import msvcrt
                        from tests.fixtures import extent_windows as files

                        kernel = files._api()
                        handle = msvcrt.get_osfhandle(writer.fileno())
                        files._preallocate(kernel, handle, space.MAX_RECORD)
                        measured = files.publication_size(kernel, handle)
            self.assertEqual(measured, (len(original.contents[0]), space.MAX_RECORD))
            self.assertEqual((folder / "old-state").read_bytes(), original.contents[0])

    def test_queue_confirmation_revoked_on_ambiguous_pair(self):
        from tests.fixtures import delivery_space as space

        data = (b"a", b"b", b"c")
        limit = space.MAX_RECORD
        self.assertEqual(space._check_records(((1, 0), (1, 4096), (1, limit)), data), (0, 4096, limit))
        for bad in ((1, -1), (2, 0), (1, limit + 1), (1, True)):
            with self.assertRaises(ObservationError):
                space._check_records((bad, (1, 0), (1, 0)), data)

        with tempfile.TemporaryDirectory() as parent:
            folder = Path(parent)
            site = space.Site(folder, folder, None, None, space._identity(folder, directory=True), lambda: None)
            state, record, marker = (folder / name for name in space.RECORDS)
            marker.write_bytes(b"biolab-queue-lock\t2\n")
            if sys.platform == "win32":
                import msvcrt
                from tests.fixtures import extent_windows as files

                record.write_bytes(b"proof\n")
                with state.open("xb") as writer:
                    kernel = files._api()
                    handle = msvcrt.get_osfhandle(writer.fileno())
                    files._preallocate(kernel, handle, 2 * limit)
                    self.assertEqual(files.publication_size(kernel, handle), (0, 2 * limit))
                    with self.assertRaises(ObservationError):
                        space.snapshot(folder)
                    self.assertEqual(files.publication_size(kernel, handle), (0, 2 * limit))
                state.unlink()
            for changed in (state, record):
                state.write_bytes(b"state\n")
                record.write_bytes(b"proof\n")
                expected = space.snapshot(folder)
                self.assertEqual(expected.pair, b"state\n===\nproof\n")
                site.confirm_records(expected)
                self.assertEqual(site.approved, expected)
                changed.write_bytes(b"===\n")
                with self.assertRaises(ObservationError):
                    space.snapshot(folder)
                with self.assertRaises(ObservationError):
                    site.confirm_records(expected)
                self.assertIsNone(site.approved)

    def test_queue_cleanup_preserves_changed_record_and_lock(self):
        from unittest.mock import patch
        from tests.fixtures import delivery_space as space

        unlink = Path.unlink
        with tempfile.TemporaryDirectory() as parent:
            folder = Path(parent).resolve() / "queue"
            folder.mkdir()
            state, record, marker = (folder / name for name in space.RECORDS)

            def change_after_first(path):
                unlink(path)
                if path == state:
                    record.write_bytes(b"other\n")

            with (patch.object(space.tempfile, "mkdtemp", return_value=str(folder)),
                  patch.object(space.Site, "empty"), patch.object(Path, "unlink", change_after_first),
                  self.assertRaises(ObservationError), space.area(tmpfs=False) as site):
                state.write_bytes(b"state\n")
                record.write_bytes(b"proof\n")
                marker.write_bytes(b"biolab-queue-lock\t2\n")
                site.confirm_records(space.snapshot(folder))
            self.assertFalse(state.exists())
            self.assertEqual(record.read_bytes(), b"other\n")
            self.assertEqual(marker.read_bytes(), b"biolab-queue-lock\t2\n")

    def test_ntfs_proof_requires_original_directory_throughout(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        from tests.fixtures import extent_windows, ntfs_probe as probe, volume_windows

        site = volume_windows.Directory("test", 42, 71)
        total = 32 * 1024 * 1024
        volume = probe.Volume(Path("fixture"), "\\\\?\\Volume{test}\\", total, 4096, 12, (42, 71))
        with (patch.object(volume_windows, "directory", return_value=nullcontext(site._replace(index=72))),
              patch.object(probe, "_query") as query, self.assertRaises(ObservationError)):
            volume.check(expected_free=0)
        query.assert_not_called()
        for full in (False, True):
            for final in (site, site._replace(index=72), site._replace(serial=43)):
                with (self.subTest(full=full, final=final),
                      patch.object(volume_windows, "directory",
                                   side_effect=[nullcontext(site), nullcontext(final)]),
                      patch.object(probe, "_query", return_value=(total, 0 if full else CAPACITY, 4096)),
                      patch.object(extent_windows, "_api"), patch.object(probe, "_overflow") as overflow):
                    with nullcontext() if final == site else self.assertRaises(ObservationError):
                        volume.check(expected_free=0 if full else CAPACITY)
                    self.assertEqual(overflow.call_count, int(full))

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
            dict(sectors=16, bytes_per_sector=256), dict(sectors=4096, bytes_per_sector=1),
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
