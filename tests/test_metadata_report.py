"""Provas do fluxo consolidado, com metadados fictícios e sem hardware real."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
