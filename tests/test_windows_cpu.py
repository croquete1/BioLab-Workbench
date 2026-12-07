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

    def test_stable_observation(self):
        active = Mock(return_value=2)
        self.assertEqual(cpu.observe(active, lambda: record(3)), cpu.result('observed', 2, 1))
        self.assertEqual(active.call_count, 2)
        active.assert_called_with(cpu.ALL_GROUPS)

    def test_changing_count(self):
        self.assertEqual(cpu.observe(Mock(side_effect=[2, 3]), lambda: record(3)), cpu.result('unstable'))

    def test_incomplete_masks(self):
        self.assertEqual(cpu.observe(Mock(return_value=2), lambda: record()), cpu.result('unstable'))

    def test_invalid_and_unavailable(self):
        self.assertEqual(cpu.observe(Mock(return_value=1), lambda: b''), cpu.result('invalid'))
        self.assertEqual(cpu.observe(Mock(return_value=1), Mock(side_effect=OSError)), cpu.result('unavailable'))
        read = Mock()
        self.assertEqual(cpu.observe(Mock(return_value=0), read), cpu.result('unavailable'))
        read.assert_not_called()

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

        self.assertEqual(cpu.read_core_records(query, lambda: 122), data)
        self.assertEqual(calls, [True, False, False])

    def test_invalid_buffer_size(self):
        def query(relation, buffer, length):
            ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0] = cpu.MAX_BUFFER + 1
            return False

        with self.assertRaises(ValueError):
            cpu.read_core_records(query, lambda: 122)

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
