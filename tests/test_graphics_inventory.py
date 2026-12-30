import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import graphics_inventory as graphics, probe_capture


def payload(rows):
    return json.dumps(rows, ensure_ascii=False).encode('utf-8')


class GraphicsTests(unittest.TestCase):
    def test_windows_pci_rejects_empty_or_repeated_components(self):
        prefix = r'PCI\VEN_10DE&DEV_1234'
        good = {'Name': 'Adaptador', 'DriverVersion': '1.0',
                'PNPDeviceID': prefix + r'&SUBSYS_12345678&REV_01\4&PRIVATE&0'}
        for suffix in ('&', '\\', '&&REV_01', '&REV_01&', '&\\PRIVATE',
                       r'\\PRIVATE', r'\PRIVATE\EXTRA', '&dev_4567',
                       r'&REV_02&Ven_1234\PRIVATE', '&DEV_1234'):
            with self.subTest(suffix=suffix):
                bad = {**good, 'PNPDeviceID': prefix + suffix}
                result = graphics.parse_windows_displays(payload([good, bad]))
                self.assertEqual(result['status'], 'partial')
                first, second = result['devices']
                self.assertEqual((first['vendor_id'], first['device_id']), ('0x10de', '0x1234'))
                self.assertIsNone(second['vendor_id'])
                self.assertIsNone(second['device_id'])
                self.assertNotIn('PRIVATE', json.dumps(result))

    def test_windows_pci_instance_is_opaque(self):
        row = {'Name': 'Adaptador', 'DriverVersion': '1.0',
               'PNPDeviceID': r'pci\ven_10de&dev_abcd\PRIVATE&DEV_4567'}
        result = graphics.parse_windows_displays(payload([row]))
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(result['devices'][0]['device_id'], '0xabcd')
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_windows_pci_ids_without_instance_identifier(self):
        result = graphics.parse_windows_displays(payload([
            {'Name': 'Adaptador', 'DriverVersion': '1.2.3',
             'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234&SUBSYS_0000\PRIVATE',
             'AdapterRAM': 4294967295}]))
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(result['devices'][0]['vendor_id'], '0x10de')
        self.assertEqual(result['devices'][0]['device_id'], '0x1234')
        self.assertIsNone(result['devices'][0]['vram_total_bytes'])
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_windows_non_pci_and_duplicate_names(self):
        result = graphics.parse_windows_displays(payload([
            {'Name': 'Virtual', 'PNPDeviceID': 'ROOT\\ABC'}, {'Name': 'Virtual'}]))
        self.assertEqual([x['ordinal'] for x in result['devices']], [0, 1])
        self.assertTrue(all(x['vendor_id'] is None for x in result['devices']))

    def test_windows_incomplete_metadata_not_observed(self):
        complete = {'Name': 'Adaptador', 'DriverVersion': '1.2.3',
                    'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234'}
        for key, value in (('DriverVersion', None), ('DriverVersion', ''),
                           ('PNPDeviceID', None), ('PNPDeviceID', 123),
                           ('PNPDeviceID', r'PCI\VEN_ZZZZ&DEV_1234')):
            with self.subTest(key=key, value=value):
                # Usar instâncias distintas para isolar a validação de metadados.
                row = {**complete, 'PNPDeviceID': r'PCI\VEN_10DE&DEV_5678', key: value}
                result = graphics.parse_windows_displays(payload([complete, row]))
                self.assertEqual(result['status'], 'partial')
                self.assertEqual(len(result['devices']), 2)

    def test_windows_non_pci_with_complete_metadata_is_observed(self):
        row = {'Name': 'Virtual', 'DriverVersion': '1.0',
               'PNPDeviceID': r'ROOT\VIRTUAL'}
        result = graphics.parse_windows_displays(payload([row]))
        self.assertEqual(result['status'], 'observed')
        self.assertIsNone(result['devices'][0]['vendor_id'])

    def test_windows_duplicate_instance_rejected_without_exposing_identity(self):
        row = {'Name': 'Adaptador', 'DriverVersion': '1.2.3',
               'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234\PRIVATE'}
        for identity in (row['PNPDeviceID'], row['PNPDeviceID'].lower(),
                         ' ' + row['PNPDeviceID'] + ' '):
            with self.subTest(identity=identity), self.assertRaises(ValueError) as error:
                graphics.parse_windows_displays(payload([row, {**row, 'PNPDeviceID': identity}]))
            self.assertNotIn('PRIVATE', str(error.exception))

    def test_windows_invalid_instance_does_not_publish_pci_ids(self):
        for suffix in ('\\' + 'x' * 300, '\\PRIVATE\n'):
            row = {'Name': 'Adaptador', 'DriverVersion': '1.0',
                   'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234' + suffix}
            result = graphics.parse_windows_displays(payload([row]))
            self.assertEqual(result['status'], 'partial')
            self.assertIsNone(result['devices'][0]['vendor_id'])
            self.assertIsNone(result['devices'][0]['device_id'])

    def test_windows_pnp_invalid_identity_does_not_publish_pci_ids(self):
        prefix = r'PCI\VEN_10DE&DEV_1234\PRIVATE'
        valid = {'Name': 'Adaptador', 'DriverVersion': '1.0', 'PNPDeviceID': prefix}
        for identity in (prefix + 'K', prefix + ',X', prefix + ' X',
                         prefix + 'x' * (200 - len(prefix)),
                         r'ROOT\VIRTUAL,INVALID'):
            with self.subTest(identity=identity):
                result = graphics.parse_windows_displays(payload([
                    valid, {**valid, 'PNPDeviceID': identity}]))
                self.assertEqual(result['status'], 'partial')
                self.assertEqual(result['devices'][0]['vendor_id'], '0x10de')
                self.assertIsNone(result['devices'][1]['vendor_id'])
                self.assertIsNone(result['devices'][1]['device_id'])
                self.assertNotIn('PRIVATE', json.dumps(result))

    def test_windows_pnp_boundary_and_unicode_display_name_preserved(self):
        prefix = r'PCI\VEN_10DE&DEV_1234\PRIVATE'
        identity = prefix + 'x' * (199 - len(prefix))
        row = {'Name': 'Adaptador gráfico — versão α', 'DriverVersion': '1.0',
               'PNPDeviceID': ' ' + identity.lower() + ' '}
        result = graphics.parse_windows_displays(payload([row]))
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(result['devices'][0]['name'], row['Name'])
        self.assertEqual(result['devices'][0]['vendor_id'], '0x10de')
        self.assertEqual(result['devices'][0]['device_id'], '0x1234')
        self.assertNotIn('private', json.dumps(result))

    def test_windows_distinct_instances_with_same_model_preserved(self):
        first = {'Name': 'Adaptador', 'DriverVersion': '1.2.3',
                 'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234\FIRST'}
        second = {**first, 'PNPDeviceID': r'PCI\VEN_10DE&DEV_1234\SECOND'}
        result = graphics.parse_windows_displays(payload([first, second]))
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(len(result['devices']), 2)

    def test_windows_invalid_records(self):
        result = graphics.parse_windows_displays(payload([None, {'Name': '\n'}]))
        self.assertEqual(result['status'], 'partial')
        self.assertIsNone(result['devices'][0]['name'])

    def test_windows_invalid_payload(self):
        for data in (b'{}', b'null', b'bad', b'\xff', b'[' + b'0,' * 600000 + b'0]'):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                graphics.parse_windows_displays(data)

    def test_windows_empty_inventory(self):
        self.assertEqual(graphics.parse_windows_displays(b'[]'), {'status': 'observed', 'devices': []})

    def test_windows_reader_preparation_failure_is_unavailable(self):
        # Exercita o caminho real de captura, sem iniciar PowerShell.
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(probe_capture.threading, 'Thread', side_effect=RuntimeError), \
             patch.object(probe_capture.subprocess, 'Popen') as start:
            self.assertEqual(graphics.windows_displays(),
                             {'status': 'unavailable', 'devices': []})
            start.assert_not_called()

    def test_windows_command_failure(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics, 'capture_probe', side_effect=subprocess.TimeoutExpired('fixed', 15)):
            self.assertEqual(graphics.windows_displays()['status'], 'unavailable')

    def test_windows_command_is_fixed_and_no_shell(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics, 'capture_probe', return_value=b'[]') as run:
            self.assertEqual(graphics.windows_displays()['status'], 'observed')
            args, kwargs = run.call_args
            self.assertEqual(args[0][-1], graphics.WINDOWS_QUERY)
            self.assertEqual(kwargs['max_bytes'], graphics.MAX_OUTPUT)
            self.assertEqual(kwargs['cwd'], Path('system/WindowsPowerShell/v1.0'))
            self.assertEqual(kwargs['timeout'], 15)

    def test_windows_excess_response_is_invalid(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics, 'capture_probe', side_effect=ValueError):
            self.assertEqual(graphics.windows_displays()['status'], 'invalid')

    def test_windows_invalid_response(self):
        with patch.object(graphics, 'windows_system_directory', return_value=Path('system')), \
             patch.object(graphics, 'capture_probe', return_value=b'bad'):
            self.assertEqual(graphics.windows_displays()['status'], 'invalid')

    @unittest.skipUnless(os.name == 'posix', 'A fixture sysfs requer nomes PCI POSIX')
    def test_amd_vram_64_bit_and_invalid(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
            directory = root / device['pci_address']
            directory.mkdir()
            self.assertEqual(graphics.linux_vram(device, root)['vram_status'], 'unavailable')
            path = directory / 'mem_info_vram_total'
            path.write_text(str(8 * 1024 ** 3), encoding='ascii')
            self.assertEqual(graphics.linux_vram(device, root), {'vram_status': 'observed', 'vram_total_bytes': 8589934592})
            for value in ('0', '-1', '8 GB', str(1 << 64)):
                path.write_text(value, encoding='ascii')
                self.assertEqual(graphics.linux_vram(device, root)['vram_status'], 'invalid')

    def test_amd_vram_portable_numeric_validation(self):
        # Exercita o leitor real sem criar nomes PCI inválidos no Windows.
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
        for value, expected in (('8589934592', 8589934592), (str((1 << 64) - 1), (1 << 64) - 1),
                                ('0', None), ('-1', None), ('8 GB', None), (str(1 << 64), None)):
            with self.subTest(value=value), patch.object(graphics.Path, 'open', return_value=io.StringIO(value)) as read:
                result = graphics.linux_vram(device, Path('.'))
                self.assertEqual(result['vram_total_bytes'], expected)
                self.assertEqual(result['vram_status'], 'observed' if expected is not None else 'invalid')
                read.assert_called_once_with('r', encoding='ascii', newline='')

    def test_amd_vram_rejects_controls_and_extra_lines(self):
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
        for value, expected in (
                ('8192\r', None), ('8192\v', None), ('8192\f', None),
                ('8192\x1c', None), ('8192\n\n', None), ('\n8192', None),
                ('8192', 8192), ('8192\n', 8192), ('8192\r\n', 8192),
                (' \t8192\t ', 8192)):
            with self.subTest(value=repr(value)), \
                 patch.object(graphics.Path, 'open', return_value=io.StringIO(value)) as read:
                self.assertEqual(graphics.linux_vram(device, Path('.')), {
                    'vram_status': 'observed' if expected is not None else 'invalid',
                    'vram_total_bytes': expected})
                read.assert_called_once_with('r', encoding='ascii', newline='')

    def test_amd_vram_portable_read_errors(self):
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
        for error, expected in ((PermissionError(), 'unavailable'), (UnicodeError(), 'invalid')):
            with self.subTest(error=type(error)), patch.object(graphics.Path, 'open', side_effect=error):
                self.assertEqual(graphics.linux_vram(device, Path('.')),
                                 {'vram_status': expected, 'vram_total_bytes': None})

    def test_amd_vram_rejects_oversized_raw_value(self):
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
        class TrackedStream(io.StringIO):
            def read(self, size=-1):
                self.requested = size
                return super().read(size)
        stream = TrackedStream('1' + ' ' * graphics.MAX_VRAM_TEXT)
        with patch.object(graphics.Path, 'open', return_value=stream):
            self.assertEqual(graphics.linux_vram(device, Path('.')),
                             {'vram_status': 'invalid', 'vram_total_bytes': None})
        self.assertEqual(stream.requested, graphics.MAX_VRAM_TEXT + 1)
        self.assertTrue(stream.closed)

    def test_windows_duplicate_json_fields_rejected(self):
        with self.assertRaises(ValueError):
            graphics.parse_windows_displays(b'[{"Name":"first","Name":"second"}]')

    def test_windows_nonstandard_json_constants_rejected(self):
        for value in (b'NaN', b'Infinity', b'-Infinity'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                graphics.parse_windows_displays(b'[{"Name":"Adapter","DriverVersion":' + value + b'}]')

    def test_amd_unknown_driver_is_unavailable_without_read(self):
        for device in (
                {'vendor_id': '0x1002', 'driver': None, 'pci_address': '0000:01:00.0'},
                {'vendor_id': '0x1002', 'pci_address': '0000:01:00.0'}):
            with self.subTest(device=device), patch.object(graphics.Path, 'open') as read:
                self.assertEqual(graphics.linux_vram(device, Path('.')),
                                 {'vram_status': 'unavailable', 'vram_total_bytes': None})
                read.assert_not_called()

    def test_known_other_driver_and_non_amd_are_unsupported(self):
        for vendor, driver in (('0x1002', 'radeon'), ('0x10de', None),
                               ('0x8086', 'i915')):
            with self.subTest(vendor=vendor, driver=driver), \
                 patch.object(graphics.Path, 'open') as read:
                self.assertEqual(graphics.linux_vram(
                    {'vendor_id': vendor, 'driver': driver}, Path('.')),
                    {'vram_status': 'unsupported', 'vram_total_bytes': None})
                read.assert_not_called()

    def test_non_amd_no_vram_inference(self):
        result = graphics.linux_vram({'vendor_id': '0x10de', 'driver': 'nvidia'}, Path('.'))
        self.assertEqual(result, {'vram_status': 'unsupported', 'vram_total_bytes': None})

    def test_invalid_address_no_read(self):
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '../escape'}
        with patch.object(graphics.Path, 'open') as read:
            self.assertEqual(graphics.linux_vram(device, Path('.'))['vram_status'], 'invalid')
            read.assert_not_called()

    def test_pci_device_number_boundary_before_vram_read(self):
        for address in ('0000:01:20.0', '0000:01:ff.0'):
            device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': address}
            with self.subTest(address=address), patch.object(graphics.Path, 'open') as read:
                self.assertEqual(graphics.linux_vram(device, Path('.')),
                                 {'vram_status': 'invalid', 'vram_total_bytes': None})
                read.assert_not_called()
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu',
                  'pci_address': '0000:01:1f.7'}
        with patch.object(graphics.Path, 'open', return_value=io.StringIO('8192')):
            self.assertEqual(graphics.linux_vram(device, Path('.')),
                             {'vram_status': 'observed', 'vram_total_bytes': 8192})

    def test_linux_vram_failure_marks_aggregate_partial(self):
        device = {'vendor_id': '0x1002', 'driver': 'amdgpu', 'pci_address': '0000:01:00.0'}
        pci = {'status': 'observed', 'devices': [device]}
        for vram_status in ('unavailable', 'invalid', 'unsupported', 'observed'):
            with self.subTest(vram_status=vram_status), patch.object(graphics, 'linux_vram', return_value={
                    'vram_status': vram_status, 'vram_total_bytes': 8192 if vram_status == 'observed' else None}):
                result = graphics.linux_graphics(pci, Path('.'))
                self.assertEqual(result['status'], 'partial' if vram_status in ('unavailable', 'invalid') else 'observed')
                self.assertEqual(result['devices'][0]['vram_status'], vram_status)

    def test_linux_aggregation_preserves_status(self):
        pci = {'status': 'partial', 'devices': [{'vendor_id': '0x8086', 'driver': 'i915'}]}
        self.assertEqual(graphics.linux_graphics(pci, Path('.')), {'status': 'partial', 'devices': [
            {'vendor_id': '0x8086', 'driver': 'i915', 'vram_status': 'unsupported', 'vram_total_bytes': None}]})
