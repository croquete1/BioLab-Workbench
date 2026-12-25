import io
import json
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import hardware_inventory as hw
from scripts.hardware_inventory import inventory, linux_display_devices, parse_meminfo
from tests.probe_environment import probe_environment


class HardwareInventoryTests(unittest.TestCase):
    def test_inventory_import_without_windows_extensions(self):
        root = Path(__file__).resolve().parents[1]
        # A imagem Linux mínima não inclui _ctypes. Testar sem módulos em cache.
        source = (
            "import importlib, sys\n"
            "sys.modules['ctypes'] = sys.modules['_ctypes'] = None\n"
            "sys.path.append(sys.argv[1])\n"
            "inventory = importlib.import_module(sys.argv[2])\n"
            "if 'windows_cpu' in sys.modules or 'scripts.windows_cpu' in sys.modules: sys.exit(1)\n"
            "if inventory.cpu_topology.inventory('Other')['status'] != 'unsupported': sys.exit(2)\n"
        )
        for folder, module in ((root, 'scripts.hardware_inventory'), (root / 'scripts', 'hardware_inventory')):
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, '-I', '-S', '-B', '-c', source, str(folder), module],
                    cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
                )
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))

    def test_memory_bytes(self):
        self.assertEqual(parse_meminfo('MemTotal: 1024 kB\nMemAvailable: 512 kB\n'),
                         {'total_bytes': 1048576, 'available_bytes': 524288})

    def test_missing_available_is_unknown(self):
        self.assertIsNone(parse_meminfo('MemTotal: 1024 kB')['available_bytes'])

    def test_invalid_memory(self):
        for text in ('', 'MemTotal: 0 kB', 'MemTotal: 1 kB\nMemAvailable: 2 kB',
                     'MemTotal: 1 kB\nMemTotal: 2 kB'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_meminfo(text)

    def test_display_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            display = root / 'display'
            display.mkdir()
            for name, value in {'class': '0x030000', 'vendor': '0x10de', 'device': '0x1234'}.items():
                (display / name).write_text(value, encoding='ascii')
            other = root / 'other'
            other.mkdir()
            (other / 'class').write_text('0x020000', encoding='ascii')
            self.assertEqual(linux_display_devices(root), {'status': 'partial', 'devices': [
                {'vendor_id': '0x10de', 'device_id': '0x1234',
                 'pci_address': None, 'driver': None}]})
            (display / 'vendor').write_text('invalid', encoding='ascii')
            self.assertEqual(linux_display_devices(root), {'status': 'partial', 'devices': []})

    def test_bounded_ascii_reads_at_most_limit_plus_one(self):
        class TrackedStream(io.StringIO):
            def read(self, size=-1):
                self.requested = size
                return super().read(size)

        for data, valid in (('1234', True), ('12345', False)):
            with self.subTest(data=data):
                stream = TrackedStream(data)
                with patch.object(hw.Path, 'open', return_value=stream):
                    if valid:
                        self.assertEqual(hw.read_bounded_ascii(Path('fixture'), 4), data)
                    else:
                        with self.assertRaises(ValueError):
                            hw.read_bounded_ascii(Path('fixture'), 4)
                self.assertEqual(stream.requested, 5)
                self.assertTrue(stream.closed)

    def test_oversized_memory_even_with_valid_fields_rejected(self):
        data = 'MemTotal: 1024 kB\n' + ' ' * hw.MAX_MEMINFO_TEXT
        with self.assertRaises(ValueError):
            parse_meminfo(data)

    def test_pci_attributes_reject_controls_and_extra_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / 'display'
            entry.mkdir()
            values = {'class': b'0x030000', 'vendor': b'0x10de', 'device': b'0x1234'}
            for key, value in values.items():
                (entry / key).write_bytes(value + b'\r\n')
            self.assertEqual(len(linux_display_devices(root)['devices']), 1)
            for key, value in values.items():
                for suffix in (b'\r', b'\v', b'\f', b'\x1c', b'\n\n'):
                    with self.subTest(key=key, suffix=suffix):
                        (entry / key).write_bytes(value + suffix)
                        self.assertEqual(linux_display_devices(root),
                                         {'status': 'partial', 'devices': []})
                        (entry / key).write_bytes(value + b'\r\n')

    def test_oversized_pci_attribute_does_not_hide_valid_device(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('bad', 'good'):
                entry = root / name
                entry.mkdir()
                for key, value in {'class': '0x030000', 'vendor': '0x10de',
                                   'device': '0x1234'}.items():
                    (entry / key).write_text(value, encoding='ascii')
            (root / 'bad' / 'vendor').write_text(
                '0x10de' + ' ' * hw.MAX_PCI_ATTRIBUTE_TEXT, encoding='ascii')
            result = linux_display_devices(root)
            self.assertEqual(result['status'], 'partial')
            self.assertEqual(len(result['devices']), 1)
            self.assertEqual(result['devices'][0]['vendor_id'], '0x10de')

    @unittest.skipUnless(os.name == 'posix', 'A fixture sysfs requer nomes PCI POSIX')
    def test_pci_device_number_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for address in ('0000:01:1f.7', '0000:01:20.0', '0000:01:ff.0'):
                entry = root / address
                entry.mkdir()
                for key, value in {'class': '0x030000', 'vendor': '0x10de',
                                   'device': '0x1234'}.items():
                    (entry / key).write_text(value, encoding='ascii')
            result = linux_display_devices(root)
            self.assertEqual(result['status'], 'partial')
            self.assertEqual([d['pci_address'] for d in result['devices']],
                             ['0000:01:1f.7', None, None])

    def test_pci_enumeration_is_bounded_before_attribute_reads(self):
        class Entries:
            def __init__(self):
                self.read = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.closed = True

            def __iter__(self):
                return self

            def __next__(self):
                self.read += 1
                if self.read > 4:
                    raise AssertionError('enumeração excessiva')
                return type('Entry', (), {'path': str(self.read)})()

        entries = Entries()
        with patch.object(hw, 'MAX_PCI_ENTRIES', 3), \
             patch.object(hw.os, 'scandir', return_value=entries), \
             patch.object(hw, 'read_bounded_ascii') as read:
            self.assertEqual(linux_display_devices(Path('fixture')),
                             {'status': 'invalid', 'devices': []})
            read.assert_not_called()
        self.assertEqual(entries.read, 4)
        self.assertTrue(entries.closed)

    def test_pci_unsorted_enumeration_preserves_read_order_and_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('third', 'first', 'second'):
                entry = root / name
                entry.mkdir()
                for key, value in {'class': '0x030000', 'vendor': '0x10de',
                                   'device': {'first': '0x0001', 'second': '0x0002',
                                              'third': '0x0003'}[name]}.items():
                    (entry / key).write_text(value, encoding='ascii')
            with os.scandir(root) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.path, reverse=True)

            class Enumeration:
                def __enter__(self):
                    return iter(entries)

                def __exit__(self, *args):
                    pass

            with patch.object(hw.os, 'scandir', return_value=Enumeration()), \
                 patch.object(hw, 'read_bounded_ascii', wraps=hw.read_bounded_ascii) as read:
                result = linux_display_devices(root)
            self.assertEqual(result['status'], 'partial')
            self.assertEqual([device['device_id'] for device in result['devices']],
                             ['0x0001', '0x0002', '0x0003'])
            self.assertEqual([call.args[0].parent.name for call in read.call_args_list
                              if call.args[0].name == 'class'],
                             ['first', 'second', 'third'])

    def test_pci_enumeration_failure_never_reads_partial_prefix(self):
        class Enumeration:
            def __enter__(self):
                def entries():
                    yield type('Entry', (), {'path': 'first'})()
                    raise OSError('fixture')
                return entries()

            def __exit__(self, *args):
                pass

        with patch.object(hw.os, 'scandir', return_value=Enumeration()), \
             patch.object(hw, 'read_bounded_ascii') as read:
            self.assertEqual(linux_display_devices(Path('fixture')),
                             {'status': 'unavailable', 'devices': []})
            read.assert_not_called()

    def test_pci_display_count_exact_limit_and_excess(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('first', 'second', 'network'):
                entry = root / name
                entry.mkdir()
                kind = '0x020000' if name == 'network' else '0x030000'
                for key, value in {'class': kind, 'vendor': '0x10de',
                                   'device': '0x1234'}.items():
                    (entry / key).write_text(value, encoding='ascii')
            with patch.object(hw, 'MAX_PCI_ENTRIES', 3), \
                 patch.object(hw, 'MAX_DISPLAY_DEVICES', 2):
                result = linux_display_devices(root)
                self.assertEqual(len(result['devices']), 2)
                self.assertEqual(result['status'], 'partial')
            with patch.object(hw, 'MAX_DISPLAY_DEVICES', 1):
                self.assertEqual(linux_display_devices(root),
                                 {'status': 'invalid', 'devices': []})

    @unittest.skipUnless(os.name == 'posix', 'A fixture sysfs requer nomes PCI POSIX')
    def test_duplicate_normalised_pci_address_invalidates_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for address in ('0000:0A:00.0', '0000:0a:00.0'):
                entry = root / address
                if entry.exists():
                    self.skipTest('filesystem sem distinção entre maiúsculas e minúsculas')
                entry.mkdir()
                for key, value in {'class': '0x030000', 'vendor': '0x10de',
                                   'device': '0x1234'}.items():
                    (entry / key).write_text(value, encoding='ascii')
            self.assertEqual(linux_display_devices(root),
                             {'status': 'invalid', 'devices': []})

    def test_missing_display_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(linux_display_devices(Path(directory) / 'missing'),
                             {'status': 'unavailable', 'devices': []})

    def test_unknown_platform(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Unknown'):
            result = inventory()
        self.assertEqual(result['memory']['status'], 'unsupported')
        self.assertEqual(result['cpu_topology']['status'], 'unsupported')
        self.assertEqual(result['pci_display']['status'], 'unsupported')
        self.assertFalse(result['compute_capabilities_verified'])

    def test_windows_probe_failure(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Windows'), \
             patch('scripts.hardware_inventory.windows_memory', side_effect=OSError):
            result = inventory()
        self.assertEqual(result['memory']['status'], 'unavailable')
        self.assertIsNone(result['memory']['total_bytes'])

    def test_windows_memory_distinguishes_invalid_and_unavailable(self):
        for success, total, available, expected in (
                (False, 1024, 512, 'unavailable'),
                (True, 0, 0, 'invalid'),
                (True, 1024, 2048, 'invalid'),
                (True, 1024, 0, 'observed'),
                (True, 1024, 512, 'observed')):
            with self.subTest(success=success, total=total, available=available):
                def query(pointer):
                    pointer._obj.total_phys = total
                    pointer._obj.avail_phys = available
                    return success

                with patch('ctypes.WinDLL', create=True) as dll, \
                     patch.object(hw.platform, 'system', return_value='Windows'), \
                     patch.object(hw.graphics_inventory, 'windows_displays', return_value={'status': 'observed', 'devices': []}), \
                     patch.object(hw.cpu_topology, 'inventory', return_value={}):
                    dll.return_value.GlobalMemoryStatusEx.side_effect = query
                    memory = inventory()['memory']
                self.assertEqual(memory['status'], expected)
                self.assertEqual(memory['total_bytes'], total if expected == 'observed' else None)
                self.assertEqual(memory['available_bytes'], available if expected == 'observed' else None)

    def test_malformed_memory_fields_are_not_missing(self):
        for invalid in ('MemAvailable: 4 MB', 'MemAvailable: -1 kB',
                        'MemAvailable: invalid kB', 'MemAvailable: １ kB',
                        'MemAvailable: 1 kB\nMemAvailable: invalid kB'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_meminfo('MemTotal: 1024 kB\n' + invalid)

    def test_malformed_known_memory_keys_are_not_absence(self):
        for field in ('MemAvailable', 'MemTotal'):
            for suffix in (' : 512 kB', ' 512 kB', '', '=512 kB', ';512 kB',
                           ',512 kB', '|512 kB', '/512 kB', ' = 512 kB'):
                row = field + suffix
                with self.subTest(row=row), self.assertRaises(ValueError):
                    parse_meminfo('MemTotal: 1024 kB\n' + row)
        with self.assertRaises(ValueError):
            parse_meminfo('MemTotal: 1024 kB\n MemAvailable: 512 kB')
        for unknown in ('MemAvailableExtra', 'MemAvailable_Extra', 'MemAvailable(extra)',
                        'MemTotalExtra'):
            with self.subTest(unknown=unknown):
                self.assertIsNone(parse_meminfo(f'MemTotal: 1024 kB\n{unknown}: 1 kB')
                                  ['available_bytes'])

    def test_linux_memory_distinguishes_missing_and_malformed_delimiters(self):
        for suffix, expected in (
                ('', {'status': 'partial', 'total_bytes': 1048576, 'available_bytes': None}),
                ('\nMemAvailable=512 kB', {'status': 'invalid', 'total_bytes': None,
                                           'available_bytes': None}),
                ('\nMemAvailable: 0 kB', {'status': 'observed', 'total_bytes': 1048576,
                                         'available_bytes': 0})):
            with self.subTest(suffix=suffix), \
                 patch.object(hw.platform, 'system', return_value='Linux'), \
                 patch.object(hw, 'read_bounded_ascii', return_value='MemTotal: 1024 kB' + suffix), \
                 patch.object(hw, 'linux_display_devices', return_value={'status': 'observed', 'devices': []}), \
                 patch.object(hw.cpu_topology, 'inventory', return_value={}), \
                 patch.object(hw, 'cpu_inventory', return_value={}), \
                 patch.object(hw, 'storage_inventory', return_value={}):
                self.assertEqual(inventory()['memory'], expected)

    def test_memory_line_endings_are_not_control_separators(self):
        for separator in ('\v', '\f', '\x1c', '\r', '\x85', '\u2028'):
            with self.subTest(separator=repr(separator)), self.assertRaises(ValueError):
                parse_meminfo('MemTotal: 1024 kB' + separator + 'MemAvailable: 512 kB')
        for separator in ('\n', '\r\n'):
            with self.subTest(separator=repr(separator)):
                self.assertEqual(parse_meminfo('MemTotal: 1024 kB' + separator
                                              + 'MemAvailable: 512 kB')['available_bytes'],
                                 524288)

    def test_memory_reader_preserves_invalid_separator(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'meminfo'
            path.write_bytes(b'MemTotal: 1024 kB\rMemAvailable: 512 kB')
            data = hw.read_bounded_ascii(path, hw.MAX_MEMINFO_TEXT)
            self.assertIn('\r', data)
            with self.assertRaises(ValueError):
                parse_meminfo(data)

    def test_cpu_count_disagreement_does_not_publish_inconsistent_pair(self):
        for process_count, affinity, expected in (
                (8, {0, 1}, (None, None, None)),
                (None, set(range(8)), (None, None, None)),
                (4, {0, 1}, (4, 4, 'os.process_cpu_count')),
                (None, {0, 1}, (4, 2, 'os.sched_getaffinity'))):
            with self.subTest(process_count=process_count, affinity=affinity), \
                 patch.object(hw, 'cpu_count_override_possible', return_value=False), \
                 patch.object(hw.os, 'cpu_count', return_value=4), \
                 patch.object(hw.os, 'process_cpu_count', return_value=process_count, create=True), \
                 patch.object(hw.os, 'sched_getaffinity', return_value=affinity, create=True):
                cpu = hw.cpu_inventory()
                self.assertEqual((cpu['logical_count'], cpu['process_logical_count'],
                                  cpu['process_count_source']), expected)

    def test_memory_overflow(self):
        with self.assertRaises(ValueError):
            parse_meminfo('MemTotal: 18446744073709551616 kB')

    def test_cpu_override_skips_configured_counts(self):
        for affinity, expected, source in (
                ({0, 2}, 2, 'os.sched_getaffinity'),
                (OSError(), None, None)):
            with self.subTest(affinity=affinity), \
                 patch.object(hw, 'cpu_count_override_possible', return_value=True), \
                 patch.object(hw.os, 'cpu_count', return_value=9999) as logical, \
                 patch.object(hw.os, 'process_cpu_count', return_value=9999, create=True) as process, \
                 patch.object(hw.os, 'sched_getaffinity', create=True) as probe:
                if isinstance(affinity, OSError):
                    probe.side_effect = affinity
                else:
                    probe.return_value = affinity
                self.assertEqual(hw.cpu_inventory(), {
                    'logical_count': None, 'process_logical_count': expected,
                    'process_count_source': source})
                logical.assert_not_called()
                process.assert_not_called()
                probe.assert_called_once_with(0)

    def test_cpu_override_configuration(self):
        for version, options, ignore, environment, expected in (
                ((3, 12), {'cpu_count': '4'}, False, '4', False),
                ((3, 13), {'cpu_count': '4'}, True, '', True),
                ((3, 13), {'cpu_count': 'default'}, False, '4', False),
                ((3, 13), {}, False, '4', True),
                ((3, 13), {}, True, '4', False),
                ((3, 13), {}, False, 'default', False),
                ((3, 13), {}, False, '', False)):
            with self.subTest(version=version, options=options, ignore=ignore, environment=environment), \
                 patch.object(hw.sys, 'version_info', version), \
                 patch.object(hw.sys, '_xoptions', options), \
                 patch.object(hw.sys, 'flags', type('Flags', (), {'ignore_environment': ignore})()), \
                 probe_environment(PYTHON_CPU_COUNT=environment):
                self.assertEqual(hw.cpu_count_override_possible(), expected)

    @unittest.skipUnless(sys.version_info >= (3, 13), 'substituição de CPU introduzida no Python 3.13')
    def test_real_interpreter_cpu_override(self):
        # Exercita o interpretador real sem lançar cargas ou publicar o ambiente.
        script = ('import json; from scripts.hardware_inventory import cpu_inventory; '
                  'print(json.dumps(cpu_inventory()))')
        root = Path(__file__).resolve().parents[1]
        for args, env in (
                (['-X', 'cpu_count=123456'], dict(os.environ)),
                ([], dict(os.environ, PYTHON_CPU_COUNT='123456'))):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, *args, '-c', script],
                                        cwd=root, env=env, capture_output=True,
                                        text=True, timeout=15, check=True)
                cpu = json.loads(result.stdout)
                self.assertIsNone(cpu['logical_count'])
                self.assertIn(cpu['process_count_source'], (None, 'os.sched_getaffinity'))
                if cpu['process_count_source'] is None:
                    self.assertIsNone(cpu['process_logical_count'])

    def test_cpu_count_probe_failure(self):
        with patch('scripts.hardware_inventory.os.cpu_count', side_effect=OSError), \
             patch('scripts.hardware_inventory.platform.system', return_value='Unknown'), \
             patch('scripts.hardware_inventory.os.process_cpu_count', return_value=None, create=True), \
             patch('scripts.hardware_inventory.os.sched_getaffinity', return_value={0, 1}, create=True):
            result = inventory()
        self.assertIsNone(result['cpu']['logical_count'])
        self.assertEqual(result['cpu']['process_logical_count'], 2)
        self.assertEqual(result['cpu']['process_count_source'], 'os.sched_getaffinity')

    def test_cpu_counts_respect_summary_boundary_and_fallback(self):
        from scripts.hardware_summary import validate_inventory

        maximum = hw.MAX_BYTES
        for logical, process, affinity, expected in (
                (maximum, maximum, {0, 1}, (maximum, maximum, 'os.process_cpu_count')),
                (maximum + 1, 4, {0, 1}, (None, 4, 'os.process_cpu_count')),
                (8, maximum + 1, {0, 1}, (8, 2, 'os.sched_getaffinity')),
                (maximum + 1, maximum + 1, {0, 1}, (None, 2, 'os.sched_getaffinity')),
                (8, maximum + 1, OSError(), (8, None, None))):
            with self.subTest(logical=logical, process=process), \
                 patch.object(hw, 'cpu_count_override_possible', return_value=False), \
                 patch.object(hw.platform, 'system', return_value='Unknown'), \
                 patch.object(hw.os, 'cpu_count', return_value=logical), \
                 patch.object(hw.os, 'process_cpu_count', return_value=process, create=True), \
                 patch.object(hw.os, 'sched_getaffinity', create=True) as probe, \
                 patch.object(hw, 'storage_inventory', return_value={
                     'scope': 'working_directory', 'status': 'unavailable',
                     'total_bytes': None, 'used_bytes': None, 'available_bytes': None}):
                if isinstance(affinity, OSError):
                    probe.side_effect = affinity
                else:
                    probe.return_value = affinity
                data = inventory()
                cpu = data['cpu']
                self.assertEqual((cpu['logical_count'], cpu['process_logical_count'],
                                  cpu['process_count_source']), expected)
                self.assertEqual(validate_inventory(data)['cpu'], cpu)
                if expected[2] == 'os.process_cpu_count':
                    probe.assert_not_called()
                else:
                    probe.assert_called_once_with(0)

    def test_cpu_invalid_counts(self):
        with patch('scripts.hardware_inventory.platform.system', return_value='Unknown'), \
             patch('scripts.hardware_inventory.os.cpu_count', return_value=False), \
             patch('scripts.hardware_inventory.os.process_cpu_count', return_value=0, create=True), \
             patch('scripts.hardware_inventory.os.sched_getaffinity', side_effect=OSError, create=True):
            result = inventory()
        self.assertIsNone(result['cpu']['logical_count'])
        self.assertIsNone(result['cpu']['process_logical_count'])

    @unittest.skipUnless(os.name == 'posix', 'PCI address and symlink fixture requires POSIX')
    def test_distinct_pci_addresses_and_driver(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for address in ('0000:01:00.0', '0000:02:00.0'):
                device = root / address
                device.mkdir()
                for name, value in {'class': '0x030000', 'vendor': '0x10de', 'device': '0x1234'}.items():
                    (device / name).write_text(value, encoding='ascii')
            (root / '0000:01:00.0' / 'driver').symlink_to('../../drivers/example_driver')
            result = linux_display_devices(root)
            self.assertEqual(result['status'], 'observed')
            self.assertEqual([d['pci_address'] for d in result['devices']],
                             ['0000:01:00.0', '0000:02:00.0'])
            self.assertEqual([d['driver'] for d in result['devices']], ['example_driver', None])

    @unittest.skipUnless(os.name == 'posix', 'A fixture sysfs requer nomes PCI POSIX')
    def test_amd_unknown_driver_preserves_pci_but_marks_graphics_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / '0000:01:00.0'
            entry.mkdir()
            for name, value in {'class': '0x030000', 'vendor': '0x1002',
                                'device': '0x1234'}.items():
                (entry / name).write_text(value, encoding='ascii')
            # Um contador presente não basta para autorizar a sua interpretação.
            (entry / 'mem_info_vram_total').write_text('8192', encoding='ascii')
            pci = linux_display_devices(root)
            self.assertEqual(pci['status'], 'observed')
            self.assertIsNone(pci['devices'][0]['driver'])
            result = hw.graphics_inventory.linux_graphics(pci, root)
            self.assertEqual(result['status'], 'partial')
            self.assertEqual(result['devices'][0]['vram_status'], 'unavailable')
            self.assertIsNone(result['devices'][0]['vram_total_bytes'])
            (entry / 'driver').symlink_to('../../drivers/amdgpu')
            pci = linux_display_devices(root)
            result = hw.graphics_inventory.linux_graphics(pci, root)
            self.assertEqual(result['status'], 'observed')
            self.assertEqual(result['devices'][0]['vram_status'], 'observed')
            self.assertEqual(result['devices'][0]['vram_total_bytes'], 8192)

    def test_real_memory_supported_platform(self):
        if platform.system() not in ('Windows', 'Linux'):
            self.skipTest('memory probe not supported on this OS')
        result = inventory()['memory']
        self.assertEqual(result['status'], 'observed')
        self.assertGreater(result['total_bytes'], 0)
        self.assertIsNotNone(result['available_bytes'])

    @unittest.skipUnless(platform.system() == 'Windows', 'real Windows CIM probe')
    def test_real_windows_graphics_probe(self):
        result = inventory()['graphics']
        self.assertIn(result['status'], ('observed', 'partial'))
        self.assertIsInstance(result['devices'], list)
        for device in result['devices']:
            self.assertIsNone(device['vram_total_bytes'])

    def test_cli_json(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/hardware_inventory.py'
        result = subprocess.run([sys.executable, str(script)], capture_output=True,
                                text=True, timeout=30, check=True)
        self.assertFalse(json.loads(result.stdout)['compute_capabilities_verified'])

    def test_real_inventory_serializable(self):
        result = json.loads(json.dumps(inventory()))
        self.assertEqual(result['schema_version'], 6)
        self.assertFalse(result['compute_capabilities_verified'])
        self.assertIn(result['cpu_topology']['status'], ('observed', 'partial', 'invalid', 'unavailable', 'unstable', 'unsupported'))
        self.assertIn(result['graphics']['status'], ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'))
        total = result['memory']['total_bytes']
        available = result['memory']['available_bytes']
        if total is not None and available is not None:
            self.assertLessEqual(available, total)


if __name__ == '__main__':
    unittest.main()
