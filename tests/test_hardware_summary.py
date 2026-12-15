"""Provas do consumidor local, com inventários sintéticos sem acesso a hardware."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import hardware_compare, hardware_inventory

from scripts.hardware_summary import MAX_INPUT, parse_report, validate_summary


def fixture():
    return {
        'schema_version': 6,
        'compute_capabilities_verified': False,
        'cpu': {'logical_count': 8, 'process_logical_count': 4,
                'process_count_source': 'os.process_cpu_count'},
        'cpu_topology': {'status': 'observed', 'online_logical_count': 8,
                         'reported_core_group_count': 4},
        'memory': {'status': 'observed', 'total_bytes': 1024, 'available_bytes': 0},
        'storage': {'scope': 'working_directory', 'status': 'observed',
                    'total_bytes': 100, 'used_bytes': 90, 'available_bytes': 5},
        'graphics': {'status': 'partial', 'devices': [
            {'vram_status': 'observed', 'vram_total_bytes': 8192},
            {'vram_status': 'unavailable', 'vram_total_bytes': None},
        ]},
    }


def render(data):
    return parse_report(json.dumps(data).encode('utf-8'))


class HardwareSummaryTests(unittest.TestCase):
    def test_observed_values_and_unknown_are_distinct(self):
        report = render(fixture())
        self.assertIn('lógicas 8; observáveis ao processo 4', report)
        self.assertIn('grupos reportados 4', report)
        self.assertIn('disponível 0 bytes', report)
        self.assertIn('total 100 bytes; utilizado 90 bytes; disponível 5 bytes', report)
        self.assertIn('Gráficos (parcial): registos recebidos 2', report)
        self.assertIn('VRAM observado; total 8192 bytes', report)
        self.assertIn('VRAM indisponível; total desconhecido', report)
        self.assertIn('capacidade de cálculo não verificada', report)

    def test_process_cpu_source_is_distinct_and_explicit(self):
        for source, label in [
            ('os.process_cpu_count', 'API Python (os.process_cpu_count)'),
            ('os.sched_getaffinity', 'afinidade direta (os.sched_getaffinity)'),
            (None, 'desconhecida'),
        ]:
            with self.subTest(source=source):
                data = fixture()
                data['cpu']['process_count_source'] = source
                data['cpu']['process_logical_count'] = 4 if source else None
                report = render(data)
                self.assertIn('Fonte da contagem do processo: ' + label, report)
                self.assertIn('Valores não representam quotas ou reservas.', report)

    def test_process_rejects_unrecognised_cpu_source_without_echo(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/hardware_summary.py'
        for source in ('fixture-private-source', ['fixture-private-source'], None):
            with self.subTest(source=source):
                data = fixture()
                data['cpu']['process_count_source'] = source
                result = subprocess.run([sys.executable, str(script)],
                                        input=json.dumps(data).encode('utf-8'),
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')
                self.assertTrue(result.stderr)
                self.assertNotIn(b'fixture-private-source', result.stderr)

    def test_partial_and_unavailable_sections(self):
        data = fixture()
        data['cpu'] = {'logical_count': None, 'process_logical_count': None,
                       'process_count_source': None}
        data['cpu_topology'] = {'status': 'partial', 'online_logical_count': 8,
                                'reported_core_group_count': None}
        data['memory'] = {'status': 'partial', 'total_bytes': 1024, 'available_bytes': None}
        data['storage'] = {'scope': 'working_directory', 'status': 'invalid',
                           'total_bytes': None, 'used_bytes': None, 'available_bytes': None}
        data['graphics'] = {'status': 'unsupported', 'devices': []}
        report = render(data)
        self.assertIn('lógicas desconhecido; observáveis ao processo desconhecido', report)
        self.assertIn('Fonte da contagem do processo: desconhecida', report)
        self.assertIn('Topologia (parcial): online 8; grupos reportados desconhecido', report)
        self.assertIn('RAM (parcial): total 1024 bytes; disponível desconhecido', report)
        self.assertIn('Armazenamento (inválido', report)
        self.assertIn('Gráficos (não suportado): registos recebidos desconhecido', report)

    def test_topology_state_and_count_boundaries(self):
        for state, online, groups, valid in [
            ('partial', None, None, False),
            ('partial', 1, None, True),
            ('partial', 1, 1, False),
            ('invalid', None, None, True),
            ('invalid', 1, None, True),
            ('invalid', 1, 1, False),
            ('observed', 65_536, 65_536, True),
            ('observed', 65_537, 1, False),
            ('partial', 65_537, None, False),
            ('invalid', 65_537, None, False),
            ('unavailable', 1, None, False),
            ('unsupported', 1, None, False),
            ('unstable', 1, None, False),
        ]:
            with self.subTest(state=state, online=online, groups=groups):
                data = fixture()
                data['cpu_topology'] = {
                    'status': state, 'online_logical_count': online,
                    'reported_core_group_count': groups,
                }
                if valid:
                    self.assertIn('Topologia (', render(data))
                else:
                    with self.assertRaises(ValueError):
                        render(data)

    def test_process_rejects_partial_topology_without_online_count(self):
        data = fixture()
        data['cpu_topology'] = {
            'status': 'partial', 'online_logical_count': None,
            'reported_core_group_count': None,
        }
        script = Path(__file__).resolve().parents[1] / 'scripts/hardware_summary.py'
        result = subprocess.run([sys.executable, str(script)],
                                input=json.dumps(data).encode('utf-8'),
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')
        self.assertTrue(result.stderr)

    def test_empty_observation_does_not_claim_physical_absence(self):
        data = fixture()
        data['graphics'] = {'status': 'observed', 'devices': []}
        report = render(data)
        self.assertIn('registos recebidos 0', report)
        self.assertIn('não comprova ausência física', report)
        data['graphics']['status'] = 'unavailable'
        self.assertIn('registos recebidos desconhecido', render(data))

    def test_rejects_contract_and_inconsistent_values(self):
        for section, key, value in [
            (None, 'schema_version', 5), (None, 'schema_version', True),
            (None, 'compute_capabilities_verified', True),
            ('cpu', 'logical_count', True), ('cpu', 'process_logical_count', 9),
            ('cpu', 'process_count_source', None),
            ('cpu_topology', 'reported_core_group_count', 9),
            ('cpu_topology', 'status', 'invalid'),
            ('memory', 'available_bytes', 1025), ('memory', 'available_bytes', -1),
            ('memory', 'available_bytes', 1 << 64),
            ('memory', 'status', 'unavailable'), ('memory', 'status', 'partial'),
            ('storage', 'available_bytes', 11), ('storage', 'scope', 'other'),
            ('graphics', 'status', 'observed'), ('graphics', 'status', 'invalid'),
            ('graphics', 'devices', [{}] * 257),
        ]:
            with self.subTest(section=section, key=key, value=str(value)[:80]):
                data = fixture()
                target = data if section is None else data[section]
                target[key] = value
                with self.assertRaises(ValueError):
                    render(data)

    def test_rejects_malformed_and_duplicate_json(self):
        for payload in [
            b'', b'\xff', b'{}', b'[]', b'{"a":1,"a":2}', b'{"a":NaN}',
            b'[' * 2048 + b']' * 2048, b' ' * (MAX_INPUT + 1),
        ]:
            with self.subTest(length=len(payload)):
                with self.assertRaises(ValueError):
                    parse_report(payload)

    def test_vram_state_requires_consistent_value(self):
        for status, value in [('observed', None), ('observed', 0),
                              ('unsupported', 1), ('invalid', 2)]:
            data = fixture()
            data['graphics']['devices'][0] = {'vram_status': status, 'vram_total_bytes': value}
            with self.assertRaises(ValueError):
                render(data)

    def test_consumes_producer_contract_with_isolated_observations(self):
        # Exercitar a composição real do produtor, não apenas uma cópia do esquema.
        data = fixture()
        memory = {'total_bytes': 1024, 'available_bytes': 0}
        for system in ('Linux', 'Windows'):
            with self.subTest(system=system), \
                 patch.object(hardware_inventory.platform, 'system', return_value=system), \
                 patch.object(hardware_inventory.platform, 'machine', return_value='fixture'), \
                 patch.object(hardware_inventory, 'cpu_inventory', return_value=data['cpu']), \
                 patch.object(hardware_inventory.cpu_topology, 'inventory',
                              return_value=data['cpu_topology']), \
                 patch.object(hardware_inventory, 'storage_inventory', return_value=data['storage']), \
                 patch.object(hardware_inventory, 'read_bounded_ascii',
                              return_value='MemTotal: 1 kB\nMemAvailable: 0 kB\n'), \
                 patch.object(hardware_inventory, 'windows_memory', return_value=memory), \
                 patch.object(hardware_inventory, 'linux_display_devices',
                              return_value={'status': 'observed', 'devices': []}), \
                 patch.object(hardware_inventory.graphics_inventory, 'linux_graphics',
                              return_value=data['graphics']), \
                 patch.object(hardware_inventory.graphics_inventory, 'windows_displays',
                              return_value=data['graphics']):
                observed = hardware_inventory.inventory()
            self.assertEqual(render(observed), render(data))

    def test_fresh_memory_observations_follow_upgrade_and_loss(self):
        # Exercitar o produtor e ambos os consumidores sem depender de RAM real
        # do runner; 32 GiB é uma fixture, não a capacidade futura do operador.
        gib = 1024 ** 3
        data = fixture()
        memory = [
            {'total_bytes': 16 * gib, 'available_bytes': 2 * gib},
            {'total_bytes': 32 * gib, 'available_bytes': 18 * gib},
            {'total_bytes': 32 * gib, 'available_bytes': 0},
        ]
        linux = [
            f"MemTotal: {item['total_bytes'] // 1024} kB\n"
            f"MemAvailable: {item['available_bytes'] // 1024} kB\n"
            for item in memory
        ]
        for system in ('Linux', 'Windows'):
            with self.subTest(system=system), \
                 patch.object(hardware_inventory.platform, 'system', return_value=system), \
                 patch.object(hardware_inventory.platform, 'machine', return_value='fixture'), \
                 patch.object(hardware_inventory, 'cpu_inventory', return_value=data['cpu']), \
                 patch.object(hardware_inventory.cpu_topology, 'inventory',
                              return_value=data['cpu_topology']), \
                 patch.object(hardware_inventory, 'storage_inventory', return_value=data['storage']), \
                 patch.object(hardware_inventory, 'read_bounded_ascii',
                              side_effect=[*linux, OSError('fixture')]) as linux_read, \
                 patch.object(hardware_inventory, 'windows_memory',
                              side_effect=[*memory, OSError('fixture')]) as windows_read, \
                 patch.object(hardware_inventory, 'linux_display_devices',
                              return_value={'status': 'observed', 'devices': []}), \
                 patch.object(hardware_inventory.graphics_inventory, 'linux_graphics',
                              return_value=data['graphics']), \
                 patch.object(hardware_inventory.graphics_inventory, 'windows_displays',
                              return_value=data['graphics']):
                snapshots = [hardware_inventory.inventory() for _ in range(4)]
            self.assertEqual(linux_read.call_count, 4 if system == 'Linux' else 0)
            self.assertEqual(windows_read.call_count, 4 if system == 'Windows' else 0)
            for snapshot, expected in zip(snapshots, memory):
                self.assertEqual(snapshot['memory'], {'status': 'observed', **expected})
                self.assertIn(f"total {expected['total_bytes']} bytes", render(snapshot))
                self.assertIn(f"disponível {expected['available_bytes']} bytes", render(snapshot))
                self.assertIs(snapshot['compute_capabilities_verified'], False)
            self.assertEqual(snapshots[-1]['memory'], {
                'status': 'unavailable', 'total_bytes': None, 'available_bytes': None,
            })
            self.assertIn('RAM (indisponível): total desconhecido; disponível desconhecido',
                          render(snapshots[-1]))
            def compare(previous, current):
                return json.loads(hardware_compare.parse_comparison(json.dumps({
                    'schema_version': 1, 'previous': previous, 'current': current,
                }).encode('utf-8')))
            upgraded = compare(snapshots[0], snapshots[1])
            self.assertEqual(upgraded['sections']['memory']['total_bytes'], {
                'previous': 16 * gib, 'current': 32 * gib, 'state': 'changed',
            })
            exhausted = compare(snapshots[1], snapshots[2])
            self.assertEqual(exhausted['sections']['memory']['available_bytes'], {
                'previous': 18 * gib, 'current': 0, 'state': 'changed',
            })
            lost = compare(snapshots[2], snapshots[3])
            self.assertEqual(lost['sections']['memory']['available_bytes'], {
                'previous': 0, 'current': None, 'state': 'unknown',
            })
            for comparison in (upgraded, exhausted, lost):
                self.assertIs(comparison['same_host_verified'], False)
                self.assertIs(comparison['compute_capabilities_verified'], False)

    def test_process_consumes_stdin_and_never_reports_partial_success(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/hardware_summary.py'
        valid = fixture()
        invalid = copy.deepcopy(valid)
        invalid['graphics']['devices'][1]['vram_total_bytes'] = 1
        for data, expected in [(valid, 0), (invalid, 2)]:
            result = subprocess.run([sys.executable, str(script)], input=json.dumps(data).encode(),
                                    capture_output=True, timeout=15)
            self.assertEqual(result.returncode, expected)
            if expected == 0:
                self.assertEqual(result.stdout.decode('utf-8'), render(data))
                self.assertEqual(result.stderr, b'')
            else:
                self.assertEqual(result.stdout, b'')
                self.assertTrue(result.stderr)

    def test_saved_input_matches_stdin_without_waiting_for_eof(self):
        payload = json.dumps(fixture()).encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário local.json'
            path.write_bytes(payload + b' ' * (MAX_INPUT - len(payload)))
            reader, writer = os.pipe()
            try:
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.hardware_summary', '--input', str(path)],
                    cwd=Path(__file__).resolve().parents[1], stdin=reader,
                    capture_output=True, timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, render(fixture()).encode('utf-8'))
                self.assertEqual(result.stderr, b'')
            finally:
                os.close(writer)
                os.close(reader)

    def test_saved_input_rejects_bad_files_without_output(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder / 'inventário privado.json'
            for payload, code in ((None, 1), (b'{}', 2),
                                  (b' ' * (MAX_INPUT + 1), 2)):
                with self.subTest(code=code, size=len(payload) if payload else None):
                    if payload is not None:
                        path.write_bytes(payload)
                    result = subprocess.run(
                        [sys.executable, '-m', 'scripts.hardware_summary', '--input', str(path)],
                        cwd=root, input=b'{}', capture_output=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(str(path).encode('utf-8'), result.stderr)
            result = subprocess.run(
                [sys.executable, '-m', 'scripts.hardware_summary', '--input', str(folder)],
                cwd=root, input=b'{}', capture_output=True, timeout=15,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b'')

    def test_json_projection_whitelists_fields_and_preserves_units(self):
        data = fixture()
        data['host'] = 'private-host'
        data['cpu']['extra'] = 'private-cpu'
        data['storage']['path'] = 'private-path'
        data['graphics']['devices'][0]['name'] = 'private-device'
        data['graphics']['devices'][0]['pci_address'] = 'private-pci'
        payload = json.dumps(data).encode('utf-8')
        output = parse_report(payload, output_format='json')
        self.assertNotIn('private-', output)
        self.assertEqual(json.loads(output), {
            'schema_version': 1, 'inventory_schema_version': 6,
            'compute_capabilities_verified': False, 'device_identity_verified': False,
            'cpu': fixture()['cpu'], 'cpu_topology': fixture()['cpu_topology'],
            'memory': fixture()['memory'], 'storage': fixture()['storage'],
            'graphics': {'status': 'partial', 'received_records': 2,
                         'records': fixture()['graphics']['devices']},
        })
        self.assertEqual(parse_report(payload), render(fixture()))

    def test_json_projection_distinguishes_zero_unknown_and_empty(self):
        for state, expected in (('observed', 0), ('unavailable', None),
                                ('partial', 0), ('unsupported', None)):
            with self.subTest(state=state):
                data = fixture()
                data['graphics'] = {'status': state, 'devices': []}
                data['memory'].update(status='partial', available_bytes=None)
                result = json.loads(parse_report(json.dumps(data).encode('utf-8'),
                                                 output_format='json'))
                self.assertIsNone(result['memory']['available_bytes'])
                self.assertEqual(result['graphics']['received_records'], expected)
                self.assertEqual(result['graphics']['records'], [])

    def test_json_process_matches_saved_input_and_rejects_invalid_data(self):
        data = fixture()
        payload = json.dumps(data).encode('utf-8')
        expected = parse_report(payload, output_format='json').encode('utf-8')
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário local.json'
            path.write_bytes(payload)
            for args, supplied in (([], payload), (['--input', str(path)], b'{}')):
                with self.subTest(args=args):
                    result = subprocess.run(
                        [sys.executable, '-m', 'scripts.hardware_summary',
                         '--format', 'json', *args], cwd=root,
                        input=supplied, capture_output=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, expected)
                    self.assertEqual(result.stderr, b'')
            data['graphics']['devices'][1]['vram_total_bytes'] = 1
            invalid = json.dumps(data).encode('utf-8')
            path.write_bytes(invalid)
            for args, supplied in (([], invalid), (['--input', str(path)], payload)):
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.hardware_summary',
                     '--format', 'json', *args], cwd=root,
                    input=supplied, capture_output=True, timeout=15,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b'')

    def test_saved_summary_canonical_validation_preserves_observations(self):
        for state in ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'):
            with self.subTest(state=state):
                data = fixture()
                data['graphics'] = {'status': state, 'devices': []}
                if state == 'partial':
                    data['graphics']['devices'] = fixture()['graphics']['devices']
                projected = json.loads(parse_report(json.dumps(data).encode('utf-8'),
                                                    output_format='json'))
                self.assertEqual(validate_summary(projected), projected)
                self.assertIsNot(validate_summary(projected), projected)

    def test_saved_summary_rejects_noncanonical_types_and_unknown_fields(self):
        good = json.loads(parse_report(json.dumps(fixture()).encode('utf-8'),
                                       output_format='json'))
        variants = [
            (('schema_version',), True),
            (('inventory_schema_version',), 6.0),
            (('compute_capabilities_verified',), 0),
            (('device_identity_verified',), True),
            (('graphics', 'received_records'), 2.0),
            (('graphics', 'received_records'), 1),
            (('graphics', 'received_records'), None),
            (('graphics', 'status'), 'unavailable'),
            (('graphics', 'records', 0, 'vram_total_bytes'), 0),
            (('graphics', 'records', 1, 'vram_total_bytes'), 1),
            (('graphics', 'records', 0, 'name'), 'private-device'),
            (('cpu', 'logical_count'), 8.0),
            (('cpu', 'extra'), 'private-cpu'),
            (('memory', 'available_bytes'), False),
            (('storage', 'scope'), 'other'),
            (('host',), 'private-host'),
        ]
        for path, value in variants:
            data = copy.deepcopy(good)
            section = data
            for key in path[:-1]:
                section = section[key]
            section[path[-1]] = value
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                validate_summary(data)
        for key in good:
            data = copy.deepcopy(good)
            del data[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate_summary(data)
        # A igualdade booleana não pode contornar uma contagem de um registo.
        data = copy.deepcopy(good)
        data['graphics']['records'].pop()
        data['graphics']['received_records'] = True
        with self.assertRaises(ValueError):
            validate_summary(data)


def nvidia_payload(lines=b'00000000:01:00.0, 8192, 621.47\n'):
    from scripts import nvidia_inventory
    return json.dumps(nvidia_inventory.parse_inventory(lines)).encode('utf-8')


class NvidiaSummaryTests(unittest.TestCase):
    """Secção NVIDIA opcional do resumo textual, a partir do produtor real."""

    def render(self, nvidia):
        return parse_report(json.dumps(fixture()).encode('utf-8'), nvidia_payload=nvidia)

    def test_producer_output_adds_separate_section_without_identity(self):
        report = self.render(nvidia_payload())
        self.assertTrue(report.startswith(render(fixture())))
        self.assertIn('NVIDIA (nvidia-smi, observado): dispositivos 1', report)
        self.assertIn('Dispositivo 1: VRAM total 8589934592 bytes; driver conhecido', report)
        self.assertIn('não somar VRAM', report)
        for hidden in ('00000000:01:00.0', '621.47', 'pci'):
            self.assertNotIn(hidden, report)

    def test_partial_and_empty_states_stay_explicit(self):
        partial = self.render(nvidia_payload(b'00000000:01:00.0, [N/A], N/A\n'))
        self.assertIn('NVIDIA (nvidia-smi, parcial): dispositivos 1', partial)
        self.assertIn('VRAM total desconhecido; driver desconhecido', partial)
        observed_empty = self.render(nvidia_payload(b''))
        self.assertIn('NVIDIA (nvidia-smi, observado): dispositivos 0', observed_empty)
        from scripts import nvidia_inventory
        for state, label in [('unavailable', 'indisponível'),
                             ('unsupported', 'não suportado'), ('invalid', 'inválido')]:
            with self.subTest(state=state):
                data = nvidia_inventory.result(state)
                report = self.render(json.dumps(data).encode('utf-8'))
                self.assertIn(f'NVIDIA (nvidia-smi, {label}): dispositivos desconhecido', report)
                self.assertNotIn('dispositivos 0', report)
                self.assertNotIn('Dispositivo 1:', report)

    def test_vram_units_and_numeric_boundaries_match_producer(self):
        from scripts import nvidia_inventory

        unit = 1024 ** 2
        for mib in (1, 8192, nvidia_inventory.MAX_MIB):
            with self.subTest(mib=mib):
                payload = nvidia_payload(f'00000000:01:00.0, {mib}, 621.47\n'.encode('ascii'))
                self.assertIn(f'VRAM total {mib * unit} bytes', self.render(payload))
        data = json.loads(nvidia_payload())
        for value in (1, unit - 1, unit + 1, (1 << 64) - 1, 1 << 64):
            with self.subTest(value=value), self.assertRaises(ValueError):
                data['devices'][0]['vram_total_bytes'] = value
                self.render(json.dumps(data).encode('utf-8'))

    def test_maximum_device_observation_survives_projection(self):
        from scripts import nvidia_inventory

        # 256 endereços distintos, um valor no limite e um dispositivo parcial.
        lines = [
            f'00000000:{bus:02x}:00.0, {nvidia_inventory.MAX_MIB if bus == 0 else 1}, 621.47\n'
            for bus in range(nvidia_inventory.MAX_DEVICES - 1)
        ]
        lines.append('00000000:ff:00.0, [N/A], N/A\n')
        payload = nvidia_payload(''.join(lines).encode('ascii'))
        report = self.render(payload)
        self.assertIn('NVIDIA (nvidia-smi, parcial): dispositivos 256', report)
        self.assertIn(f'Dispositivo 1: VRAM total {nvidia_inventory.MAX_MIB * 1024 ** 2} bytes;', report)
        self.assertIn('Dispositivo 255: VRAM total 1048576 bytes;', report)
        self.assertIn('Dispositivo 256: VRAM total desconhecido; driver desconhecido', report)
        self.assertEqual(report.count('  Dispositivo '), 256)
        self.assertNotIn('00000000:', report)
        self.assertNotIn('621.47', report)
        data = json.loads(payload)
        data['devices'].append({'pci_address': '00000001:00:00.0',
                                'vram_total_bytes': 1048576, 'driver_version': '621.47'})
        with self.assertRaises(ValueError):
            self.render(json.dumps(data).encode('utf-8'))

    def test_rejects_incoherent_or_unknown_nvidia_data(self):
        base = json.loads(nvidia_payload())
        mutations = [
            lambda d: d.update(schema_version=2),
            lambda d: d.update(source='outro'),
            lambda d: d.update(compute_capabilities_verified=True),
            lambda d: d.update(extra=1),
            lambda d: d.update(status='unavailable'),
            lambda d: d.update(status='partial'),
            lambda d: d['devices'][0].update(vram_total_bytes=None),
            lambda d: d['devices'][0].update(vram_total_bytes=0),
            lambda d: d['devices'][0].update(vram_total_bytes=True),
            lambda d: d['devices'][0].update(driver_version='x'),
            lambda d: d['devices'][0].update(pci_address='0000:01:00.0'),
            lambda d: d['devices'][0].update(pci_address='00000000:01:20.0'),
            lambda d: d['devices'][0].update(nome='GPU'),
            lambda d: d['devices'].append(dict(d['devices'][0])),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                data = copy.deepcopy(base)
                mutate(data)
                with self.assertRaises(ValueError):
                    self.render(json.dumps(data).encode('utf-8'))
        with self.assertRaises(ValueError):
            self.render(b'{"schema_version":1,"schema_version":1}')
        with self.assertRaises(ValueError):
            self.render(b' ' * 65_537)

    def test_json_summary_contract_is_not_extended(self):
        with self.assertRaises(ValueError):
            parse_report(json.dumps(fixture()).encode('utf-8'), output_format='json',
                         nvidia_payload=nvidia_payload())

    def test_oversized_primary_input_precedes_missing_optional_file(self):
        root = Path(__file__).resolve().parents[1]
        payload = b' ' * (MAX_INPUT + 1)
        with tempfile.TemporaryDirectory() as directory:
            primary = Path(directory) / 'inventário.json'
            primary.write_bytes(payload)
            missing = Path(directory) / 'ausente.json'
            command = [sys.executable, '-m', 'scripts.hardware_summary',
                       '--nvidia', str(missing)]
            for args, stdin in (([], payload), (['--input', str(primary)], b'')):
                with self.subTest(args=args):
                    result = subprocess.run(command + args, input=stdin, cwd=root,
                                            capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(str(missing).encode('utf-8'), result.stderr)

    def test_process_reads_saved_files_and_rejects_json_combination(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            inventory = Path(directory) / 'inventário.json'
            nvidia = Path(directory) / 'nvidia local.json'
            inventory.write_bytes(json.dumps(fixture()).encode('utf-8'))
            nvidia.write_bytes(nvidia_payload())
            command = [sys.executable, '-m', 'scripts.hardware_summary',
                       '--input', str(inventory), '--nvidia', str(nvidia)]
            result = subprocess.run(command, cwd=root, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b'')
            self.assertEqual(result.stdout.decode('utf-8'), self.render(nvidia_payload()))
            rejected = subprocess.run(command + ['--format', 'json'], cwd=root,
                                      capture_output=True, timeout=15)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b'')
            impossible = json.loads(nvidia_payload())
            impossible['devices'][0]['vram_total_bytes'] = 1
            nvidia.write_bytes(json.dumps(impossible).encode('utf-8'))
            units = subprocess.run(command, cwd=root, capture_output=True, timeout=15)
            self.assertEqual(units.returncode, 2, units.stderr)
            self.assertEqual(units.stdout, b'')
            nvidia.write_bytes(b'{}')
            invalid = subprocess.run(command, cwd=root, capture_output=True, timeout=15)
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(invalid.stdout, b'')
            self.assertNotIn(b'{}', invalid.stderr)
            missing = subprocess.run(command[:-1] + [str(Path(directory) / 'ausente.json')],
                                     cwd=root, capture_output=True, timeout=15)
            self.assertEqual(missing.returncode, 1)
            self.assertEqual(missing.stdout, b'')


if __name__ == '__main__':
    unittest.main()
