import io
import platform
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import cpu_topology as topology


def fixture(root, online, groups, filename='core_cpus_list'):
    (root / 'online').write_text(online, encoding='ascii')
    for cpu, group in groups.items():
        directory = root / f'cpu{cpu}' / 'topology'
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_text(group, encoding='ascii')


class CpuTopologyTests(unittest.TestCase):
    def test_sparse_cpu_list(self):
        self.assertEqual(topology.parse_cpu_list('0-2,5,8-9\n'), {0, 1, 2, 5, 8, 9})

    def test_single_interval_preserves_type_and_boundaries(self):
        for text, expected in (
                ('0', frozenset({0})),
                ('65535', frozenset({65535})),
                ('0-4095', frozenset(range(4096))),
                ('61440-65535\r\n', frozenset(range(61440, 65536))),
                (' 00001-00002\t', frozenset({1, 2}))):
            with self.subTest(text=text):
                actual = topology.parse_cpu_list(text)
                self.assertIs(type(actual), frozenset)
                self.assertEqual(actual, expected)
        for text in ('0-4096', '65535-65536', '65536', '3-1'):
            with self.subTest(text=text), self.assertRaisesRegex(
                    ValueError, 'intervalo de CPUs fora dos limites'):
                topology.parse_cpu_list(text)

    def test_multiple_intervals_preserve_overlap_and_capacity_checks(self):
        expected = frozenset(range(2048)) | frozenset(range(4096, 6144))
        self.assertEqual(topology.parse_cpu_list('4096-6143,0-2047'), expected)
        sparse = ','.join(str(cpu) for cpu in range(0, 8192, 2))
        self.assertEqual(topology.parse_cpu_list(sparse), frozenset(range(0, 8192, 2)))
        self.assertEqual(topology.parse_cpu_list('4,0-2,3-3,6'), frozenset({0, 1, 2, 3, 4, 6}))
        for text, error in (
                ('1,01', 'CPU duplicada'),
                ('1-1,01', 'CPU duplicada'),
                ('1,0-2', 'CPU duplicada'),
                ('10-12,11', 'CPU duplicada'),
                ('0-4095,0', 'intervalo de CPUs fora dos limites'),
                ('2,2,invalid', 'CPU duplicada'),
                ('0-2047,4096-6144', 'intervalo de CPUs fora dos limites')):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, error):
                topology.parse_cpu_list(text)

    def test_invalid_lists(self):
        for value in ('', '1,', '1,1', '0-2,2-3', '3-1', '-1', '１', '0-65535',
                      '65536', '1-999999999', '0' * 65537):
            with self.subTest(value=value[:32]), self.assertRaises(ValueError):
                topology.parse_cpu_list(value)

    def test_cpu_list_rejects_noncanonical_line_endings(self):
        for value in ('0-3\r', '0-3\v', '0-3\f', '0-3\x1c',
                      '0-3\n\n', '0-3\r\n\r\n', '\n0-3'):
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                topology.parse_cpu_list(value)
        for value in ('0-3', '0-3\n', '0-3\r\n', ' \t0-3\t '):
            with self.subTest(value=repr(value)):
                self.assertEqual(topology.parse_cpu_list(value), {0, 1, 2, 3})

    def test_cpu_reader_preserves_raw_line_endings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0', {0: '0'})
            (root / 'online').write_bytes(b'0\r')
            self.assertEqual(topology.linux_topology(root), topology.topology_result('invalid'))
            (root / 'online').write_bytes(b'0\r\n')
            self.assertEqual(topology.linux_topology(root),
                             topology.topology_result('observed', 1, 1))

    def test_consistent_core_groups(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-3,6', {0: '0,2', 1: '1,3', 2: '0,2', 3: '1,3', 6: '6,7'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('observed', 5, 3))

    def test_legacy_thread_siblings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-1', {0: '0-1', 1: '0-1'}, 'thread_siblings_list')
            self.assertEqual(topology.linux_topology(root), topology.topology_result('observed', 2, 1))

    def test_asymmetric_groups_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-1', {0: '0-1', 1: '1'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('invalid', 2))

    def test_overlapping_groups_with_distinct_first_members_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-2', {0: '0,2', 1: '1,2', 2: '0,2'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('invalid', 3))

    def test_large_consistent_group_reuses_parsing_not_file_reads(self):
        count = topology.MAX_CPUS
        raw = f'0-{count - 1}\n'
        # Simula a mesma resposta por CPU sem visitar o sysfs desta máquina.
        with patch.object(Path, 'open', side_effect=lambda *a, **k: io.StringIO(raw)) as opened, \
             patch.object(topology, 'parse_cpu_list', wraps=topology.parse_cpu_list) as parsed:
            self.assertEqual(topology.linux_topology(Path('.')),
                             topology.topology_result('observed', count, 1))
        self.assertEqual(opened.call_count, count + 2)
        self.assertEqual(parsed.call_count, 3)

    def test_consecutive_probes_do_not_share_cached_groups(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-1', {0: '0-1', 1: '0-1'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('observed', 2, 1))
            (root / 'online').write_text('0', encoding='ascii')
            self.assertEqual(topology.linux_topology(root), topology.topology_result('observed', 1, 1))

    def test_missing_member_read_still_partial(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-1', {0: '0-1'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('partial', 2))

    def test_missing_self_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-1', {0: '1', 1: '1'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('invalid', 2))

    def test_partial_never_reports_core_count(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0-1', {0: '0'})
            self.assertEqual(topology.linux_topology(root), topology.topology_result('partial', 2))

    def test_invalid_primary_does_not_fall_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root, '0', {0: 'invalid'})
            fixture(root, '0', {0: '0'}, 'thread_siblings_list')
            self.assertEqual(topology.linux_topology(root), topology.topology_result('invalid', 1))

    def test_online_changes_invalidate_result(self):
        with patch.object(topology, 'read_cpu_list', side_effect=[frozenset({0}), frozenset({0}), frozenset({0, 1})]):
            self.assertEqual(topology.linux_topology(Path('.')), topology.topology_result('unstable'))

    def test_online_missing_and_invalid(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(topology.linux_topology(root), topology.topology_result('unavailable'))
            (root / 'online').write_text('0-65535', encoding='ascii')
            self.assertEqual(topology.linux_topology(root), topology.topology_result('invalid'))

    def test_unsupported_platform_is_explicit(self):
        self.assertEqual(topology.inventory('Unknown'), {'status': 'unsupported', 'source': None,
                         'online_logical_count': None, 'reported_core_group_count': None})

    def test_windows_dispatch(self):
        from scripts import windows_cpu

        expected = windows_cpu.result('observed', 8, 4)
        with patch.object(windows_cpu, 'inventory', return_value=expected) as probe:
            self.assertEqual(topology.inventory('Windows'), expected)
            probe.assert_called_once_with()

    @unittest.skipUnless(platform.system() == 'Linux', 'leitura sysfs real exclusiva de Linux')
    def test_real_linux_inventory_contract(self):
        result = topology.inventory('Linux')
        self.assertIn(result['status'], ('observed', 'partial', 'invalid', 'unavailable', 'unstable'))
        if result['status'] == 'observed':
            self.assertGreater(result['reported_core_group_count'], 0)
            self.assertLessEqual(result['reported_core_group_count'], result['online_logical_count'])
        else:
            self.assertIsNone(result['reported_core_group_count'])
