"""Provas da comparação de inventários v6 com fixtures próprias."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import demo_panel, hardware_compare, hardware_compare_verify, hardware_summary

ROOT = Path(__file__).resolve().parents[1]


def envelope():
    previous = demo_panel.fixture_inventory()
    return {'schema_version': 1, 'previous': previous, 'current': copy.deepcopy(previous)}


def encode(data):
    return json.dumps(data).encode('utf-8')


class HardwareCompareTests(unittest.TestCase):
    def compare(self, data):
        payload = encode(data)
        first = hardware_compare.parse_comparison(payload)
        self.assertEqual(first, hardware_compare.parse_comparison(payload))
        return json.loads(first)

    def test_equal_known_values_and_unknown_values_are_distinct(self):
        data = envelope()
        result = self.compare(data)
        sections = result['sections']
        self.assertEqual(sections['cpu']['logical_count'],
                         {'previous': 8, 'current': 8, 'state': 'unchanged'})
        self.assertEqual(sections['memory']['available_bytes'],
                         {'previous': 0, 'current': 0, 'state': 'unchanged'})
        self.assertEqual(sections['graphics']['received_records']['previous'], 2)
        for key in ('same_host_verified', 'same_storage_verified',
                    'device_identity_verified', 'compute_capabilities_verified'):
            self.assertIs(result[key], False)

    def test_changes_and_loss_of_observation(self):
        data = envelope()
        current = data['current']
        current['cpu'].update(process_logical_count=None, process_count_source=None)
        current['memory'].update(status='partial', available_bytes=None)
        current['storage'].update(used_bytes=90, available_bytes=0)
        sections = self.compare(data)['sections']
        self.assertEqual(sections['cpu']['process_logical_count']['state'], 'unknown')
        self.assertEqual(sections['cpu']['process_count_source']['state'], 'unknown')
        self.assertEqual(sections['memory']['status']['state'], 'changed')
        self.assertEqual(sections['memory']['available_bytes'],
                         {'previous': 0, 'current': None, 'state': 'unknown'})
        self.assertEqual(sections['storage']['available_bytes'],
                         {'previous': 15, 'current': 0, 'state': 'changed'})
        data['previous']['memory'].update(status='partial', available_bytes=None)
        self.assertEqual(self.compare(data)['sections']['memory']['available_bytes']['state'],
                         'unknown')

    def test_graphics_aggregates_do_not_match_devices_or_sum_vram(self):
        data = envelope()
        for index, inventory in enumerate((data['previous'], data['current'])):
            inventory['host'] = 'private-host'
            for device in inventory['graphics']['devices']:
                device['name'] = 'private-device'
            inventory['graphics']['devices'][0].update(
                vram_status='observed', vram_total_bytes=1024 * (index + 1))
        data['current']['graphics']['devices'].reverse()
        result = self.compare(data)
        graphics = result['sections']['graphics']
        self.assertTrue(all(entry['state'] == 'unchanged' for entry in graphics.values()))
        self.assertEqual(graphics['vram_observed_records']['current'], 1)
        self.assertEqual(graphics['vram_unavailable_records']['current'], 1)
        output = hardware_compare.parse_comparison(encode(data))
        self.assertNotIn(b'private-', output)
        self.assertNotIn(b'vram_total_bytes', output)

    def test_graphics_empty_observation_and_unavailable_are_distinct(self):
        data = envelope()
        data['previous']['graphics'] = {'status': 'observed', 'devices': []}
        data['current']['graphics'] = {'status': 'unavailable', 'devices': []}
        graphics = self.compare(data)['sections']['graphics']
        self.assertEqual(graphics['received_records'],
                         {'previous': 0, 'current': None, 'state': 'unknown'})
        self.assertEqual(graphics['status']['state'], 'changed')

    def test_invalid_inputs_rejected_on_either_side(self):
        for side in ('previous', 'current'):
            for section, key, value in (
                    ('cpu', 'logical_count', True),
                    ('memory', 'available_bytes', 2**64),
                    ('graphics', 'status', 'invented')):
                data = envelope()
                data[side][section][key] = value
                with self.subTest(side=side, key=key), self.assertRaises(ValueError):
                    self.compare(data)
        for payload in (b'{}', b'\xff', b'{"a":1,"a":2}', b'{"a":NaN}',
                        b'[' * 2000 + b']' * 2000,
                        b' ' * (hardware_compare.MAX_ENVELOPE + 1)):
            with self.assertRaises(ValueError):
                hardware_compare.parse_comparison(payload)

    def test_saved_files_match_envelope_without_reading_stdin(self):
        data = envelope()
        data['current']['memory']['total_bytes'] = 32 * 1024 ** 3
        previous = encode(data['previous'])
        current = encode(data['current'])
        expected = hardware_compare.parse_comparison(encode(data))
        self.assertEqual(hardware_compare.parse_comparison(
            previous, current_payload=current), expected)
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / 'anterior — memória.json'
            second = Path(directory) / 'atual — memória.json'
            first.write_bytes(previous)
            second.write_bytes(current)
            for args in ([str(ROOT / 'scripts/hardware_compare.py')],
                         ['-m', 'scripts.hardware_compare']):
                # Entrada inválida em stdin não deve afetar o modo de dois ficheiros.
                result = subprocess.run(
                    [sys.executable, *args, '--previous', str(first),
                     '--current', str(second)], input=b'invalid', cwd=ROOT,
                    capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                self.assertEqual(result.stderr, b'')

    def test_saved_input_limit_and_invalid_documents(self):
        data = envelope()
        previous, current = encode(data['previous']), encode(data['current'])
        padded = current + b' ' * (hardware_compare.MAX_ENVELOPE - len(previous) - len(current))
        self.assertEqual(hardware_compare.parse_comparison(previous, current_payload=padded),
                         hardware_compare.parse_comparison(encode(data)))
        for first, second in (
                (previous, padded + b' '), (previous, b'{}'),
                (b'{}', current), (previous, b'{"a":1,"a":2}'),
                (b'{"a":NaN}', current), (encode(data), current), (previous, b'\xff')):
            with self.subTest(lengths=(len(first), len(second))), self.assertRaises(ValueError):
                hardware_compare.parse_comparison(first, current_payload=second)

    def test_saved_file_failures_and_incomplete_arguments(self):
        data = envelope()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            valid = root / 'valid.json'
            valid.write_bytes(encode(data['previous']))
            invalid = root / 'invalid.json'
            invalid.write_bytes(b'{}')
            oversized = root / 'oversized.json'
            oversized.write_bytes(b' ' * (hardware_compare.MAX_ENVELOPE + 1))
            for options, code in (
                    (['--previous', str(valid)], 2),
                    (['--current', str(valid)], 2),
                    (['--previous', str(root / 'missing'), '--current', str(valid)], 1),
                    (['--previous', str(valid), '--current', str(root / 'missing')], 1),
                    (['--previous', str(root), '--current', str(valid)], 2),
                    (['--previous', str(valid), '--current', str(root)], 2),
                    (['--previous', str(invalid), '--current', str(valid)], 2),
                    (['--previous', str(valid), '--current', str(invalid)], 2),
                    (['--previous', str(oversized), '--current', str(valid)], 2),
                    (['--previous', str(valid), '--current', str(oversized)], 2)):
                with self.subTest(options=options):
                    result = subprocess.run(
                        [sys.executable, '-m', 'scripts.hardware_compare', *options],
                        cwd=ROOT, input=b'', capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stdout, b'')

    def test_saved_comparison_validates_first_before_opening_second(self):
        data = envelope()
        with tempfile.TemporaryDirectory() as directory:
            first, second = (Path(directory) / name for name in ('previous', 'current'))
            for invalid in (b'{}', b'{"a":1,"a":2}', b'\xff',
                            b' ' * (hardware_compare.MAX_ENVELOPE + 1)):
                first.write_bytes(invalid)
                with patch.object(hardware_compare, 'read_regular_file',
                                  wraps=hardware_compare.read_regular_file) as read:
                    with self.assertRaises(ValueError):
                        hardware_compare.read_comparison(first, second)
                    read.assert_called_once_with(first, hardware_compare.MAX_ENVELOPE)
            result = subprocess.run(
                [sys.executable, '-m', 'scripts.hardware_compare',
                 '--previous', str(first), '--current', str(second)],
                cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b'')
            first.write_bytes(encode(data['previous']))
            with self.assertRaises(OSError):
                hardware_compare.read_comparison(first, second)
            second.write_bytes(b'{}')
            with self.assertRaises(ValueError):
                hardware_compare.read_comparison(first, second)

    def test_sequential_files_preserve_formats_limits_and_projection_order(self):
        raw = envelope()
        raw['current']['memory']['total_bytes'] = 32 * 1024 ** 3
        with tempfile.TemporaryDirectory() as directory:
            first, second = (Path(directory) / name for name in ('previous', 'current'))
            for kind in ('inventory', 'summary'):
                data = copy.deepcopy(raw)
                if kind == 'summary':
                    for side in ('previous', 'current'):
                        data[side] = hardware_summary.validate_inventory(data[side])
                left, right = encode(data['previous']), encode(data['current'])
                first.write_bytes(left)
                remaining = hardware_compare.MAX_ENVELOPE - len(left)
                padded = right + b' ' * (remaining - len(right))
                second.write_bytes(padded)
                for distribution in (False, True):
                    for fmt in ('json', 'text', 'html'):
                        expected = hardware_compare.parse_comparison(
                            encode(data), output_format=fmt, input_kind=kind,
                            include_vram_distribution=distribution)
                        events = []
                        original_read = hardware_compare.read_regular_file
                        original_project = hardware_compare.project_inventory

                        def read(path, limit):
                            events.append(('read', path, limit))
                            return original_read(path, limit)

                        def project(value, **kwargs):
                            events.append(('project', value['memory']['total_bytes']))
                            return original_project(value, **kwargs)

                        with (patch.object(hardware_compare, 'read_regular_file', side_effect=read),
                              patch.object(hardware_compare, 'project_inventory', side_effect=project)):
                            actual = hardware_compare.read_comparison(
                                first, second, output_format=fmt, input_kind=kind,
                                include_vram_distribution=distribution)
                        self.assertEqual(actual, expected)
                        self.assertEqual(events, [
                            ('read', first, hardware_compare.MAX_ENVELOPE),
                            ('project', data['previous']['memory']['total_bytes']),
                            ('read', second, remaining),
                            ('project', data['current']['memory']['total_bytes'])])
                second.write_bytes(padded + b' ')
                with self.assertRaises(ValueError):
                    hardware_compare.read_comparison(first, second, input_kind=kind)

    def test_text_presents_every_field_and_distinguishes_zero_and_unknown(self):
        data = envelope()
        data['current']['memory'].update(total_bytes=17179869184, status='partial',
                                         available_bytes=None)
        data['current']['cpu'].update(process_logical_count=None, process_count_source=None)
        data['current']['storage'].update(used_bytes=90, available_bytes=0)
        data['current']['graphics'] = {'status': 'unavailable', 'devices': []}
        data['previous']['host'] = 'private-fixture-host'
        data['previous']['graphics']['devices'][0]['name'] = 'private-fixture-device'
        payload = encode(data)
        expected = (
            'Comparação declarativa de inventários v6 — anterior / atual\n'
            'Identidade da máquina, filesystem, dispositivos e capacidade de cálculo não verificadas.\n'
            '\nCPU\n'
            '  CPUs lógicas: 8 / 8 [inalterado]\n'
            '  CPUs observáveis ao processo: 4 / desconhecido [comparação desconhecida]\n'
            '  Origem da contagem do processo: API Python (os.process_cpu_count) / desconhecido [comparação desconhecida]\n'
            '\nTopologia\n'
            '  Estado de leitura: observado / observado [inalterado]\n'
            '  CPUs online: 8 / 8 [inalterado]\n'
            '  Grupos reportados: 4 / 4 [inalterado]\n'
            '\nRAM\n'
            '  Estado de leitura: observado / parcial [alterado]\n'
            '  Total: 8589934592 bytes / 17179869184 bytes [alterado]\n'
            '  Disponível: 0 bytes / desconhecido [comparação desconhecida]\n'
            '\nArmazenamento (filesystem de trabalho)\n'
            '  Estado de leitura: observado / observado [inalterado]\n'
            '  Total: 100 bytes / 100 bytes [inalterado]\n'
            '  Utilizado: 80 bytes / 90 bytes [alterado]\n'
            '  Disponível: 15 bytes / 0 bytes [alterado]\n'
            '\nGráficos (registos recebidos)\n'
            '  Estado de leitura: parcial / indisponível [alterado]\n'
            '  Registos recebidos: 2 / desconhecido [comparação desconhecida]\n'
            '  Registos com VRAM observada: 0 / desconhecido [comparação desconhecida]\n'
            '  Registos com VRAM indisponível: 1 / desconhecido [comparação desconhecida]\n'
            '  Registos com VRAM não suportada: 1 / desconhecido [comparação desconhecida]\n'
            '  Registos com VRAM inválida: 0 / desconhecido [comparação desconhecida]\n'
            '\nNão representa quotas, reservas ou alterações físicas confirmadas.\n'
            'Não associa dispositivos nem soma VRAM.\n'
        ).encode('utf-8')
        actual = hardware_compare.parse_comparison(payload, output_format='text')
        self.assertEqual(actual, expected)
        self.assertNotIn(b'private-fixture', actual)
        self.assertEqual(hardware_compare.parse_comparison(payload),
                         hardware_compare.parse_comparison(payload, output_format='json'))
        self.assertEqual(hardware_compare.parse_comparison(
            encode(data['previous']), current_payload=encode(data['current']),
            output_format='text'), expected)

    def test_text_process_supports_both_transports_and_rejects_invalid_input(self):
        data = envelope()
        payload = encode(data)
        expected = hardware_compare.parse_comparison(payload, output_format='text')
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / 'anterior.json'
            second = Path(directory) / 'atual.json'
            first.write_bytes(encode(data['previous']))
            second.write_bytes(encode(data['current']))
            files = ['--previous', str(first), '--current', str(second)]
            for command in ([str(ROOT / 'scripts/hardware_compare.py')],
                            ['-m', 'scripts.hardware_compare']):
                for options, source in (([], payload), (files, b'invalid')):
                    result = subprocess.run(
                        [sys.executable, *command, '--format', 'text', *options],
                        cwd=ROOT, input=source, capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, expected)
                    self.assertEqual(result.stderr, b'')
                for options, source in ((['--format', 'text'], b'{}'),
                                        (['--format', 'invalid'], payload)):
                    result = subprocess.run(
                        [sys.executable, *command, *options], cwd=ROOT,
                        input=source, capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, b'')
            second.write_bytes(b'{}')
            result = subprocess.run(
                [sys.executable, '-m', 'scripts.hardware_compare', '--format', 'text', *files],
                cwd=ROOT, input=b'', capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b'')

    def test_process_direct_module_and_failure(self):
        data = envelope()
        payload = encode(data)
        for args in ([str(ROOT / 'scripts/hardware_compare.py')],
                     ['-m', 'scripts.hardware_compare']):
            def run(source):
                return subprocess.run([sys.executable, *args], input=source, cwd=ROOT,
                                      capture_output=True, timeout=15)
            result = run(payload)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b'')
            self.assertEqual(result.stdout, hardware_compare.parse_comparison(payload))
            failed = run(b'{}')
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(failed.stdout, b'')

    def test_projection_matches_validated_summary_without_device_identity(self):
        data = envelope()
        for snapshot in (data['previous'], data['current']):
            snapshot['graphics']['devices'][0]['name'] = 'private-name'
        data['current']['memory']['available_bytes'] = None
        data['current']['memory']['status'] = 'partial'
        result = self.compare(data)
        from scripts.hardware_summary import validate_inventory
        for side in ('previous', 'current'):
            summary = validate_inventory(data[side])
            for section, fields in hardware_compare.FIELDS.items():
                for field in fields:
                    self.assertEqual(result['sections'][section][field][side],
                                     summary[section][field])
            self.assertEqual(result['sections']['graphics']['received_records'][side],
                             summary['graphics']['received_records'])
        self.assertNotIn('private-name', json.dumps(result))
        self.assertNotIn('vram_total_bytes', json.dumps(result))

    def test_html_report_is_deterministic_and_filters_unconsumed_fields(self):
        data = envelope()
        data['current']['memory'].update(status='partial', available_bytes=None)
        data['previous']['host'] = '<script>private-fixture</script>'
        data['current']['graphics']['devices'][0]['name'] = 'private-device'
        payload = encode(data)
        actual = hardware_compare.parse_comparison(payload, output_format='html')
        self.assertEqual(actual, hardware_compare.parse_comparison(
            encode(data['previous']), current_payload=encode(data['current']),
            output_format='html'))
        self.assertIn(b'<html lang="pt-PT">', actual)
        self.assertIn(b'Campos comparados: 19.', actual)
        self.assertIn(b'<td>0 bytes</td><td>desconhecido</td>'
                      b'<td>compara\xc3\xa7\xc3\xa3o desconhecida</td>', actual)
        self.assertEqual(actual.count(b'<tr>'), 20)
        self.assertEqual(actual.count(b'<th scope="row" aria-label="'), 19)
        for _section, title, labels in hardware_compare.TEXT_SECTIONS:
            for _key, label in labels:
                name = (label + ' — ' + title).encode('utf-8')
                self.assertIn(b'aria-label="' + name + b'"', actual)
        self.assertIn(b'<section id="comparacao" aria-labelledby="titulo-comparacao" tabindex="-1">', actual)
        self.assertIn(b'<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">', actual)
        self.assertNotIn(b'private-', actual)
        self.assertNotIn(b'<script', actual)
        self.assertNotIn(b'<link', actual)
        self.assertNotIn(b'<iframe', actual)
        self.assertNotIn(b'<img', actual)
        self.assertNotIn(b'https://', actual)

    def test_html_process_matches_saved_files_and_rejects_bad_inputs(self):
        data = envelope()
        payload = encode(data)
        expected = hardware_compare.parse_comparison(payload, output_format='html')
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / 'anterior — memória.json'
            second = Path(directory) / 'atual — memória.json'
            first.write_bytes(encode(data['previous']))
            second.write_bytes(encode(data['current']))
            files = ['--previous', str(first), '--current', str(second)]
            for options, source in (([], payload), (files, b'{}')):
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.hardware_compare',
                     '--format', 'html', *options], cwd=ROOT, input=source,
                    capture_output=True, timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                self.assertEqual(result.stderr, b'')
            for invalid, code in ((b'{}', 2), (None, 1)):
                if invalid is None:
                    second.unlink()
                else:
                    second.write_bytes(invalid)
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.hardware_compare',
                     '--format', 'html', *files], cwd=ROOT, input=payload,
                    capture_output=True, timeout=15,
                )
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, b'')

    def test_summary_comparison_matches_all_formats_and_transports(self):
        data = envelope()
        data['previous']['host'] = 'private-host'
        data['current']['memory'].update(status='partial', available_bytes=None)
        data['current']['storage'].update(used_bytes=90, available_bytes=0)
        data['current']['graphics'] = {'status': 'unavailable', 'devices': []}
        summaries = {'schema_version': 1}
        for side in ('previous', 'current'):
            summaries[side] = json.loads(hardware_summary.parse_report(
                encode(data[side]), output_format='json'))
        for fmt in ('json', 'text', 'html'):
            with self.subTest(format=fmt):
                expected = hardware_compare.parse_comparison(encode(data), output_format=fmt)
                self.assertEqual(hardware_compare.parse_comparison(
                    encode(summaries), output_format=fmt, input_kind='summary'), expected)
                self.assertEqual(hardware_compare.parse_comparison(
                    encode(summaries['previous']), current_payload=encode(summaries['current']),
                    output_format=fmt, input_kind='summary'), expected)
                self.assertNotIn(b'private-host', expected)

    def test_summary_comparison_rejects_mixed_modes_and_mutations_on_both_sides(self):
        raw = envelope()
        good = {'schema_version': 1, **{
            side: json.loads(hardware_summary.parse_report(encode(raw[side]), output_format='json'))
            for side in ('previous', 'current')
        }}
        for data, mode in ((good, 'inventory'), (raw, 'summary'), (raw, 'unknown')):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                hardware_compare.parse_comparison(encode(data), input_kind=mode)
        for side in ('previous', 'current'):
            for change in ('mixed', 'count', 'verified', 'extra', 'missing', 'boolean'):
                data = copy.deepcopy(good)
                if change == 'mixed':
                    data[side] = raw[side]
                elif change == 'count':
                    data[side]['graphics']['received_records'] = 1
                elif change == 'verified':
                    data[side]['device_identity_verified'] = True
                elif change == 'extra':
                    data[side]['graphics']['records'][0]['name'] = 'private-device'
                elif change == 'missing':
                    del data[side]['cpu']
                else:
                    data[side]['memory']['available_bytes'] = False
                with self.subTest(side=side, change=change), self.assertRaises(ValueError):
                    hardware_compare.parse_comparison(encode(data), input_kind='summary')
        first, second = encode(good['previous']), encode(good['current'])
        padded = second + b' ' * (hardware_compare.MAX_ENVELOPE - len(first) - len(second))
        expected = hardware_compare.parse_comparison(encode(raw))
        self.assertEqual(hardware_compare.parse_comparison(
            first, current_payload=padded, input_kind='summary'), expected)
        for invalid in (padded + b' ', b'{}', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff'):
            with self.subTest(length=len(invalid)), self.assertRaises(ValueError):
                hardware_compare.parse_comparison(first, current_payload=invalid,
                                                  input_kind='summary')

    def test_summary_process_accepts_produced_files_without_raw_inventory(self):
        data = envelope()
        data['current']['memory']['total_bytes'] = 32 * 1024 ** 3
        command = [sys.executable, '-m', 'scripts.hardware_compare', '--input-kind', 'summary']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / 'anterior — resumo.json', root / 'atual — resumo.json']
            summaries = {'schema_version': 1}
            for side, path in zip(('previous', 'current'), paths):
                produced = subprocess.run(
                    [sys.executable, '-m', 'scripts.hardware_summary', '--format', 'json'],
                    cwd=ROOT, input=encode(data[side]), capture_output=True, timeout=15)
                self.assertEqual(produced.returncode, 0, produced.stderr)
                self.assertEqual(produced.stderr, b'')
                path.write_bytes(produced.stdout)
                summaries[side] = json.loads(produced.stdout)
            files = ['--previous', str(paths[0]), '--current', str(paths[1])]
            for fmt in ('json', 'text', 'html'):
                expected = hardware_compare.parse_comparison(encode(data), output_format=fmt)
                for args, payload in (([], encode(summaries)), (files, b'{}')):
                    with self.subTest(format=fmt, args=args):
                        result = subprocess.run(
                            command + ['--format', fmt, *args], cwd=ROOT, input=payload,
                            capture_output=True, timeout=15)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout, expected)
                        self.assertEqual(result.stderr, b'')
            for invalid, code in ((encode(data['current']), 2),
                                  (b'{"host":"private-host"}', 2), (None, 1)):
                if invalid is None:
                    paths[1].unlink()
                else:
                    paths[1].write_bytes(invalid)
                result = subprocess.run(command + files, cwd=ROOT, input=b'{}',
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'private-host', result.stderr)


    def test_saved_comparison_verifier_conservation_and_cli(self):
        from scripts.hardware_compare import compare_value
        verify = hardware_compare_verify
        raw = envelope()
        for side, start in (('previous', 1), ('current', 257)):
            raw[side]['graphics'] = {'status': 'observed', 'devices': [
                {'vram_status': 'observed', 'vram_total_bytes': size}
                for size in range(start, start + 256)]}
        payload = hardware_compare.parse_comparison(encode(raw), include_vram_distribution=True)
        report = verify.decode_report(payload)
        self.assertEqual(len(report['vram_distribution']), 512)
        self.assertEqual(verify.validate_report(report), report)
        self.assertEqual(verify.decode_report(hardware_compare.parse_comparison(encode(raw)))['schema_version'], 1)
        # Alterar também o estado derivado não torna contagens contraditórias válidas.
        for mutate in (
                lambda x: x.update(schema_version=True),
                lambda x: x.update(same_host_verified=True),
                lambda x: x['sections']['cpu'].update(logical_count=compare_value(True, 8)),
                lambda x: x['sections']['memory'].update(available_bytes=compare_value(2**64, 0)),
                lambda x: x['sections']['graphics'].update(received_records=compare_value(255, 256)),
                lambda x: x['sections']['graphics'].update(vram_invalid_records=compare_value(1, 0)),
                lambda x: x['sections']['graphics']['status'].update(state='unknown'),
                lambda x: x['vram_distribution'].reverse(),
                lambda x: x['vram_distribution'].append(copy.deepcopy(x['vram_distribution'][0])),
                lambda x: x['vram_distribution'].pop(),
                lambda x: x['vram_distribution'][0].update(compare_value(0, 0)),
                lambda x: x['vram_distribution'][0].update(compare_value(True, 0)),
                lambda x: x['vram_distribution'][0].update(vram_total_bytes=True),
                lambda x: x['sections']['cpu'].update(private='ignored')):
            altered = copy.deepcopy(report)
            mutate(altered)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                verify.decode_report(encode(altered))
        raw['current']['graphics'] = {'status': 'unavailable', 'devices': []}
        missing = verify.decode_report(hardware_compare.parse_comparison(
            encode(raw), include_vram_distribution=True))
        self.assertIsNone(missing['vram_distribution'][0]['current'])
        missing['vram_distribution'][0].update(compare_value(1, 0))
        with self.assertRaises(ValueError):
            verify.decode_report(encode(missing))
        for bad in (b'null', b'{"x":1,"x":2}', b'{"x":NaN}', b'\\xff',
                    b' ' * (verify.MAX_INPUT + 1)):
            with self.assertRaises(ValueError):
                verify.decode_report(bad)
        padded = payload + b' ' * (verify.MAX_INPUT - len(payload))
        self.assertEqual(verify.decode_report(padded), report)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-comparison.json'
            for contents, code in ((payload, 0), (b'{}', 2), (None, 1)):
                if contents is None:
                    path.unlink()
                else:
                    path.write_bytes(contents)
                result = subprocess.run([sys.executable, '-m', 'scripts.hardware_compare_verify',
                                         str(path)], cwd=ROOT, input=b'invalid',
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(bool(result.stdout), code == 0)
                self.assertNotIn(b'private-comparison', result.stdout + result.stderr)
                if code == 0:
                    self.assertIn('inventários originais'.encode(), result.stdout)


if __name__ == '__main__':
    unittest.main()
