import ctypes
import platform
import unittest
from unittest.mock import Mock, patch

from scripts import windows_cpu as cpu


def record(mask=1, group=0, relation=0, size=48, count=1):
    return cpu.CORE_RECORD.pack(relation, size, count, mask, group)


class WindowsCpuTests(unittest.TestCase):
    def test_multiple_groups(self):
        self.assertEqual(cpu.parse_core_records(record(3) + record(4) + record(3, 1)), (5, 3))

    def test_high_bit(self):
        self.assertEqual(cpu.parse_core_records(record(1 << 63)), (1, 1))

    def test_invalid_records(self):
        for data in (b'', record()[:-1], record(0), record(relation=1), record(size=0),
                     record(count=2), record(group=65535), record(3) + record(2),
                     b'0' * (cpu.MAX_BUFFER + 1)):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                cpu.parse_core_records(data)

    def test_binary_group_index_limits(self):
        self.assertEqual(cpu.parse_core_groups(record(group=cpu.MAX_GROUPS - 1)),
                         ({cpu.MAX_GROUPS - 1: 1}, 1))
        for group in (cpu.MAX_GROUPS, 65534, cpu.ALL_GROUPS):
            with self.subTest(group=group), self.assertRaises(ValueError):
                cpu.parse_core_records(record(group=group))
            self.assertEqual(cpu.observe(Mock(return_value=1), Mock(return_value=1),
                                         lambda: record(group=group)),
                             cpu.result('invalid'))

    def test_active_total_global_limit(self):
        limit = cpu.MAX_GROUPS * cpu.MAX_GROUP_CPUS
        for total, expected in ((limit, 'unstable'), (limit + 1, 'invalid'),
                                (0xffffffff, 'invalid')):
            with self.subTest(total=total):
                read = Mock()
                self.assertEqual(cpu.observe(Mock(side_effect=[1, total]),
                                             Mock(return_value=1), read),
                                 cpu.result(expected))
                read.assert_not_called()

    def test_stable_observation(self):
        active = Mock(return_value=2)
        count = Mock(return_value=1)
        self.assertEqual(cpu.observe(active, count, lambda: record(3)), cpu.result('observed', 2, 1))
        self.assertEqual(active.call_count, 4)
        self.assertEqual(count.call_count, 2)
        active.assert_called_with(cpu.ALL_GROUPS)

    def test_changing_count(self):
        self.assertEqual(cpu.observe(Mock(side_effect=[2, 2, 3, 3]),
                                    Mock(return_value=1), lambda: record(3)),
                         cpu.result('unstable'))

    def test_incomplete_masks(self):
        self.assertEqual(cpu.observe(Mock(return_value=2), Mock(return_value=1),
                                     lambda: record()), cpu.result('unstable'))

    def test_invalid_and_unavailable(self):
        count = Mock(return_value=1)
        self.assertEqual(cpu.observe(Mock(return_value=1), count, lambda: b''), cpu.result('invalid'))
        self.assertEqual(cpu.observe(Mock(return_value=1), count, Mock(side_effect=OSError)), cpu.result('unavailable'))
        read = Mock()
        self.assertEqual(cpu.observe(Mock(return_value=0), count, read), cpu.result('unavailable'))
        read.assert_not_called()

    def test_group_distribution_must_match_even_when_total_matches(self):
        active = Mock(side_effect=lambda group: {0: 2, 1: 1, cpu.ALL_GROUPS: 3}[group])
        count = Mock(return_value=2)
        valid = record(3, 0) + record(1, 1)
        self.assertEqual(cpu.observe(active, count, lambda: valid), cpu.result('observed', 3, 2))
        swapped = record(1, 0) + record(3, 1)
        absent = record(3, 0) + record(1, 2)
        for data in (swapped, absent):
            with self.subTest(data=data):
                self.assertEqual(cpu.observe(active, count, lambda: data), cpu.result('unstable'))

    def test_group_distribution_changes_with_same_total(self):
        active = Mock(side_effect=[2, 1, 3, 1, 2, 3])
        self.assertEqual(cpu.observe(active, Mock(return_value=2),
                                    lambda: record(3, 0) + record(1, 1)),
                         cpu.result('unstable'))

    def test_inconsistent_snapshot_never_reads_records(self):
        read = Mock()
        self.assertEqual(cpu.observe(Mock(side_effect=[2, 1, 4]), Mock(return_value=2), read),
                         cpu.result('unstable'))
        read.assert_not_called()

    def test_group_limits_and_api_failures(self):
        for groups, counts, expected in (
                (0, [], 'unavailable'), (cpu.MAX_GROUPS + 1, [], 'invalid'),
                (1, [65], 'invalid'), (1, [0], 'unavailable'),
                (1, [1, 0], 'unavailable')):
            with self.subTest(groups=groups, counts=counts):
                read = Mock()
                active = Mock(side_effect=counts)
                self.assertEqual(cpu.observe(active, Mock(return_value=groups), read),
                                 cpu.result(expected))
                self.assertEqual(active.call_count, len(counts))
                read.assert_not_called()

    def test_group_count_changes_with_same_total(self):
        active = Mock(side_effect=[2, 2, 1, 1, 2])
        self.assertEqual(cpu.observe(active, Mock(side_effect=[1, 2]), lambda: record(3)),
                         cpu.result('unstable'))

    def test_buffer_growth(self):
        data = record() + record(2)
        calls = []

        def query(relation, buffer, length):
            self.assertEqual(relation, cpu.RELATION_CORE)
            calls.append(buffer is None)
            out = ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))
            if buffer is None:
                out[0] = 48
                return False
            if out[0] < len(data):
                out[0] = len(data)
                return False
            ctypes.memmove(buffer, data, len(data))
            out[0] = len(data)
            return True

        with patch.object(cpu.ctypes, 'string_at') as copy:
            self.assertEqual(cpu.read_core_records(query, lambda: 122), data)
            copy.assert_not_called()
        self.assertEqual(calls, [True, False, False])

    def test_successful_shrink_copies_only_returned_bytes(self):
        data = record(3) + record(4)
        capacity = cpu.MAX_BUFFER

        def query(relation, buffer, length):
            out = ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))
            if buffer is None:
                out[0] = capacity
                return False
            ctypes.memset(buffer, 255, capacity)
            ctypes.memmove(buffer, data, len(data))
            out[0] = len(data)
            return True

        with patch.object(cpu.ctypes, 'string_at', wraps=ctypes.string_at) as copy:
            actual = cpu.read_core_records(query, lambda: cpu.INSUFFICIENT_BUFFER)
            self.assertEqual(actual, data)
            self.assertIs(type(actual), bytes)
            copy.assert_called_once()
            self.assertEqual(copy.call_args.args[1], len(data))
        self.assertEqual(cpu.parse_core_records(actual), (3, 2))

    def test_success_with_invalid_length_is_rejected_before_copy(self):
        for size in (0, 49, 0xffffffff):
            with self.subTest(size=size):
                def query(relation, buffer, length):
                    out = ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))
                    out[0] = 48 if buffer is None else size
                    return buffer is not None

                with patch.object(cpu.ctypes, 'string_at') as copy:
                    with self.assertRaises(ValueError):
                        cpu.read_core_records(query, lambda: cpu.INSUFFICIENT_BUFFER)
                    copy.assert_not_called()

    def test_invalid_buffer_size(self):
        def query(relation, buffer, length):
            ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0] = cpu.MAX_BUFFER + 1
            return False

        with self.assertRaises(ValueError):
            cpu.read_core_records(query, lambda: 122)

    def test_excessive_growth_on_every_attempt_is_invalid(self):
        for attempt in (1, 2, 3):
            with self.subTest(attempt=attempt):
                sizes = iter([48] + [48 * (i + 2) for i in range(attempt - 1)]
                             + [cpu.MAX_BUFFER + 1])
                calls = []

                def query(relation, buffer, length):
                    calls.append(buffer is None)
                    ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0] = next(sizes)
                    return False

                with self.assertRaises(ValueError):
                    cpu.read_core_records(query, lambda: cpu.INSUFFICIENT_BUFFER)
                self.assertEqual(len(calls), attempt + 1)

    def test_non_growth_failure(self):
        def query(relation, buffer, length):
            ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0] = 48
            return False

        with self.assertRaises(OSError):
            cpu.read_core_records(query, lambda: 122)

    def test_32_bit_is_unsupported(self):
        with patch.object(cpu.ctypes, 'sizeof', return_value=4):
            self.assertEqual(cpu.inventory(), cpu.result('unsupported'))

    @unittest.skipUnless(platform.system() == 'Windows' and ctypes.sizeof(ctypes.c_void_p) == 8,
                         'API nativa exclusiva de Windows de 64 bits')
    def test_real_windows_topology(self):
        observed = cpu.inventory()
        self.assertEqual(observed['status'], 'observed')
        self.assertGreater(observed['reported_core_group_count'], 0)
        self.assertLessEqual(observed['reported_core_group_count'], observed['online_logical_count'])
