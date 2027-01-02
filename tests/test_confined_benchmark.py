"""Cobertura dos limites da medição com supervisor separado."""
from pathlib import Path, PurePosixPath
import io
import os
import tempfile
import unittest
from unittest.mock import patch, Mock

from scripts import benchmark_inputs, confined_benchmark as benchmark
from scripts import linux_confinement as policy

MOUNT = b"99 42 8:3 / /results rw,nosuid,nodev,noexec - ext4 /dev/test rw\n"


class ConfinementTests(unittest.TestCase):
    def test_cgroup_requires_stable_limits_in_private_root(self):
        from scripts import process_limits as limits
        mount = b"1 2 0:25 / /sys/fs/cgroup ro - cgroup2 cgroup rw\n"
        valid = [b"100000 100000\n", b"536870912\n", b"2\n", b"0\n"]

        def check(row=mount, values=valid, group=b"0::/\n", second=valid):
            with patch.object(limits, "os") as system, \
                    patch.object(limits, "_read_proc", side_effect=[group, row, group, row] * 2), \
                    patch.object(limits, "_limit_file", side_effect=values + second):
                system.major.return_value = 0
                system.minor.return_value = 25
                system.fstat.return_value.st_dev = 25
                system.fstat.return_value.st_ino = 89
                policy.external_limits()

        check()
        for row in (mount.replace(b" ro ", b" rw "), mount + mount.replace(b"cgroup ro", b"other ro")):
            with self.assertRaises((OSError, ValueError)):
                check(row)
        with self.assertRaises(ValueError):
            check(group=b"0::/nested\n")
        for index, excess in enumerate((b"100001 100000\n", b"536870913\n", b"3\n", b"1\n")):
            for replacement in (None, b"max\n", excess):
                altered = valid.copy()
                altered[index] = replacement
                with self.assertRaises((OSError, ValueError)):
                    check(values=altered, second=altered)
        with self.assertRaises(OSError):
            check(second=[b"50000 100000\n", *valid[1:]])

    def test_job_changes_between_reads_are_refused(self):
        from scripts import windows_volume as win
        with patch.object(win, "_job_limits", side_effect=[(b"a", b"", b""), (b"b", b"", b"")]), \
                self.assertRaises(OSError):
            win.writer_limits()

    def test_ntfs_actual_capacity_excludes_caller_quota(self):
        from scripts import windows_volume as win
        space = win._Space()
        space.sectors, space.sector_bytes = 8, 512
        space.actual = 10240
        self.assertEqual(win.capacity(space), 40 << 20)
        space.remaining[2] = 512
        for space.actual in (0, 10241, 2 ** 64 - 1):
            with self.assertRaises(OSError):
                win.capacity(space)
        space.actual, space.sectors = 10, 3
        with self.assertRaises(OSError):
            win.capacity(space)

    def test_windows_job_requires_all_limits_and_no_breakaway(self):
        from scripts import windows_volume as win
        limits = win.limits

        def check(flags=0x220a, cpu=900000000, processes=1, memory=512 << 20, rate=2500):
            basic = limits.BASIC.pack(cpu, 0, flags, 0, 0, processes, 0, 0, 0)
            raw = basic + bytes(limits.IO_COUNTERS.size) + limits.MEMORY.pack(0, memory, 0, 0)
            with patch.object(limits, "_windows_job", return_value=(raw, limits.CPU_RATE.pack(5, rate))):
                win.writer_limits()

        check()
        for flags in (0x2208, 0x2202, 0x200a, 0x20a, 0x2a0a, 0x320a):
            with self.assertRaises(OSError):
                check(flags)
        for kwargs in (dict(cpu=900000001), dict(cpu=0), dict(processes=2),
                       dict(memory=(512 << 20) + 1), dict(rate=2501)):
            with self.assertRaises(OSError):
                check(**kwargs)
        with patch.object(limits, "_windows_job", return_value=limits.Sample("no_job")), \
                self.assertRaises(OSError):
            win.writer_limits()

    def test_exact_mount_excludes_nested_aliases_and_partial_records(self):
        def read(raw):
            return policy.mount_identity(raw, PurePosixPath("/results"), b"8:3")

        self.assertEqual(read(MOUNT), (b"ext4", 99))
        self.assertEqual(read(MOUNT.replace(b"ext4", b"tmpfs")), (b"tmpfs", 99))
        for raw in (MOUNT[:-1], MOUNT * 2, MOUNT.replace(b"noexec", b"exec"),
                    MOUNT.replace(b"nodev", b"dev"), MOUNT.replace(b"nosuid", b"suid"),
                    MOUNT.replace(b" / ", b" /other "), MOUNT.replace(b"ext4", b"overlay"),
                    MOUNT.replace(b" - ", b" shared:1 - "), MOUNT.replace(b"8:3", b"8:4"),
                    MOUNT + MOUNT.replace(b"/results", b"/else"),
                    MOUNT + MOUNT.replace(b"/results", b"/results/x").replace(b"8:3", b"8:4"),
                    MOUNT.replace(b"99 ", b"0 "), b"x" * policy.MOUNT_LIMIT + b"\n"):
            with self.subTest(length=len(raw)), self.assertRaises(OSError):
                read(raw)

    def test_bound_volume_needs_exact_profile_and_total_not_free_space(self):
        domain = Mock()
        domain.installation.snapshot.return_value = (domain.profile, b"")
        mount = domain.installation.ledger.parent
        domain.installation.root.parent = mount
        mount.stat.return_value.st_dev = 99
        mount.parent.stat.return_value.st_dev = 42
        for path in (mount, domain.installation.root, domain.installation.ledger):
            path.lstat.return_value.st_uid = 77
            path.lstat.return_value.st_mode = 0o600
        stats = Mock(f_frsize=4096, f_blocks=10240, f_bavail=1)
        with patch.object(policy.sys, "platform", "linux"), \
                patch.object(os, "uname", create=True, return_value=Mock(machine="x86_64")), \
                patch.object(os, "major", create=True, return_value=8), \
                patch.object(os, "minor", create=True, return_value=3), \
                patch.object(os, "geteuid", create=True, return_value=77), \
                patch.object(os, "statvfs", create=True, return_value=stats), \
                patch.object(policy, "status"), patch.object(policy, "_process_identity"), \
                patch.object(policy, "mount_identity", return_value=(b"ext4", 71)) as identity, \
                patch("builtins.open", side_effect=lambda *args: io.BytesIO(MOUNT)):
            self.assertEqual(policy.volume(domain)[2:], (policy.MAX_VOLUME, 71))
            for blocks in (0, 10241):
                stats.f_blocks = blocks
                with self.assertRaises(OSError):
                    policy.volume(domain)
            stats.f_blocks = 10240
            identity.return_value = (b"tmpfs", 71)
            with self.assertRaises(OSError):
                policy.volume(domain)
            self.assertEqual(policy.volume(domain, volatile=True)[2:], (policy.MAX_VOLUME, 71))
            domain.installation.root.lstat.return_value.st_mode = 0o750
            with self.assertRaises(OSError):
                policy.volume(domain, volatile=True)

    def test_volume_unavailable_never_prepares_or_starts(self):
        with patch.object(benchmark.output_ledger, "configured_binding", return_value=None), \
                patch.object(benchmark, "plan", side_effect=AssertionError), \
                patch.object(benchmark, "_run", side_effect=AssertionError):
            for revision in ("a" * 40, "", "A" * 40):
                with self.assertRaises(OSError):
                    benchmark._supervise(revision, volatile=False)

    def test_replaced_mount_before_measurement_closes_reservations(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(benchmark.output_ledger, "configured_binding", return_value=Mock()), \
                    patch.object(policy, "restrict_supervisor") as restrict, \
                    patch.object(benchmark.workspace_output, "binding", return_value=None), \
                    patch.object(policy, "volume", side_effect=[1, 1, 1, 2]) as volumes, \
                    patch.object(benchmark, "_run", side_effect=AssertionError), \
                    patch.object(tempfile, "gettempdir", return_value=directory), \
                    self.assertRaises(OSError):
                benchmark._supervise("0" * 40, volatile=False)
            restrict.assert_called_once()
            self.assertEqual(volumes.call_count, 4)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_minimum_and_process_limits_checked_before_reader_creation(self):
        from contextlib import nullcontext
        domain = Mock()
        domain.confirm.side_effect = OSError
        with patch.object(benchmark.output_ledger, "configured_binding", return_value=domain), \
                patch.object(policy, "restrict_supervisor"), patch.object(policy, "volume", return_value=1), \
                patch.object(benchmark, "plan", return_value=[{}] * benchmark.CASES), \
                patch.object(benchmark.workspace_output, "temporary_inputs", side_effect=lambda _: nullcontext()), \
                patch.object(benchmark, "_run", side_effect=AssertionError), self.assertRaises(OSError):
            benchmark._supervise("0" * 40, volatile=False)
        domain.confirm.assert_called_once_with(benchmark.CASES)

    def test_unapproved_channel_suppresses_even_the_diagnostic(self):
        with patch.object(benchmark.sys, "platform", "linux"), \
                patch.object(policy, "check_channels", side_effect=OSError), \
                patch.object(benchmark, "report_error", side_effect=AssertionError), \
                patch.object(benchmark, "_supervise", side_effect=AssertionError):
            self.assertEqual(benchmark.main(["a" * 40]), 1)

    def test_unexpected_descriptor_is_a_failure_before_confinement(self):
        with patch.object(os, "listdir", return_value=["0", "1", "2", "3", "7"]), \
                patch.object(os, "fstat") as inspect, self.assertRaises(OSError):
            policy._closed_descriptors({0, 1, 2, 3})
        inspect.assert_called_once_with(7)


    def test_prepared_inputs_never_recreate_a_changed_file_or_fall_back(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "previous"
            path.write_bytes(b"old")
            with patch.object(benchmark_inputs.workspace_output, "temporary_inputs",
                              side_effect=AssertionError):
                with self.assertRaises(ValueError), benchmark_inputs.prepared((root,)):
                    with benchmark_inputs.temporary_inputs({"previous": b"new"}):
                        self.fail()
                with self.assertRaises(ValueError), benchmark_inputs.prepared((root,)):
                    pass
                with self.assertRaises(ValueError), benchmark_inputs.prepared((root,)):
                    for _ in range(2):
                        with benchmark_inputs.temporary_inputs({"previous": b"old"}) as actual:
                            self.assertEqual(actual, root)
            self.assertEqual(path.read_bytes(), b"old")

    def test_external_observation_precedes_release_and_failure_reaps_reader(self):
        child = Mock(pid=47)
        child.poll.return_value = None
        process = unittest.mock.MagicMock()
        process.__enter__.return_value = child
        with patch.object(policy, "status", return_value={b"Seccomp_filters": [b"1"]}), \
                patch.object(policy, "verify_child", side_effect=OSError), \
                patch.object(benchmark, "_read", return_value=b"R"), \
                patch.object(benchmark.subprocess, "Popen", return_value=process) as start, \
                self.assertRaises(OSError):
            benchmark._run([], "0" * 40, Mock(), None)
        child.stdin.write.assert_not_called()
        child.kill.assert_called_once()
        child.wait.assert_called_once_with(timeout=5)
        self.assertEqual(start.call_args.kwargs["env"], {})
        self.assertIs(start.call_args.kwargs["close_fds"], True)

    def test_cancel_after_readiness_closes_reader_without_result(self):
        child = Mock(pid=47)
        child.poll.return_value = None
        child.stdin.write.return_value = 1
        process = unittest.mock.MagicMock()
        process.__enter__.return_value = child
        with patch.object(policy, "status", return_value={b"Seccomp_filters": [b"1"]}), \
                patch.object(policy, "verify_child"), \
                patch.object(benchmark, "_read", side_effect=[b"R", b"part", KeyboardInterrupt]), \
                patch.object(benchmark.subprocess, "Popen", return_value=process), \
                patch.object(benchmark, "_validate", side_effect=AssertionError), \
                self.assertRaises(KeyboardInterrupt):
            benchmark._run([], "0" * 40, Mock(), None)
        child.stdin.write.assert_called_once_with(b"G")
        child.kill.assert_called_once()
        child.wait.assert_called_once_with(timeout=5)

    def test_reject_excess_or_late_reply(self):
        for reply in (b"", b"x" * (benchmark.suite.MAX_REPORT + 1), b"{}\n", b'{"a":1,"a":2}'):
            with self.assertRaises((OSError, ValueError)):
                benchmark._validate(reply, "0" * 40)
        with self.assertRaises(OSError):
            benchmark._read(None, 0, 1)

    def test_exact_child_identity_and_policy(self):
        fields = {b"PPid": [str(os.getpid()).encode()], b"Threads": [b"1"],
                  b"NoNewPrivs": [b"1"], b"Seccomp": [b"2"], b"Seccomp_filters": [b"3"],
                  b"Uid": [b"42"] * 4, b"Gid": [b"43"] * 4}
        fields.update({key: [b"0" * 16] for key in (b"CapInh", b"CapPrm", b"CapEff", b"CapAmb")})
        with patch.object(os, "geteuid", return_value=42, create=True), \
                patch.object(os, "getegid", return_value=43, create=True), \
                patch.object(policy, "status", return_value=fields) as read:
            policy.verify_child(45, 2)
            for key in fields:
                read.return_value = {**fields, key: [b"0"]}
                with self.subTest(field=key), self.assertRaises(OSError):
                    policy.verify_child(45, 2)
