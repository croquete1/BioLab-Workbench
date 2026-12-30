"""Provas do fluxo consolidado, com metadados fictícios e sem hardware real."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import demo_panel, hardware_summary, metadata_report

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures'


def fixture():
    return {
        'schema_version': 1,
        'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }


def encode(data):
    return json.dumps(data).encode('utf-8')


class MetadataReportTests(unittest.TestCase):
    def test_combines_existing_contracts_and_preserves_order(self):
        data = fixture()
        result = metadata_report.parse_report(encode(data))
        self.assertEqual(result, metadata_report.parse_report(encode(data)))
        report = json.loads(result)
        self.assertEqual(report['references'], data['references'])
        self.assertEqual(report['comparison'], data['comparison'])
        self.assertEqual(report['inventory_summary'], hardware_summary.summarize(data['inventory']))
        for key in ('content_verified', 'review_verified', 'compute_capabilities_verified'):
            self.assertIs(report[key], False)

    def test_builder_keeps_inputs_and_redundant_queue_sections_independent(self):
        from scripts import a2_verify
        from tests.test_a2_compare import snapshot
        from tests.test_catalog_process_limits import saved_graphics

        data = fixture()
        adapter = json.loads((FIXTURES / 'adapter-describe-v1.json').read_bytes())
        options = dict(adapter=adapter, structured_inventory=True, resource_comparison=True,
                       queue=snapshot([('interrupted', 1)]),
                       previous_queue=snapshot([('running', 1)]), **saved_graphics())
        original = copy.deepcopy((data, options))
        first = metadata_report.build_report(data, **options)
        second = metadata_report.build_report(data, **options)
        reference = copy.deepcopy(second)
        a2_verify.validate_model(second)
        first['references']['references'][0]['sha256'] = 'f' * 64
        first['comparison']['entries'][0]['state'] = 'removed'
        first['adapter']['requirements']['memory_mib'] += 1
        first['nvidia_summary']['vram_distribution'][0]['records'] = 42
        first['nvidia_free_vram']['distribution'][0]['records'] = 42
        first['queue_summary']['counts']['interrupted'] = 0
        self.assertEqual((data, options), original)
        self.assertEqual(second, reference)
        self.assertEqual(first['queue_comparison']['current'], reference['queue_summary'])
        data['references']['references'][0]['sha256'] = 'c' * 64
        adapter['requirements']['memory_mib'] += 3
        options['nvidia']['vram_distribution'][0]['records'] = 3
        options['free_vram']['distribution'][0]['records'] = 3
        self.assertEqual(second, reference)
        a2_verify.validate_model(second)

    def test_exchange_summary_all_formats_limits_and_transport(self):
        from io import BytesIO
        from zipfile import ZipFile
        from scripts import exchange_summary as es, package_verify

        data = {'schema_version': 1, 'format_valid': True, 'pair_count': 3,
                'ok': 2, 'rejected': 1, 'request_payload_bytes': 65540,
                'response_payload_bytes': 4,
                **dict.fromkeys(es.FALSE_FLAGS, False)}
        raw = encode(data)
        envelope = encode(fixture())
        outputs = {}
        for fmt in ('json', 'html', 'zip'):
            before = metadata_report.parse_report(envelope, output_format=fmt)
            outputs[fmt] = metadata_report.parse_report(
                envelope, output_format=fmt, exchange_payload=raw)
            self.assertNotEqual(before, outputs[fmt])
            self.assertEqual(before, metadata_report.parse_report(envelope, output_format=fmt))
        self.assertEqual(json.loads(outputs['json'])['exchange_summary'], data)
        self.assertIn(b'id="mensagens"', outputs['html'])
        self.assertIn(b'href="#mensagens"', outputs['html'])
        self.assertIn(b'<td>65540</td>', outputs['html'])
        package_verify.verify_package(outputs['zip'], 'metadata')
        with ZipFile(BytesIO(outputs['zip'])) as package:
            self.assertEqual(package.read('relatorio.json'), outputs['json'])
            self.assertEqual(package.read('relatorio.html'), outputs['html'])
        padded = raw + b' ' * (es.MAX_SUMMARY_INPUT - len(raw))
        self.assertEqual(metadata_report.parse_report(envelope, exchange_payload=padded),
                         outputs['json'])
        for key, value in (
                ('schema_version', True), ('format_valid', 1), ('pair_count', 0),
                ('pair_count', 33), ('ok', True), ('rejected', 0),
                ('request_payload_bytes', 65541), ('request_payload_bytes', 3),
                ('response_payload_bytes', 131073), ('execution_authorized', True),
                ('transport_verified', True), ('artifact_verified', True),
                ('review_verified', True), ('payload', 'private-frame')):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                metadata_report.parse_report(envelope, exchange_payload=encode(dict(data, **{key: value})))
        for malformed in (b'null', b'{"ok":1,"ok":2}', b'\xff', padded + b' ',
                          b'{"ok":NaN}', encode({k: v for k, v in data.items() if k != 'ok'})):
            with self.assertRaises(ValueError):
                metadata_report.parse_report(envelope, exchange_payload=malformed)
        for pairs, ok, request, response in ((32, 32, 2097152, 2097152),
                                               (32, 0, 2097152, 0), (1, 1, 0, 0)):
            maximum = dict(data, pair_count=pairs, ok=ok, rejected=pairs-ok,
                           request_payload_bytes=request, response_payload_bytes=response)
            self.assertEqual(es.validate_summary(maximum), maximum)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-summary.json'
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--exchange-summary', str(path), '--format', 'zip']
            for payload, code in ((raw, 0), (b'{"private-frame":true}', 2), (None, 1)):
                if payload is None:
                    path.unlink()
                else:
                    path.write_bytes(payload)
                result = subprocess.run(command, cwd=ROOT, input=envelope,
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, outputs['zip'] if code == 0 else b'')
                self.assertNotIn(b'private-', result.stderr)

    def test_queue_snapshot_optional_all_formats_and_privacy(self):
        from io import BytesIO
        from zipfile import ZipFile
        from scripts import queue_summary

        jobs = [
            {'id': 5, 'key': 'private-queue-key', 'adapter_id': 'private-queue-adapter',
             'state': 'queued', 'attempts': 1000},
            {'id': 9, 'key': 'private-failure-key', 'adapter_id': 'private-queue-adapter',
             'state': 'failed', 'attempts': 1},
        ]
        counts = dict.fromkeys(queue_summary.STATES, 0)
        counts.update(queued=1, failed=1)
        snapshot = {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
                    'counts': counts, 'execution_authorized': False, 'review_verified': False}
        raw = encode(snapshot)
        envelope = encode(fixture())
        expected = queue_summary.parse_summary(raw)
        outputs = {}
        for fmt in ('json', 'html', 'zip'):
            before = metadata_report.parse_report(envelope, output_format=fmt)
            result = metadata_report.parse_report(envelope, output_format=fmt, queue_payload=raw)
            outputs[fmt] = result
            self.assertNotIn(b'private-queue', result)
            self.assertNotIn(b'private-failure', result)
            self.assertNotEqual(before, result)
            self.assertEqual(before, metadata_report.parse_report(envelope, output_format=fmt))
        self.assertEqual(json.loads(outputs['json'])['queue_summary'], expected)
        self.assertIn(b'id="fila"', outputs['html'])
        self.assertIn(b'href="#fila"', outputs['html'])
        self.assertIn('A primeira tarefa em fila tem as tentativas esgotadas.'.encode('utf-8'),
                      outputs['html'])
        with ZipFile(BytesIO(outputs['zip'])) as package:
            self.assertIsNone(package.testzip())
            self.assertEqual(package.read('relatorio.json'), outputs['json'])
            self.assertEqual(package.read('relatorio.html'), outputs['html'])

    def test_queue_comparison_all_formats_and_unchanged_optional_path(self):
        from io import BytesIO
        from zipfile import ZipFile
        from scripts import queue_compare, queue_summary

        def snapshot(state):
            counts = dict.fromkeys(queue_summary.STATES, 0)
            counts[state] = 1
            return encode({'schema_version': 1, 'format_valid': True,
                           'jobs': [{'id': 1, 'key': 'private-comparison-key',
                                     'adapter_id': 'private-comparison-adapter',
                                     'state': state, 'attempts': 1}],
                           'counts': counts, 'execution_authorized': False,
                           'review_verified': False})
        old, new = snapshot('queued'), snapshot('failed')
        envelope = encode(fixture())
        expected = queue_compare.parse_comparison(old, new)
        outputs = {}
        for fmt in ('json', 'html', 'zip'):
            before = metadata_report.parse_report(envelope, output_format=fmt, queue_payload=new)
            self.assertNotIn(b'queue_comparison', before)
            outputs[fmt] = metadata_report.parse_report(envelope, output_format=fmt,
                                                       queue_payload=new, previous_queue_payload=old)
            self.assertNotIn(b'private-comparison', outputs[fmt])
            self.assertNotEqual(before, outputs[fmt])
            self.assertEqual(before, metadata_report.parse_report(
                envelope, output_format=fmt, queue_payload=new))
            with self.assertRaises(ValueError):
                metadata_report.parse_report(envelope, output_format=fmt, previous_queue_payload=old)
            with self.assertRaises(ValueError):
                metadata_report.parse_report(envelope, output_format=fmt,
                                             queue_payload=new, previous_queue_payload=b'null')
        model = json.loads(outputs['json'])
        self.assertEqual(model['queue_comparison'], expected)
        self.assertEqual(model['queue_summary'], expected['current'])
        self.assertIn(b'id="comparacao-fila"', outputs['html'])
        self.assertIn(b'href="#comparacao-fila"', outputs['html'])
        with ZipFile(BytesIO(outputs['zip'])) as package:
            self.assertEqual(package.read('relatorio.json'), outputs['json'])
            self.assertEqual(package.read('relatorio.html'), outputs['html'])
        with tempfile.TemporaryDirectory() as directory:
            left = Path(directory) / 'anterior.json'
            right = Path(directory) / 'atual.json'
            left.write_bytes(old)
            right.write_bytes(new)
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--previous-queue', str(left)]
            missing = subprocess.run(command, cwd=ROOT, input=envelope,
                                     capture_output=True, timeout=15)
            self.assertEqual(missing.returncode, 2, missing.stderr)
            self.assertEqual(missing.stdout, b'')
            command += ['--queue', str(right)]
            for fmt, expected_bytes in outputs.items():
                actual = subprocess.run(command + ['--format', fmt], cwd=ROOT,
                                        input=envelope, capture_output=True, timeout=15)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertEqual(actual.stdout, expected_bytes)
            left.unlink()
            failed = subprocess.run(command, cwd=ROOT, input=envelope,
                                    capture_output=True, timeout=15)
            self.assertEqual(failed.returncode, 1, failed.stderr)
            self.assertEqual(failed.stdout, b'')

    def test_cli_queue_documents_are_decoded_once_and_projected_before_render(self):
        from scripts import queue_summary

        counts = dict.fromkeys(queue_summary.STATES, 0)
        counts['queued'] = 1
        snapshot = {'schema_version': 1, 'format_valid': True,
                    'jobs': [{'id': 1, 'key': 'private-job', 'adapter_id': 'private-adapter',
                              'state': 'queued', 'attempts': 0}],
                    'counts': counts, 'execution_authorized': False, 'review_verified': False}
        envelope, raw = encode(fixture()), encode(snapshot)
        expected = metadata_report.parse_report(envelope, queue_payload=raw,
                                               previous_queue_payload=raw)
        events = []
        decode = metadata_report.decode_snapshot
        render = metadata_report._encode_report

        def read(path, limit):
            events.append(('read', path.name))
            return envelope if path.name == 'input' else raw

        def decode_once(payload):
            events.append(('decode', len(payload)))
            return decode(payload)

        def encode_model(model, fmt):
            events.append(('encode', fmt))
            self.assertNotIn('jobs', model)
            self.assertNotIn(b'private-job', encode(model))
            return render(model, fmt)

        for destination in (None, Path('new-report.json')):
            events.clear()
            argv = ['metadata_report', '--input', 'input', '--queue', 'current',
                    '--previous-queue', 'previous']
            if destination is not None:
                argv += ['--output', str(destination)]
            with self.subTest(destination=destination):
                with patch.object(sys, 'argv', argv):
                    with patch.object(metadata_report, 'read_regular_file', side_effect=read):
                        with patch.object(metadata_report, 'decode_snapshot', side_effect=decode_once):
                            with patch.object(metadata_report, '_encode_report', side_effect=encode_model):
                                with patch.object(metadata_report, 'publish', return_value=0) as write:
                                    self.assertEqual(metadata_report.main(), 0)
                                    write.assert_called_once_with(expected, destination)
                self.assertEqual(events, [('read', 'input'), ('read', 'current'), ('decode', len(raw)),
                                          ('read', 'previous'), ('decode', len(raw)), ('encode', 'json')])


    def test_cli_queue_decode_errors_preserve_transport_precedence(self):
        from scripts import queue_summary

        raw = encode({'schema_version': 1, 'format_valid': True, 'jobs': [],
                      'counts': dict.fromkeys(queue_summary.STATES, 0),
                      'execution_authorized': False, 'review_verified': False})
        envelope = encode(fixture())
        with tempfile.TemporaryDirectory() as directory:
            current, previous, exchange = (Path(directory) / name for name in
                                           ('current', 'previous', 'exchange'))
            current.write_bytes(b'null')
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--queue', str(current), '--previous-queue', str(previous)]
            def invoke(extra=()):
                return subprocess.run(command + list(extra), cwd=ROOT, input=envelope,
                                      capture_output=True, timeout=15)

            for current_payload in (b'null', b'\xff', b'{"a":1,"a":2}'):
                current.write_bytes(current_payload)
                previous.unlink(missing_ok=True)
                result = invoke()
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b'')
                previous.write_bytes(raw)
                result = invoke()
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b'')
                result = invoke(('--exchange-summary', str(exchange)))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b'')
            current.write_bytes(b' ' * (queue_summary.MAX_QUEUE_INPUT + 1))
            previous.unlink()
            result = invoke()
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b'')

    def test_queue_snapshot_transport_limits_and_invalid_inputs(self):
        from scripts import queue_summary

        envelope = encode(fixture())
        empty = encode({'schema_version': 1, 'format_valid': True, 'jobs': [],
                        'counts': dict.fromkeys(queue_summary.STATES, 0),
                        'execution_authorized': False, 'review_verified': False})
        padded = empty + b' ' * (queue_summary.MAX_QUEUE_INPUT - len(empty))
        self.assertEqual(metadata_report.parse_report(envelope, queue_payload=padded),
                         metadata_report.parse_report(envelope, queue_payload=empty))
        for invalid in (b'null', b'{}', b'{"a":1,"a":2}', b'\xff', padded + b' '):
            for fmt in ('json', 'html', 'zip'):
                with self.subTest(fmt=fmt, length=len(invalid)), self.assertRaises(ValueError):
                    metadata_report.parse_report(envelope, output_format=fmt,
                                                 queue_payload=invalid)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fila privada.json'
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--queue', str(path)]
            path.write_bytes(empty)
            for fmt in ('json', 'html', 'zip'):
                actual = subprocess.run(command + ['--format', fmt], cwd=ROOT,
                                        input=envelope, capture_output=True, timeout=15)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertEqual(actual.stdout, metadata_report.parse_report(
                    envelope, output_format=fmt, queue_payload=empty))
                self.assertEqual(actual.stderr, b'')
            for invalid, code in ((b'null', 2), (padded + b' ', 2), (None, 1)):
                if invalid is None:
                    path.unlink()
                else:
                    path.write_bytes(invalid)
                actual = subprocess.run(command + ['--format', 'zip'], cwd=ROOT,
                                        input=envelope, capture_output=True, timeout=15)
                self.assertEqual(actual.returncode, code, actual.stderr)
                self.assertEqual(actual.stdout, b'')
                self.assertNotIn(str(path).encode('utf-8'), actual.stderr)

    def test_queue_and_adapter_and_split_inventory_compose_without_changing_contracts(self):
        from scripts import queue_summary

        data = fixture()
        raw = encode(data)
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        adapter = (FIXTURES / 'adapter-describe-v1.json').read_bytes()
        queue = encode({'schema_version': 1, 'format_valid': True, 'jobs': [],
                        'counts': dict.fromkeys(queue_summary.STATES, 0),
                        'execution_authorized': False, 'review_verified': False})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {'input': pair, 'inventory': inventory, 'adapter': adapter, 'queue': queue}
            command = [sys.executable, '-m', 'scripts.metadata_report']
            for name, payload in files.items():
                path = root / (name + '.json')
                path.write_bytes(payload)
                command += ['--' + name, str(path)]
            for fmt in ('json', 'html', 'zip'):
                expected = metadata_report.parse_report(
                    raw, output_format=fmt, adapter_payload=adapter, queue_payload=queue)
                result = subprocess.run(command + ['--format', fmt], cwd=ROOT,
                                        input=b'ignored', capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                self.assertEqual(result.stderr, b'')
            # Excesso conclusivo no envelope antigo precede o acesso à fila opcional.
            (root / 'queue.json').unlink()
            (root / 'adapter.json').write_bytes(b' ' * metadata_report.MAX_INPUT)
            rejected = subprocess.run(command, cwd=ROOT, input=b'ignored',
                                      capture_output=True, timeout=15)
            self.assertEqual(rejected.returncode, 2, rejected.stderr)
            self.assertEqual(rejected.stdout, b'')

    def test_cross_contract_comparison_ignores_order_but_not_digests(self):
        data = fixture()
        data['references']['references'].reverse()
        metadata_report.parse_report(encode(data))
        for mode in ('digest', 'identity', 'missing'):
            with self.subTest(mode=mode):
                modified = copy.deepcopy(data)
                entries = modified['references']['references']
                if mode == 'digest':
                    entries[0]['sha256'] = 'c' * 64
                elif mode == 'identity':
                    entries[0]['identifier'] = 'another'
                else:
                    entries.pop()
                    modified['references']['reference_count'] -= 1
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(encode(modified))

    def test_unconsumed_inventory_fields_not_republished(self):
        data = fixture()
        data['inventory']['host'] = 'private-fixture-host'
        data['inventory']['graphics']['devices'][0]['name'] = 'private-fixture-device'
        output = metadata_report.parse_report(encode(data))
        self.assertNotIn(b'private-fixture', output)
        self.assertNotIn('inventory', json.loads(output))

    def test_rejects_malformed_and_oversized_input(self):
        for payload in (b'', b'[]', b'{}', b'\xff', b'{"a":1,"a":2}',
                        b'{"a":NaN}', b'[' * 2000 + b']' * 2000,
                        b' ' * (metadata_report.MAX_INPUT + 1)):
            with self.subTest(length=len(payload)):
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(payload)

    def test_rejects_nested_contract_errors(self):
        for section, key, value in [
            ('references', 'review_verified', True),
            ('comparison', 'added', 99),
            ('inventory', 'compute_capabilities_verified', True),
            ('inventory', 'cpu', None),
        ]:
            with self.subTest(section=section, key=key):
                data = fixture()
                data[section][key] = value
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(encode(data))
        for version in (True, 2):
            data = fixture()
            data['schema_version'] = version
            with self.assertRaises(ValueError):
                metadata_report.parse_report(encode(data))

    def test_real_process_success_and_no_partial_output(self):
        data = fixture()
        for command in ([str(ROOT / 'scripts/metadata_report.py')],
                        ['-m', 'scripts.metadata_report']):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, *command], cwd=ROOT,
                                        input=encode(data), capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, metadata_report.parse_report(encode(data)))
                self.assertEqual(result.stderr, b'')
                invalid = copy.deepcopy(data)
                invalid['references']['references'][0]['sha256'] = 'c' * 64
                result = subprocess.run([sys.executable, *command], cwd=ROOT,
                                        input=encode(invalid), capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')
                self.assertIn(b'Metadados', result.stderr)

    def test_split_input_matches_both_envelope_formats(self):
        data = fixture()
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        for output_format in ('json', 'html'):
            expected = metadata_report.parse_report(
                encode(fixture()), output_format=output_format)
            self.assertEqual(metadata_report.parse_report(
                pair, output_format=output_format, inventory_payload=inventory), expected)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'inventário local.json'
                path.write_bytes(inventory)
                result = subprocess.run(
                    [sys.executable, '-m', 'scripts.metadata_report',
                     '--inventory', str(path), '--format', output_format],
                    input=pair, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                self.assertEqual(result.stderr, b'')

    def test_split_input_rejects_ambiguous_malformed_and_oversized_data(self):
        data = fixture()
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        for payload, extra in [
            (encode(fixture()), inventory),
            (pair, b'{"a":1,"a":2}'),
            (pair, b'\xff'),
            (pair, b'{}'),
            (pair, b' ' * metadata_report.MAX_INPUT),
            (b'{"schema_version":1,"schema_version":1}', inventory),
        ]:
            with self.subTest(length=len(extra)), self.assertRaises(ValueError):
                metadata_report.parse_report(payload, inventory_payload=extra)
        # O limite combinado exato é aceite, um byte adicional não.
        padded = inventory + b' ' * (metadata_report.MAX_INPUT - len(pair) - len(inventory))
        self.assertEqual(metadata_report.parse_report(pair, inventory_payload=padded),
                         metadata_report.parse_report(encode(fixture())))
        with self.assertRaises(ValueError):
            metadata_report.parse_report(pair, inventory_payload=padded + b' ')

    def test_split_input_file_failures_do_not_publish_output(self):
        data = fixture()
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            invalid = root / 'invalid.json'
            invalid.write_bytes(b'{}')
            valid = root / 'valid.json'
            valid.write_bytes(inventory)
            oversized = root / 'oversized.json'
            oversized.write_bytes(b' ' * metadata_report.MAX_INPUT)
            for path, payload, code in [
                (root / 'missing.json', pair, 1),
                (root, pair, 2),
                (invalid, pair, 2),
                (oversized, pair, 2),
                (valid, encode(fixture()), 2),
            ]:
                with self.subTest(path=path.name):
                    result = subprocess.run(
                        [sys.executable, str(ROOT / 'scripts/metadata_report.py'),
                         '--inventory', str(path)], cwd=ROOT, input=payload,
                        capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(str(path).encode('utf-8'), result.stderr)

    def test_real_process_rejects_extra_arguments(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / 'scripts/metadata_report.py'), '--run'],
            input=encode(fixture()), capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')

    def test_saved_input_matches_all_formats_without_waiting_for_eof(self):
        data = fixture()
        envelope = encode(data)
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'descrição local.json'
            snapshot = root / 'inventário local.json'
            snapshot.write_bytes(inventory)
            for payload, extra in ((envelope, []),
                                   (pair, ['--inventory', str(snapshot)])):
                # O limite combinado exato continua válido no transporte por ficheiro.
                remaining = metadata_report.MAX_INPUT - len(payload)
                if extra:
                    remaining -= len(inventory)
                source.write_bytes(payload + b' ' * remaining)
                for output_format in ('json', 'html', 'zip'):
                    with self.subTest(split=bool(extra), format=output_format):
                        reader, writer = os.pipe()
                        try:
                            result = subprocess.run(
                                [sys.executable, '-m', 'scripts.metadata_report',
                                 '--input', str(source), *extra, '--format', output_format],
                                cwd=ROOT, stdin=reader, capture_output=True, timeout=15,
                            )
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertEqual(result.stdout, metadata_report.parse_report(
                                envelope, output_format=output_format))
                            self.assertEqual(result.stderr, b'')
                        finally:
                            os.close(writer)
                            os.close(reader)

    def test_saved_input_rejects_ambiguous_invalid_or_excess_documents(self):
        data = fixture()
        envelope = encode(data)
        inventory = encode(data.pop('inventory'))
        pair = encode(data)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'descrição privada.json'
            snapshot = root / 'inventário privado.json'
            snapshot.write_bytes(inventory)
            for payload, extra, code in (
                    (None, [], 1), (b'{}', [], 2),
                    (b' ' * (metadata_report.MAX_INPUT + 1), [], 2),
                    (envelope, ['--inventory', str(snapshot)], 2),
                    (pair + b' ' * (metadata_report.MAX_INPUT - len(pair) - len(inventory) + 1),
                     ['--inventory', str(snapshot)], 2),
                    (pair, ['--inventory', str(root / 'missing.json')], 1)):
                with self.subTest(code=code, split=bool(extra)):
                    if payload is not None:
                        source.write_bytes(payload)
                    result = subprocess.run(
                        [sys.executable, '-m', 'scripts.metadata_report',
                         '--input', str(source), *extra, '--format', 'zip'],
                        cwd=ROOT, input=envelope, capture_output=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stdout, b'')
                    self.assertNotIn(str(root).encode('utf-8'), result.stderr)
            result = subprocess.run(
                [sys.executable, '-m', 'scripts.metadata_report', '--input', str(root)],
                cwd=ROOT, input=envelope, capture_output=True, timeout=15,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout, b'')

    def test_summary_inventory_matches_all_formats_and_input_modes(self):
        data = fixture()
        data['inventory']['host'] = 'private-fixture-host'
        data['inventory']['graphics']['devices'][0]['name'] = 'private-fixture-device'
        data['inventory']['memory'].update(status='partial', available_bytes=None)
        data['inventory']['storage'].update(used_bytes=90, available_bytes=0)
        raw = encode(data)
        summary = hardware_summary.parse_report(encode(data.pop('inventory')),
                                                output_format='json').encode('utf-8')
        pair = encode(data)
        data['inventory'] = json.loads(summary)
        for fmt in ('json', 'html', 'zip'):
            with self.subTest(format=fmt):
                expected = metadata_report.parse_report(raw, output_format=fmt)
                self.assertEqual(metadata_report.parse_report(
                    encode(data), output_format=fmt, inventory_kind='summary'), expected)
                self.assertEqual(metadata_report.parse_report(
                    pair, inventory_payload=summary, output_format=fmt,
                    inventory_kind='summary'), expected)
                self.assertNotIn(b'private-fixture', expected)

    def test_summary_inventory_preserves_validation_and_combined_limit(self):
        raw = fixture()
        data = copy.deepcopy(raw)
        summary = json.loads(hardware_summary.parse_report(
            encode(raw['inventory']), output_format='json'))
        data['inventory'] = summary
        for supplied, mode in ((raw, 'summary'), (data, 'inventory'), (data, 'unknown')):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                metadata_report.parse_report(encode(supplied), inventory_kind=mode)
        for section, key, value in (
                (None, 'device_identity_verified', True),
                (None, 'host', 'private-host'),
                ('graphics', 'received_records', False),
                ('graphics', 'received_records', 1),
                ('memory', 'available_bytes', False),
                ('cpu', 'extra', 'private-cpu')):
            mutated = copy.deepcopy(data)
            target = mutated['inventory'] if section is None else mutated['inventory'][section]
            target[key] = value
            with self.subTest(section=section, key=key), self.assertRaises(ValueError):
                metadata_report.parse_report(encode(mutated), inventory_kind='summary')
        modified = copy.deepcopy(data)
        modified['references']['references'][0]['sha256'] = 'c' * 64
        with self.assertRaises(ValueError):
            metadata_report.parse_report(encode(modified), inventory_kind='summary')
        pair = encode({key: value for key, value in data.items() if key != 'inventory'})
        payload = encode(summary)
        padded = payload + b' ' * (metadata_report.MAX_INPUT - len(pair) - len(payload))
        self.assertEqual(metadata_report.parse_report(
            pair, inventory_payload=padded, inventory_kind='summary'),
            metadata_report.parse_report(encode(raw)))
        for first, second in (
                (pair, padded + b' '), (encode(data), payload),
                (pair, b'{"a":1,"a":2}'), (pair, b'\xff'), (pair, b'{}')):
            with self.subTest(lengths=(len(first), len(second))), self.assertRaises(ValueError):
                metadata_report.parse_report(first, inventory_payload=second,
                                             inventory_kind='summary')

    def test_real_summary_process_all_formats_without_raw_inventory_files(self):
        data = fixture()
        raw = encode(data)
        summary = subprocess.run(
            [sys.executable, '-m', 'scripts.hardware_summary', '--format', 'json'],
            cwd=ROOT, input=encode(data.pop('inventory')), capture_output=True, timeout=15)
        self.assertEqual(summary.returncode, 0, summary.stderr)
        self.assertEqual(summary.stderr, b'')
        pair = encode(data)
        data['inventory'] = json.loads(summary.stdout)
        envelope = encode(data)
        command = [sys.executable, '-m', 'scripts.metadata_report',
                   '--inventory-kind', 'summary']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'descrição local.json'
            snapshot = root / 'resumo local.json'
            snapshot.write_bytes(summary.stdout)
            for payload, extra in ((envelope, []), (pair, ['--inventory', str(snapshot)])):
                source.write_bytes(payload)
                for fmt in ('json', 'html', 'zip'):
                    expected = metadata_report.parse_report(raw, output_format=fmt)
                    with self.subTest(split=bool(extra), format=fmt, transport='stdin'):
                        result = subprocess.run(
                            command + extra + ['--format', fmt], cwd=ROOT, input=payload,
                            capture_output=True, timeout=15)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout, expected)
                        self.assertEqual(result.stderr, b'')
                    with self.subTest(split=bool(extra), format=fmt, transport='file'):
                        reader, writer = os.pipe()
                        try:
                            result = subprocess.run(
                                command + extra + ['--input', str(source), '--format', fmt],
                                cwd=ROOT, stdin=reader, capture_output=True, timeout=15)
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertEqual(result.stdout, expected)
                            self.assertEqual(result.stderr, b'')
                        finally:
                            os.close(writer)
                            os.close(reader)
            for payload, code in ((b'{"host":"private-host"}', 2),
                                  (encode(fixture()['inventory']), 2), (None, 1)):
                if payload is None:
                    snapshot.unlink()
                else:
                    snapshot.write_bytes(payload)
                result = subprocess.run(
                    command + ['--inventory', str(snapshot), '--format', 'zip'],
                    cwd=ROOT, input=pair, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'private-host', result.stderr)
                self.assertNotIn(str(snapshot).encode('utf-8'), result.stderr)


if __name__ == '__main__':
    unittest.main()
