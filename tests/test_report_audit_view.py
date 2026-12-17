"""Provas do percurso auditor -> diagnóstico guardado -> painel offline."""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import demo_panel, hardware_summary, report_audit, report_audit_view as view

ROOT = Path(__file__).resolve().parents[1]


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True).encode('utf-8')


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.links = []
        self.tags = []
        self.regions = []
        self.row_headers = 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attrs = dict(attrs)
        if 'id' in attrs:
            if attrs['id'] in self.ids:
                raise AssertionError('Identificador HTML repetido.')
            self.ids.add(attrs['id'])
        if 'href' in attrs:
            self.links.append(attrs['href'])
        if 'src' in attrs:
            raise AssertionError('Recurso externo ou incorporado inesperado.')
        if attrs.get('role') == 'region':
            self.regions.append(attrs)
        if tag == 'th' and attrs.get('scope') == 'row':
            self.row_headers += 1


def diagnostic(root):
    valid, invalid, missing = (root / name for name in
                               ('private-valid', 'private-invalid', 'private-missing'))
    valid.write_bytes(encode(hardware_summary.validate_inventory(demo_panel.fixture_inventory())))
    invalid.write_bytes(b'{"private-field":true}')
    return report_audit.audit([('inventory-summary', valid), ('benchmark', invalid),
                               ('inventory-summary', missing), ('inventory-summary', valid)])


class AuditViewTests(unittest.TestCase):
    def test_producer_roundtrip_and_presentation_after_removing_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = diagnostic(root)
            self.assertEqual(report['counts'], {'coherent': 2, 'invalid': 1, 'unreadable': 1})
            for path in root.iterdir():
                path.unlink()
            path = root / 'diagnostico.json'
            path.write_bytes(encode(report))
            self.assertEqual(view.decode_report(path.read_bytes()), report)
            self.assertEqual(view.counts_by_kind(report),
                             {'inventory-summary': {'coherent': 2, 'invalid': 0, 'unreadable': 1},
                              'benchmark': {'coherent': 0, 'invalid': 1, 'unreadable': 0}})
            for fmt in ('html', 'text', 'json'):
                result = subprocess.run([sys.executable, '-m', 'scripts.report_audit_view',
                                         str(path), '--format', fmt], cwd=ROOT,
                                        capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertEqual(result.stdout, view.render(report, fmt))
                self.assertNotIn(b'private-', result.stdout)
            self.assertEqual(list(root.iterdir()), [path])

    def test_accessible_static_html_and_maximum_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = diagnostic(root)
            report['items'] = [{'position': i + 1,
                                'kind': view.KINDS[i % len(view.KINDS)],
                                'state': view.STATES[i % len(view.STATES)]}
                               for i in range(report_audit.MAX_ITEMS)]
            report['schema_version'] = 8
            report['requested'] = len(report['items'])
            report['counts'] = {state: sum(row['state'] == state for row in report['items'])
                                for state in view.STATES}
            page = Page()
            html = view.render_html(report)
            page.feed(html)
            self.assertEqual(page.tags.count('table'), 2)
            self.assertEqual(page.row_headers, 32 + len(view.KINDS))
            self.assertEqual(len(page.regions), 2)
            self.assertTrue(all(region['tabindex'] == '0' and region['aria-label']
                                for region in page.regions))
            self.assertTrue(all(link.startswith('#') and link[1:] in page.ids for link in page.links))
            self.assertTrue(set(('script', 'iframe', 'object', 'form', 'img', 'link')).isdisjoint(page.tags))
            self.assertIn('Documentos solicitados: 32', html)
            self.assertIn('contrato v8', html)
            self.assertIn('correspondência com checkout local', html)
            self.assertIn('Diagnóstico de conferência guardado', html)
            self.assertIn('os originais não são relidos', html)
            self.assertEqual(set(view.KIND_LABELS), set(view.KINDS))
            self.assertIn('campos consumidos pelo resumo', html)
            self.assertIn('não foram relidos', html)
            self.assertIn('Não é o código de saída observado', html)
            self.assertEqual(view.decode_report(encode(report)), report)
            self.assertEqual(view.render_html(report), html)
            self.assertLessEqual(len(encode(report)), view.MAX_INPUT)

    def test_closed_contract_and_conservation(self):
        with tempfile.TemporaryDirectory() as directory:
            report = diagnostic(Path(directory))
            for mutate in (
                    lambda x: x.update(schema_version=True),
                    lambda x: x.update(scope='other'),
                    lambda x: x.update(requested=True),
                    lambda x: x.update(requested=0),
                    lambda x: x.update(requested=33),
                    lambda x: x.update(execution_authorized=True),
                    lambda x: x.update(authenticity_verified=0),
                    lambda x: x.update(extra='private'),
                    lambda x: x['counts'].update(invalid=True),
                    lambda x: x['counts'].update(unreadable=-1),
                    lambda x: x['counts'].update(extra=0),
                    lambda x: x['counts'].update(coherent=1, invalid=2),
                    lambda x: x['items'].reverse(),
                    lambda x: x['items'].pop(),
                    lambda x: x['items'][0].update(position=True),
                    lambda x: x['items'][0].update(kind='unknown'),
                    lambda x: x['items'][0].update(state='unknown'),
                    lambda x: x['items'][0].update(path='private'),
                    lambda x: x['items'][0].update(state=[])):
                altered = copy.deepcopy(report)
                mutate(altered)
                with self.assertRaises(ValueError):
                    view.decode_report(encode(altered))
                for consumer in (view.render_html, view.counts_by_kind, view.result_code,
                                 view.render_text, view.encode_report, report_audit.result_code,
                                 report_audit.render_text):
                    with self.subTest(consumer=consumer.__name__), self.assertRaises(ValueError):
                        consumer(altered)
                for fmt in ('html', 'text', 'json'):
                    with self.assertRaises(ValueError):
                        view.render(altered, fmt)

    def test_cli_malformed_and_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-input'
            command = [sys.executable, '-m', 'scripts.report_audit_view', str(path)]
            for data, code in ((None, 1), (b'null', 2), (b'{"x":1,"x":2}', 2),
                               (b'{"x":NaN}', 2), (b'\xff', 2),
                               (b' ' * (view.MAX_INPUT + 1), 2)):
                if data is not None:
                    path.write_bytes(data)
                result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'private-', result.stderr)

    def test_current_and_saved_presentation_have_identical_tables_and_distinct_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            report = diagnostic(Path(directory))
            saved, current = view.render_html(report), view.render_html(report, fresh=True)
            # Cada fronteira pública valida uma vez; os percursos internos
            # reutilizam somente o relatório acabado de conferir.
            for fmt in ('html', 'text', 'json'):
                expected = view.render(report, fmt)
                with patch.object(view, 'validate_report', wraps=view.validate_report) as check:
                    self.assertEqual(view.render(report, fmt), expected)
                    check.assert_called_once_with(report)
            with patch.object(view, 'validate_report', wraps=view.validate_report) as check:
                self.assertEqual(view.render_html(report), saved)
                check.assert_called_once_with(report)
            import re
            self.assertEqual(re.findall(r'<tbody>.*?</tbody>', saved, re.S),
                             re.findall(r'<tbody>.*?</tbody>', current, re.S))
            self.assertIn('Diagnóstico de conferência guardado', saved)
            self.assertIn('Diagnóstico de conferência desta invocação', current)
            self.assertIn('Não é o código de saída observado', saved)
            self.assertIn('depende também do sucesso da escrita', current)
            self.assertNotIn('não foram relidos', current)
            with self.assertRaises(ValueError):
                view.render_html(report, fresh=1)

    def test_explicit_output_saved_view_preserves_source_and_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = diagnostic(root)
            saved, target = root / 'saved.json', root / 'out'
            original = view.encode_report(report)
            saved.write_bytes(original)
            for path in (root / 'private-valid', root / 'private-invalid'):
                path.unlink()
            for fmt in ('json', 'text', 'html'):
                with self.subTest(format=fmt):
                    command = [sys.executable, '-m', 'scripts.report_audit_view',
                               str(saved), '--format', fmt]
                    def run(*extra):
                        return subprocess.run(command + list(extra), cwd=ROOT,
                                              capture_output=True, timeout=30)
                    legacy = run()
                    self.assertEqual((legacy.returncode, legacy.stderr), (0, b''))
                    self.assertTrue(legacy.stdout)
                    result = run('--output', str(target))
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (0, b'', b''))
                    self.assertEqual(target.read_bytes(), legacy.stdout)
                    for path, expected in ((saved, original), (target, legacy.stdout)):
                        collision = run('--output', str(path))
                        self.assertEqual((collision.returncode, collision.stdout), (1, b''))
                        self.assertTrue(collision.stderr)
                        self.assertEqual(path.read_bytes(), expected)
                    target.unlink()
                    saved.write_bytes(b'null')
                    result = run('--output', str(target))
                    self.assertEqual((result.returncode, result.stdout), (2, b''))
                    self.assertEqual(set(root.iterdir()), {saved})
                    saved.unlink()
                    result = run('--output', str(target))
                    self.assertEqual((result.returncode, result.stdout), (1, b''))
                    self.assertEqual(list(root.iterdir()), [])
                    saved.write_bytes(original)
