"""Leitura de limites sem execução de adaptadores ou manipulação dos limites reais."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest

from scripts import process_limits as limits


class LinuxLimitsTests(unittest.TestCase):
    def test_membership_change_discards_reading_even_without_visible_limits(self):
        from unittest.mock import patch

        mount = b'1 2 0:25 / /sys/fs/cgroup ro - cgroup2 cgroup rw\n'

        def read(end, inode, value, final_mount=mount):
            with patch.object(limits, 'os') as system, \
                    patch.object(limits, '_read_proc', side_effect=[
                        b'0::/a\n', mount, end, final_mount]), \
                    patch.object(limits, '_limit_file', side_effect=[None, None, value]):
                system.major.return_value = 0
                system.minor.return_value = 25
                system.fstat.return_value.st_dev = 25
                system.fstat.return_value.st_ino = inode
                result = limits._linux()
                self.assertEqual(system.close.call_count, 2)
                return result

        for value in (None, b'32\n'):
            self.assertEqual(read(b'0::/a\n', 41, value, b'9' + mount), limits.Sample('unstable'))
            self.assertEqual(read(b'0::/b\n', 41, value), limits.Sample('unstable'))
            first = read(b'0::/a\n', 41, value)
            self.assertEqual(first.status, 'unavailable' if value is None else 'partial')
            second = read(b'0::/a\n', 42, value)
            result = limits._report(first, {}, second)
            self.assertEqual(result['limits']['status'], 'unstable')
            self.assertIsNone(result['limits']['values'])
            self.assertNotIn('identity', result['limits'])

    def test_group_and_maxima(self):
        self.assertEqual(limits._membership(b'0::/\n'), [])
        self.assertEqual(limits._membership(b'0::/user.slice/a@b.service\n'),
                         [b'user.slice', b'a@b.service'])
        # O systemd escreve um hífen dentro do nome de uma unidade como \x2d.
        self.assertEqual(limits._membership(b'0::/app-dbus\\x2d:1.2\\x2dorg.slice/a.scope\n'),
                         [b'app-dbus\\x2d:1.2\\x2dorg.slice', b'a.scope'])
        values = limits._linux_values(b'50000 100000\n', b'0\n', b'max\n')
        self.assertEqual(values, dict(cpu_quota_us=50000, cpu_period_us=100000,
                                      memory_max_bytes=0, pids_max='max'))
        other = limits._linux_values(b'max 100000\n', None, b'0\n')
        self.assertIsNone(other['memory_max_bytes'])
        self.assertEqual(other['pids_max'], 0)
        self.assertEqual(other['cpu_quota_us'], 'max')

    def test_ambiguous_or_escaping_group_is_rejected(self):
        for raw in (b'', b'1:name:/\n', b'0::/\n0::/a\n', b'0::/.\n', b'0::/a/../b\n',
                    b'0::/bad\0\n', b'0::/bad\\path\n', b'0::/ok//bad\n', b'0::/truncated',
                    b'0::/a\\x2\n', b'0::/a\\x2D\n', b'0::/a\\\n', b'0::/' + b'\\x2d' * 64 + b'\n',
                    b'0::' + b'/a' * 33 + b'\n', b'0::/' + b'a' * 256 + b'\n'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                limits._membership(raw)

    def test_mount_is_unambiguous_root_and_matches_device(self):
        row = b'133 26 0:25 / /sys/fs/cgroup ro,nosuid,nodev - cgroup2 cgroup rw\n'
        limits._check_mount(row, 0, 25)
        limits._check_mount(row + row.replace(b'cgroup ro', b'cgroup-other ro'), 0, 25)
        for suffix in (b'/a', b'/a/cpu.max'):
            nested = row.replace(b'cgroup ro', b'cgroup' + suffix + b' ro')
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                limits._check_mount(row + nested, 0, 25)
        for raw in (row + row, row.replace(b'cgroup2', b'cgroup'), row.replace(b'0:25', b'0:26'),
                    row.replace(b' / ', b' /nested '), row.replace(b'cgroup ro', b'cgroup/extra ro'), b''):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                limits._check_mount(raw, 0, 25)

    def test_malformed_not_treated_as_unlimited(self):
        for raw in (b'0 100\n', b'1 0\n', b'max\n', b'1 2 3\n', b'1 10000', b'010 1\n', b'-1 2\n'):
            with self.subTest(cpu=raw), self.assertRaises(ValueError):
                limits._linux_values(raw, None, None)
        for raw in (b'18446744073709551616\n', b'-1\n', b'1\n2\n', b'max', b' 2\n', b'00\n', b'\n'):
            with self.subTest(limit=raw), self.assertRaises(ValueError):
                limits._linux_values(None, raw, None)


class WindowsLimitsTests(unittest.TestCase):
    def test_win64_offsets_and_flag_masks(self):
        raw = bytearray(144)
        struct.pack_into('<I', raw, 16, 0x0308)
        struct.pack_into('<I', raw, 40, 32)
        struct.pack_into('<QQQQ', raw, 112, 2**33, 2**35, 101, 202)
        entry = limits._windows_values(bytes(raw), struct.pack('<II', 5, 455))
        self.assertEqual(entry, dict(cpu_mode='hard_cap', cpu_rate_per_10000=455,
                                     process_memory_bytes=2**33, job_memory_bytes=2**35,
                                     active_process_limit=32))
        struct.pack_into('<I', raw, 16, 0)
        disabled = limits._windows_values(bytes(raw), bytes(8))
        self.assertEqual(disabled['cpu_mode'], 'disabled')
        for name in ('cpu_rate_per_10000', 'process_memory_bytes', 'job_memory_bytes', 'active_process_limit'):
            self.assertIsNone(disabled[name])

    def test_other_control_modes_do_not_supply_a_hard_rate(self):
        for flags in (1, 3, 17, 0x80000005):
            parsed = limits._windows_values(bytes(144), struct.pack('<II', flags, 101))
            self.assertEqual(parsed['cpu_mode'], 'other')
            self.assertIsNone(parsed['cpu_rate_per_10000'])

    def test_invalid_rate_and_truncated_buffers(self):
        for length, rate in ((143, bytes(8)), (145, bytes(8)), (144, bytes(7)),
                             (144, struct.pack('<II', 5, 0)), (144, struct.pack('<II', 5, 10001))):
            with self.subTest(length=length, rate=rate), self.assertRaises(ValueError):
                limits._windows_values(bytes(length), rate)


class ObservationTests(unittest.TestCase):
    def test_changed_limits_or_group_discarded(self):
        before = limits.Sample('observed', {'pids_max': 1}, (11, 42))
        for after in (limits.Sample('observed', {'pids_max': 1}, (11, 43)),
                      limits.Sample('observed', {'pids_max': 2}, (11, 42)),
                      limits.Sample('unavailable')):
            result = limits._report(before, {}, after)
            self.assertEqual(result['limits']['status'], 'unstable')
            self.assertIsNone(result['limits']['values'])

    def test_no_identity_in_output_and_no_authority(self):
        sample = limits.Sample('observed', {'pids_max': 5}, (110000001, 420000002))
        source = {'schema_version': 6, 'graphics': {'devices': [{'index': 0}]}}
        result = limits._report(sample, source, sample)
        other = limits._report(sample, source, sample)
        source['graphics']['devices'][0]['index'] = 1
        self.assertEqual(result['inventory']['graphics']['devices'], [{'index': 0}])
        result['inventory']['graphics']['devices'].clear()
        self.assertEqual(other['inventory']['graphics']['devices'], [{'index': 0}])
        self.assertEqual(source['graphics']['devices'], [{'index': 1}])
        self.assertEqual(result['inventory']['schema_version'], 6)
        self.assertEqual(result['limits']['values'], {'pids_max': 5})
        sample.values.clear()
        self.assertEqual(result['limits']['values'], {'pids_max': 5})
        self.assertNotIn('420000002', json.dumps(result))
        for key in ('parent_limits_verified', 'effective_capacity_verified',
                    'resources_reserved', 'execution_authorized'):
            self.assertIs(result[key], False)

    def test_cli_is_explicit_and_v6_unchanged(self):
        source = (
            'import os, sys\n'
            'sys.path.append(os.getcwd())\n'
            'from scripts import hardware_inventory as inv\n'
            'inv.inventory = lambda: {"schema_version": 6}\n'
            'sys.exit(inv.main())\n'
        )
        for args in ([], ['--process-limits'], ['--process-lim']):
            with self.subTest(args=args):
                tool = subprocess.run(
                    [sys.executable, '-I', '-S', '-B', '-c', source, *args],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True,
                    stdin=subprocess.DEVNULL, timeout=15,
                )
                if args == ['--process-lim']:
                    self.assertEqual((tool.returncode, tool.stdout), (2, b''))
                    continue
                self.assertEqual((tool.returncode, tool.stderr), (0, b''))
                state = json.loads(tool.stdout)
                if not args:
                    self.assertEqual(state, {'schema_version': 6})
                else:
                    self.assertEqual(state['inventory'], {'schema_version': 6})
                    self.assertIs(state['execution_authorized'], False)
