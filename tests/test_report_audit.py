"""Provas do consumidor em lote de documentos sintéticos guardados."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import (hardware_compare, report_audit_view, report_audit_contract, report_audit_compare,
                     workspace_notebook, workspace_package, package_format, workspace_dossier)
from scripts import (benchmark_evidence, benchmark_suite, demo_package, demo_panel,
                     hardware_summary, metadata_report, nvidia_summary, nvidia_telemetry,
                     queue_compare, queue_summary, report_audit)

ROOT = Path(__file__).resolve().parents[1]


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True).encode('utf-8')


def benchmark(suite_id):
    cases = []
    for name, _, _, fixed, sizes, operations, p95 in benchmark_suite.plan_for(suite_id):
        metrics = {'median_ns': 123, 'peak_traced_bytes': 456}
        if p95:
            metrics['p95_ns'] = 123
        result = {**fixed, **{key: 1 for key in sizes}, 'samples': 1}
        if name == 'input':
            result.update(metrics)
        else:
            result['operations'] = {key: dict(metrics) for key in operations}
        cases.append({'benchmark': name, 'result': result})
    return {'schema_version': 1, 'suite': suite_id, 'revision_declared': 'a' * 40,
            'samples': 1, 'environment': {'python': '3.15.3', 'implementation': 'CPython',
                                          'os': 'linux', 'machine': 'x86_64'},
            'cases': cases}


def snapshot(state, attempts):
    counts = dict.fromkeys(queue_summary.STATES, 0)
    counts[state] = 1
    return {'schema_version': 1, 'format_valid': True,
            'jobs': [{'id': 1, 'key': 'private-job', 'adapter_id': 'private-adapter',
                      'state': state, 'attempts': attempts}], 'counts': counts,
            'execution_authorized': False, 'review_verified': False}


def documents():
    fixtures = ROOT / 'tests' / 'fixtures'
    inventory = demo_panel.fixture_inventory()
    summary = hardware_summary.validate_inventory(inventory)
    envelope = {'schema_version': 1, 'inventory': inventory,
                'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
                'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8'))}
    nvidia_raw = {
        'schema_version': 1, 'source': 'nvidia-smi', 'status': 'observed',
        'compute_capabilities_verified': False, 'devices': [
            {'pci_address': '00000000:01:00.0', 'vram_total_bytes': 8192 * 1024**2,
             'driver_version': '620.70'}]}
    nvidia = nvidia_summary.project(nvidia_raw)
    old, new = snapshot('queued', 0), snapshot('failed', 1)
    v1, v2 = benchmark(benchmark_suite.SUITE), benchmark(benchmark_suite.SUITE_V2)
    obs = {'inventory': summary, 'nvidia': nvidia}
    evidence = {'schema_version': 1, 'scope': benchmark_evidence.SCOPE,
                'benchmark': v2, 'before': obs, 'after': copy.deepcopy(obs),
                **dict.fromkeys(benchmark_evidence.FLAGS, False)}
    from tests.test_metadata_verify import documents as native_documents
    telemetry = nvidia_telemetry.result('unavailable')
    compared = nvidia_telemetry.compare_reports(telemetry, telemetry)
    legacy = {'schema_version': 1, 'scope': 'explicit_local_documents',
              'requested': 1, 'counts': {'coherent': 0, 'invalid': 1, 'unreadable': 0},
              'items': [{'position': 1, 'kind': 'a2-json', 'state': 'invalid'}],
              **dict.fromkeys(report_audit_contract.FLAGS, False)}
    comparison = report_audit_compare.compare(legacy, legacy)
    return [('a1-zip', demo_package.build_package()),
            ('a2-json', metadata_report.parse_report(encode(envelope), structured_inventory=True)),
            ('a2-zip', metadata_report.parse_report(encode(envelope), structured_inventory=True,
                                                     output_format='zip')),
            ('queue-summary', encode(queue_summary.summarize_queue(new))),
            ('queue-comparison', encode(queue_compare.compare_snapshots(old, new))),
            ('inventory-summary', encode(summary)), ('nvidia-summary', encode(nvidia)),
            ('benchmark', encode(v1)), ('benchmark', encode(v2)),
            ('benchmark-evidence', encode(evidence)),
            ('a1-fixture', demo_package.build_package()),
            *((kind, encode(data)) for kind, data in native_documents().items()),
            ('nvidia-telemetry', encode(telemetry)),
            ('nvidia-telemetry-comparison', encode(compared)),
            ('inventory-projection', encode(inventory)),
            ('nvidia-inventory', encode(nvidia_raw)),
            ('queue-snapshot', encode(new)),
            ('inventory-comparison', hardware_compare.parse_comparison(encode({
                'schema_version': 1, 'previous': inventory, 'current': inventory}),
                include_vram_distribution=True)),
            ('audit-diagnostic', report_audit_contract.encode_report({
                'schema_version': 1, 'scope': 'explicit_local_documents',
                'requested': 1, 'counts': {'coherent': 0, 'invalid': 1, 'unreadable': 0},
                'items': [{'position': 1, 'kind': 'a2-json', 'state': 'invalid'}],
                **dict.fromkeys(report_audit_contract.FLAGS, False)})),
            ('workspace-notebook', workspace_package.example_notebook()),
            ('workspace-zip', workspace_package.build_package()),
            ('workspace-fixture', workspace_package.build_package()),
            ('audit-comparison', report_audit_compare.render(comparison, 'json'))]


class ReportAuditTests(unittest.TestCase):
    def save(self, root, inputs):
        items = []
        for index, (kind, data) in enumerate(inputs):
            path = root / f'private-document-{index}'
            if data is not None:
                path.write_bytes(data)
            items.append((kind, path))
        return items

    def test_all_contracts_and_no_content_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            inputs = documents()
            items = self.save(Path(directory), inputs)
            result = report_audit.audit(items)
            self.assertEqual(set(report_audit.LIMITS), {kind for kind, _ in items})
            self.assertEqual(result['schema_version'], 8)
            self.assertEqual(result['counts'], {'coherent': len(items), 'invalid': 0, 'unreadable': 0})
            self.assertEqual(result['requested'], len(items))
            self.assertEqual(report_audit.result_code(result), 0)
            self.assertEqual([row['position'] for row in result['items']], list(range(1, len(items)+1)))
            for key, value in result.items():
                if key.endswith('_verified') or key == 'execution_authorized':
                    self.assertIs(value, False)
            for raw in (encode(result), report_audit.render_text(result).encode()):
                for private in (b'private-', b'620.70', b'00000000:01:00.0', b'a' * 40):
                    self.assertNotIn(private, raw)
            self.assertEqual([path.read_bytes() for _, path in items], [data for _, data in inputs])

    def test_mixed_failures_continue_in_order_and_precedence(self):
        valid = dict(documents())['inventory-summary']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            items = self.save(root, [('inventory-summary', valid),
                                     ('inventory-summary', b'{"a":1,"a":2}'),
                                     ('inventory-summary', None),
                                     ('inventory-summary', b'null'),
                                     ('inventory-summary', valid)])
            items.append(('inventory-summary', root))
            result = report_audit.audit(items)
            self.assertEqual([row['state'] for row in result['items']],
                             ['coherent', 'invalid', 'unreadable', 'invalid', 'coherent', 'invalid'])
            self.assertEqual(result['counts'], {'coherent': 2, 'invalid': 3, 'unreadable': 1})
            self.assertEqual(report_audit.result_code(result), 2)
            self.assertEqual(report_audit.result_code(report_audit.audit([items[2]])), 1)

    def test_selection_and_limits_before_reading(self):
        item = ('a2-json', Path('private-input'))
        self.assertEqual(report_audit.PAYLOAD_VALIDATORS.keys(), report_audit.LIMITS.keys())
        # Uma adição só ao registo de limites não pode receber sucesso
        # por ter JSON válido; uma ausência ou entrada inválida de despacho
        # também impede o lote inteiro antes de qualquer leitura.
        for limits, validators in (
                (dict(report_audit.LIMITS, future=16), report_audit.PAYLOAD_VALIDATORS),
                (dict(report_audit.LIMITS, future=16),
                 dict(report_audit.PAYLOAD_VALIDATORS, future=lambda _: None)),
                (dict(report_audit.LIMITS, **{item[0]: True}), report_audit.PAYLOAD_VALIDATORS),
                (dict(report_audit.LIMITS, **{item[0]: 1}), report_audit.PAYLOAD_VALIDATORS),
                (report_audit.LIMITS, {k: v for k, v in report_audit.PAYLOAD_VALIDATORS.items()
                                       if k != item[0]}),
                (report_audit.LIMITS, dict(report_audit.PAYLOAD_VALIDATORS, **{item[0]: None})),
                (report_audit.LIMITS, dict(report_audit.PAYLOAD_VALIDATORS, future=lambda _: None))):
            with (patch.object(report_audit, 'LIMITS', limits),
                  patch.object(report_audit, 'PAYLOAD_VALIDATORS', validators),
                  patch.object(report_audit, 'read_regular_file') as reader):
                with self.assertRaises(ValueError):
                    report_audit.audit([item])
                with self.assertRaises(ValueError):
                    report_audit.validate_payload('future', b'{}')
                with self.assertRaises(ValueError):
                    report_audit.validate_payload(item[0], b'{}')
                reader.assert_not_called()
        for invalid in ([], [item] * 33, [item, ('unknown', item[1])],
                        [item, ('a2-json', 'not-path')], [item, ('a2-json',)],
                        [item, ([], item[1])]):
            with patch.object(report_audit, 'read_regular_file') as reader:
                with self.assertRaises(ValueError):
                    report_audit.audit(invalid)
                reader.assert_not_called()
        for kind, limit in report_audit.LIMITS.items():
            with patch.object(report_audit, 'read_regular_file', return_value=b' ' * (limit + 1)) as reader:
                result = report_audit.audit([(kind, item[1])])
                reader.assert_called_once_with(item[1], limit)
                self.assertEqual(result['counts']['invalid'], 1)
        with patch.object(report_audit, 'read_regular_file', return_value=b'{}') as reader, \
                patch.object(report_audit, 'validate_payload'):
            result = report_audit.audit([item] * report_audit.MAX_ITEMS)
            self.assertEqual(reader.call_count, 32)
            self.assertEqual(result['counts']['coherent'], 32)

    def test_no_format_inference_and_closed_json(self):
        inputs = dict(documents())
        for declared, actual in (('a2-json', 'a2-zip'), ('a1-zip', 'a2-zip'),
                                 ('queue-summary', 'queue-comparison'),
                                 ('benchmark', 'benchmark-evidence'),
                                 ('inventory-summary', 'nvidia-summary')):
            with self.assertRaises(ValueError):
                report_audit.validate_payload(declared, inputs[actual])
        for kind in ('inventory-summary', 'nvidia-summary', 'benchmark', 'benchmark-evidence'):
            for bad in (b'{"x":NaN}', b'{"x":1,"x":2}', b'\xff'):
                with self.assertRaises(ValueError):
                    report_audit.validate_payload(kind, bad)

    def test_cli_complete_diagnostic_even_on_failure(self):
        valid = dict(documents())['inventory-summary']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            items = self.save(root, [('inventory-summary', valid), ('inventory-summary', None),
                                     ('inventory-summary', b'null')])
            base = [sys.executable, '-m', 'scripts.report_audit']
            for count, code in ((1, 0), (2, 1), (3, 2)):
                command = base + [arg for kind, path in items[:count]
                                  for arg in ('--item', kind, str(path))]
                expected = report_audit.audit(items[:count])
                for fmt in ('json', 'text'):
                    result = subprocess.run(command + ['--format', fmt], cwd=ROOT,
                                            input=b'ignored', capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stderr, b'')
                    if fmt == 'json':
                        self.assertEqual(json.loads(result.stdout), expected)
                    else:
                        self.assertEqual(result.stdout, report_audit.render_text(expected).encode())
                    self.assertNotIn(b'private-', result.stdout)
            command = base + ['--item', 'unknown', str(items[0][1])]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b'')
            self.assertNotIn(b'private-', result.stderr)

    def test_direct_html_uses_same_contract_and_preserves_codes(self):
        valid = dict(documents())['inventory-summary']
        with tempfile.TemporaryDirectory() as directory:
            items = self.save(Path(directory), [('inventory-summary', valid),
                ('inventory-summary', None), ('inventory-summary', b'null')])
            for count, code in ((1, 0), (2, 1), (3, 2)):
                command = [sys.executable, '-m', 'scripts.report_audit', '--format', 'html']
                command += [arg for kind, path in items[:count]
                            for arg in ('--item', kind, str(path))]
                result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stderr, b'')
                expected = report_audit.audit(items[:count])
                self.assertEqual(result.stdout,
                                 report_audit_view.render_html(expected, fresh=True).encode())
                self.assertIn('desta invocação'.encode(), result.stdout)
                self.assertNotIn(b'private-', result.stdout)
                self.assertNotIn('documentos originais não foram relidos'.encode(), result.stdout)
            self.assertIs(report_audit.validate_report, report_audit_view.validate_report)
            self.assertIs(report_audit.validate_report, report_audit_contract.validate_report)

    def test_direct_html_checks_write_failure_and_selection_before_io(self):
        item = ('inventory-summary', Path('private-input'))
        argv = ['report_audit', '--item', item[0], str(item[1]), '--format', 'html']
        with patch.object(sys, 'argv', argv), \
                patch.object(report_audit, 'read_regular_file', return_value=b'null'), \
                patch.object(report_audit, 'publish', return_value=1) as writer:
            self.assertEqual(report_audit.main(), 1)
            writer.assert_called_once()
            self.assertIsNone(writer.call_args.args[1])
            self.assertIn(b'<html lang="pt-PT">', writer.call_args.args[0])
        with patch.object(sys, 'argv', argv + ['--item', 'unknown', 'private-input']), \
                patch.object(report_audit, 'read_regular_file') as reader, \
                patch.object(report_audit, 'publish') as writer, \
                patch.object(report_audit, 'report_error', return_value=2):
            self.assertEqual(report_audit.main(), 2)
            reader.assert_not_called()
            writer.assert_not_called()

    def test_version_selection_and_distinct_a1_contracts(self):
        from scripts.package_format import build_stored_package
        from scripts import package_verify, metadata_verify
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            valid = demo_package.build_package()
            members = package_verify.verified_members(valid, 'demo')
            contents = {name: bytes(value) for name, value in members.items()
                        if name != 'SHA256SUMS'}
            contents['painel.html'] += b' '
            altered = build_stored_package('demo', contents)
            items = self.save(root, [('a1-zip', altered), ('a1-fixture', altered),
                                     ('a1-fixture', valid), ('references', None)])
            legacy = report_audit.audit(items[:1])
            self.assertEqual(legacy['schema_version'], 1)
            self.assertEqual(legacy['counts']['coherent'], 1)
            report = report_audit.audit(items)
            self.assertEqual(report['schema_version'], 2)
            self.assertEqual([row['state'] for row in report['items']],
                             ['coherent', 'invalid', 'coherent', 'unreadable'])
            self.assertEqual(report_audit.result_code(report), 2)
            self.assertEqual(report_audit_contract.decode_report(
                report_audit_contract.encode_report(report)), report)
            for original, version in ((legacy, 2), (report, 1)):
                changed = dict(original, schema_version=version)
                with self.assertRaises(ValueError):
                    report_audit_contract.validate_report(changed)
            with patch.object(metadata_verify.demo_package, 'LICENSE_PATH',
                              root / 'missing-license'):
                result = report_audit.audit([items[2], items[0]])
                self.assertEqual([row['state'] for row in result['items']],
                                 ['unreadable', 'coherent'])
                self.assertEqual(report_audit.result_code(result), 1)

    def test_source_documents_versions_limits_and_cli(self):
        contract = report_audit_contract
        inputs = dict(documents())
        kinds = ('inventory-projection', 'nvidia-inventory', 'queue-snapshot')
        self.assertEqual(contract.SOURCE_LIMITS, {
            'inventory-projection': 1_048_576, 'nvidia-inventory': 65_536,
            'queue-snapshot': 3_145_728})
        for kind in kinds:
            report_audit.validate_payload(kind, inputs[kind])
            for malformed in (b'{"private":1,"private":2}', b'{"x":NaN}', b'null', b'\xff'):
                with self.subTest(kind=kind, malformed=malformed), self.assertRaises((ValueError, KeyError, TypeError)):
                    report_audit.validate_payload(kind, malformed)
            with self.assertRaises(ValueError):
                report_audit.validate_payload(kind, b' ' * (contract.LIMITS[kind] + 1))
        # Contradições nos contratos consumidos; não aceitar projeções trocadas.
        inventory = json.loads(inputs[kinds[0]])
        inventory['compute_capabilities_verified'] = True
        nvidia = json.loads(inputs[kinds[1]])
        nvidia['devices'].append(copy.deepcopy(nvidia['devices'][0]))
        queue = json.loads(inputs[kinds[2]])
        queue['counts']['failed'] = 0
        for kind, data, summary in zip(kinds, (inventory, nvidia, queue),
                                      ('inventory-summary', 'nvidia-summary', 'queue-summary')):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    report_audit.validate_payload(kind, encode(data))
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    report_audit.validate_payload(kind, inputs[summary])
        # A versão máxima não depende da ordem, inclusive quando a telemetria precede v4.
        for sequence in (('inventory-summary', 'references', 'nvidia-telemetry', *kinds),
                         (*reversed(kinds), 'nvidia-telemetry', 'references', 'inventory-summary')):
            self.assertEqual(contract.version_for_kinds(sequence), 4)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            items = self.save(root, [('nvidia-telemetry', inputs['nvidia-telemetry']),
                                     (kinds[0], inputs[kinds[0]]), (kinds[1], encode(nvidia)),
                                     (kinds[2], None), (kinds[2], inputs[kinds[2]])])
            report = report_audit.audit(items)
            self.assertEqual(report['schema_version'], 4)
            self.assertEqual(report['counts'], {'coherent': 3, 'invalid': 1, 'unreadable': 1})
            self.assertEqual(report_audit.audit(items[:1])['schema_version'], 3)
            self.assertEqual(report_audit.audit([items[3]])['schema_version'], 4)
            for version in (1, 2, 3, 5):
                with self.assertRaises(ValueError):
                    contract.validate_report(dict(report, schema_version=version))
            with self.assertRaises(ValueError):
                contract.validate_report(dict(report_audit.audit(items[:1]), schema_version=4))
            command = [sys.executable, '-m', 'scripts.report_audit']
            command += [arg for kind, path in items for arg in ('--item', kind, str(path))]
            for fmt in ('json', 'text', 'html'):
                result = subprocess.run(command + ['--format', fmt], cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertNotIn(b'private-', result.stdout)
                self.assertNotIn(b'620.70', result.stdout)
                if fmt == 'json':
                    self.assertEqual(contract.decode_report(result.stdout), report)
                else:
                    self.assertIn('campos consumidos pelo resumo'.encode(), result.stdout)
            saved = root / 'diagnostico.json'
            saved.write_bytes(contract.encode_report(report))
            for _, path in items:
                path.unlink(missing_ok=True)
            result = subprocess.run([sys.executable, '-m', 'scripts.report_audit_view', str(saved)],
                                    cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, report_audit_view.render_html(report).encode())
            self.assertIn(b'contrato v4', result.stdout)
            self.assertIn('campos consumidos pelo resumo'.encode(), result.stdout)

    def test_saved_inventory_comparison_in_mixed_audit(self):
        inputs = dict(documents())
        kind = 'inventory-comparison'
        changed = json.loads(inputs[kind])
        changed['sections']['memory']['available_bytes']['state'] = 'unknown'
        with tempfile.TemporaryDirectory() as directory:
            items = self.save(Path(directory), [('queue-snapshot', inputs['queue-snapshot']),
                (kind, inputs[kind]), ('nvidia-telemetry', inputs['nvidia-telemetry']),
                (kind, encode(changed)), (kind, None)])
            result = report_audit.audit(items)
            self.assertEqual(result['schema_version'], 5)
            self.assertEqual(result['counts'], {'coherent': 3, 'invalid': 1, 'unreadable': 1})
            self.assertEqual(report_audit.audit(items[:1])['schema_version'], 4)
            self.assertEqual(report_audit.audit(items[-1:])['schema_version'], 5)
            self.assertEqual(report_audit_contract.version_for_kinds(
                row['kind'] for row in reversed(result['items'])), 5)
            with self.assertRaises(ValueError):
                report_audit_contract.validate_report(dict(result, schema_version=4))
            with self.assertRaises(ValueError):
                report_audit_contract.validate_report(dict(report_audit.audit(items[:1]), schema_version=5))
            self.assertEqual(report_audit_contract.decode_report(
                report_audit_contract.encode_report(result)), result)
            html = report_audit_view.render_html(result)
            self.assertIn('contrato v5', html)
            self.assertIn('Comparação declarativa de inventários', html)
            self.assertNotIn('private-', html)

    def test_saved_diagnostics_in_mixed_audit_without_reclassification(self):
        contract = report_audit_contract
        kind = 'audit-diagnostic'
        inputs = dict(documents())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # Produzir um diagnóstico real com falhas, depois apagar os originais.
            originals = self.save(root, [('inventory-summary', inputs['inventory-summary']),
                                         ('a2-json', b'null'), ('a2-json', None)])
            original = report_audit.audit(originals)
            self.assertEqual(report_audit.result_code(original), 2)
            for _, path in originals:
                path.unlink(missing_ok=True)
            saved = contract.encode_report(original)
            altered = copy.deepcopy(original)
            altered['counts']['coherent'] += 1
            cases = [('inventory-comparison', inputs['inventory-comparison']),
                     (kind, saved), (kind, encode(altered)), (kind, None),
                     (kind, b' ' * (contract.MAX_INPUT + 1)), (kind, b'null')]
            items = self.save(root, cases)
            result = report_audit.audit(items)
            self.assertEqual(result['schema_version'], 6)
            self.assertEqual(result['counts'], {'coherent': 2, 'invalid': 3, 'unreadable': 1})
            self.assertEqual([row['state'] for row in result['items']],
                             ['coherent', 'coherent', 'invalid', 'unreadable', 'invalid', 'invalid'])
            self.assertEqual(report_audit.result_code(report_audit.audit([items[1]])), 0)
            self.assertEqual(report_audit.audit(items[:1])['schema_version'], 5)
            self.assertEqual(report_audit.audit(items[3:4])['schema_version'], 6)
            for order in (('inventory-comparison', kind), (kind, 'inventory-comparison')):
                self.assertEqual(contract.version_for_kinds(order), 6)
            for version in range(1, 6):
                with self.assertRaises(ValueError):
                    contract.validate_report(dict(result, schema_version=version))
            with self.assertRaises(ValueError):
                contract.validate_report(dict(original, schema_version=6))
            for bad in (b'{"x":1,"x":2}', b'{"x":NaN}', b'\xff'):
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    report_audit.validate_payload(kind, bad)
            # Um diagnóstico v6 também é um documento fechado: validar apenas
            # as suas linhas e contagens, sem recursão nem leituras adicionais.
            with patch.object(report_audit, 'read_regular_file') as reader:
                report_audit.validate_payload(kind, contract.encode_report(result))
                reader.assert_not_called()
            for fmt in ('json', 'text', 'html'):
                command = [sys.executable, '-m', 'scripts.report_audit']
                command += [arg for selected, path in items
                            for arg in ('--item', selected, str(path))]
                completed = subprocess.run(command + ['--format', fmt], cwd=ROOT,
                                           capture_output=True, timeout=30)
                self.assertEqual(completed.returncode, 2, completed.stderr)
                self.assertEqual(completed.stderr, b'')
                self.assertNotIn(b'private-', completed.stdout)
                if fmt == 'json':
                    self.assertEqual(contract.decode_report(completed.stdout), result)
                else:
                    self.assertIn('os originais não são relidos'.encode(), completed.stdout)
            self.assertEqual(items[1][1].read_bytes(), saved)

    def test_workspace_mixed_audit_distinguishes_integrity_and_fixture(self):
        contract = report_audit_contract
        rows = workspace_notebook.decode_notebook(workspace_package.example_notebook())
        rows[0]['title'] = 'private-planning'
        book = workspace_notebook.encode_records(rows)
        contents = workspace_package.contents()
        contents['caderno-exemplo.json'] = book
        changed = package_format.build_stored_package('workspace', contents)
        valid = workspace_package.build_package()
        legacy = dict(documents())['audit-diagnostic']
        inputs = [('audit-diagnostic', legacy), ('workspace-notebook', book),
                  ('workspace-zip', changed), ('workspace-fixture', changed),
                  ('workspace-fixture', valid), ('workspace-notebook', b'null'),
                  ('workspace-zip', None)]
        with tempfile.TemporaryDirectory() as directory:
            items = self.save(Path(directory), inputs)
            result = report_audit.audit(items)
            self.assertEqual(result['schema_version'], 7)
            self.assertEqual([row['state'] for row in result['items']],
                             ['coherent', 'coherent', 'coherent', 'invalid',
                              'coherent', 'invalid', 'unreadable'])
            self.assertEqual(result['counts'], {'coherent': 4, 'invalid': 2, 'unreadable': 1})
            self.assertEqual(report_audit.result_code(result), 2)
            self.assertEqual(report_audit.audit(items[:1])['schema_version'], 6)
            for ordered in (inputs, list(reversed(inputs))):
                self.assertEqual(contract.version_for_kinds(kind for kind, _ in ordered), 7)
            for version in range(1, 7):
                with self.assertRaises(ValueError):
                    contract.validate_report(dict(result, schema_version=version))
            with self.assertRaises(ValueError):
                contract.validate_report(dict(report_audit.audit(items[:1]), schema_version=7))
            for declared, payload in (('workspace-notebook', valid), ('workspace-zip', book),
                                      ('workspace-fixture', book)):
                with self.assertRaises(ValueError):
                    report_audit.validate_payload(declared, payload)
            cmd = [sys.executable, '-m', 'scripts.report_audit']
            for kind, path in items:
                cmd.extend(('--item', kind, str(path)))
            completed = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(completed.returncode, 2, completed.stderr)
            self.assertEqual(completed.stdout, contract.encode_report(result))
            for output in (completed.stdout, report_audit_view.render_html(result).encode(),
                           contract.render_text(result).encode()):
                self.assertNotIn(b'private-planning', output)
                self.assertNotIn(b'private-document-', output)
            # O dossier já aceita o contrato v7 através do consumidor comum.
            dossier = workspace_dossier.build(workspace_package.example_notebook(),
                                              audit=completed.stdout)
            self.assertIn('Pacote portátil (integridade interna)'.encode(), dossier)
            self.assertIn('Inválidos: 2'.encode(), dossier)

    def test_audit_comparison_mixed_v8_and_dossier(self):
        contract = report_audit_contract
        docs = dict(documents())
        valid = docs['audit-comparison']
        wrong = json.loads(valid)
        wrong['requested']['delta'] = 1
        inputs = [('workspace-notebook', docs['workspace-notebook']),
                  ('audit-comparison', valid), ('audit-comparison', encode(wrong)),
                  ('audit-comparison', None), ('audit-comparison', b' ' * (contract.MAX_AUDIT_COMPARISON + 1)),
                  ('audit-diagnostic', docs['audit-diagnostic'])]
        with tempfile.TemporaryDirectory() as directory:
            items = self.save(Path(directory), inputs)
            result = report_audit.audit(items)
            self.assertEqual(result['schema_version'], 8)
            self.assertEqual([row['state'] for row in result['items']],
                             ['coherent', 'coherent', 'invalid', 'unreadable', 'invalid', 'coherent'])
            self.assertEqual(report_audit.result_code(result), 2)
            self.assertEqual(report_audit.audit(items[:1])['schema_version'], 7)
            for ordered in (inputs, list(reversed(inputs))):
                self.assertEqual(contract.version_for_kinds(kind for kind, _ in ordered), 8)
            for version in range(1, 8):
                with self.assertRaises(ValueError):
                    contract.validate_report(dict(result, schema_version=version))
            with self.assertRaises(ValueError):
                contract.validate_report(dict(report_audit.audit(items[:1]), schema_version=8))
            command = [sys.executable, '-m', 'scripts.report_audit']
            for kind, path in items:
                command.extend(('--item', kind, str(path)))
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((completed.returncode, completed.stderr), (2, b''))
            self.assertEqual(completed.stdout, contract.encode_report(result))
            for _, path in items:
                if path.exists():
                    path.unlink()
            html = report_audit_view.render_html(result)
            dossier = workspace_dossier.build(workspace_package.example_notebook(),
                                              audit=completed.stdout)
            self.assertIn('Comparação de diagnósticos guardados', html)
            self.assertIn('marginais e conservação', html)
            self.assertIn('Comparação de diagnósticos guardados'.encode(), dossier)
            self.assertIn('marginais e conservação', contract.render_text(result))
            self.assertNotIn(b'private-document-', dossier)

    def test_native_mixed_cli_and_saved_panel(self):
        from tests.test_metadata_verify import documents as native_documents
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native = native_documents()
            wrong = copy.deepcopy(native['pair'])
            wrong['references']['references'][0]['sha256'] = 'c' * 64
            items = self.save(root, [('pair', encode(native['pair'])),
                                     ('pair', encode(wrong)),
                                     ('adapter', None),
                                     ('exchange-summary', encode(native['exchange-summary']))])
            command = [sys.executable, '-m', 'scripts.report_audit']
            command += [arg for kind, path in items for arg in ('--item', kind, str(path))]
            report = report_audit.audit(items)
            self.assertEqual(report['schema_version'], 2)
            self.assertEqual(report['counts'], {'coherent': 2, 'invalid': 1, 'unreadable': 1})
            for fmt in ('json', 'text', 'html'):
                result = subprocess.run(command + ['--format', fmt], cwd=ROOT,
                                        capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertNotIn(b'private-', result.stdout)
                if fmt == 'json':
                    self.assertEqual(json.loads(result.stdout), report)
                elif fmt == 'html':
                    self.assertEqual(result.stdout,
                                     report_audit_view.render_html(report, fresh=True).encode())
                    self.assertIn(b'contrato v2', result.stdout)
                else:
                    self.assertEqual(result.stdout, report_audit.render_text(report).encode())
            saved = root / 'diagnostic.json'
            saved.write_bytes(report_audit_contract.encode_report(report))
            for _, path in items:
                path.unlink(missing_ok=True)
            result = subprocess.run([sys.executable, '-m', 'scripts.report_audit_view', str(saved)],
                                    cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, report_audit_view.render_html(report).encode())
            self.assertIn(b'contrato v2', result.stdout)

    def test_missing_selected_input_cannot_be_created_as_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing, target, sub = root / 'missing', root / 'diagnostic', root / 'sub'
            sub.mkdir()
            alias = sub / '..' / missing.name
            command = [sys.executable, '-m', 'scripts.report_audit',
                       '--item', 'queue-summary', str(missing)]
            for fmt in ('json', 'text', 'html'):
                with self.subTest(format=fmt):
                    def run(*extra):
                        return subprocess.run(command + ['--format', fmt, *extra],
                                              cwd=ROOT, capture_output=True, timeout=30)
                    legacy = run()
                    self.assertEqual((legacy.returncode, legacy.stderr), (1, b''))
                    self.assertTrue(legacy.stdout)
                    for destination in (missing, alias):
                        result = run('--output', str(destination))
                        self.assertEqual((result.returncode, result.stdout), (1, b''))
                        self.assertTrue(result.stderr)
                        self.assertFalse(missing.exists())
                        self.assertEqual(set(root.iterdir()), {sub})
                    result = run('--output', str(target))
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (1, b'', b''))
                    self.assertEqual(target.read_bytes(), legacy.stdout)
                    self.assertFalse(missing.exists())
                    target.unlink()

    def test_explicit_output_preserves_documents_and_diagnostic_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            good, bad, missing, target = (root / name for name in ('good', 'bad', 'missing', 'out'))
            valid = encode(queue_summary.summarize_queue(snapshot('failed', 1)))
            good.write_bytes(valid)
            bad.write_bytes(b'null')
            base = [sys.executable, '-m', 'scripts.report_audit']
            for items, code in (((good,), 0), ((good, missing), 1),
                                ((good, bad, missing), 2)):
                command = base + [arg for path in items
                                  for arg in ('--item', 'queue-summary', str(path))]
                for fmt in ('json', 'text', 'html'):
                    with self.subTest(code=code, format=fmt):
                        def run(*extra):
                            return subprocess.run(command + ['--format', fmt, *extra],
                                                  cwd=ROOT, capture_output=True, timeout=30)
                        legacy = run()
                        self.assertEqual((legacy.returncode, legacy.stderr), (code, b''))
                        self.assertTrue(legacy.stdout)
                        result = run('--output', str(target))
                        self.assertEqual((result.returncode, result.stdout, result.stderr),
                                         (code, b'', b''))
                        self.assertEqual(target.read_bytes(), legacy.stdout)
                        for path, expected in ((good, valid), (bad, b'null'), (target, legacy.stdout)):
                            collision = run('--output', str(path))
                            self.assertEqual((collision.returncode, collision.stdout), (1, b''))
                            self.assertTrue(collision.stderr)
                            self.assertEqual(path.read_bytes(), expected)
                        target.unlink()
                        invalid = run('--output', str(target), '--item', 'unknown', str(good))
                        self.assertEqual((invalid.returncode, invalid.stdout), (2, b''))
                        self.assertEqual(set(root.iterdir()), {good, bad})
