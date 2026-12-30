"""Dossier local: contratos existentes, ficheiros reais e falhas sem saída parcial."""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import metadata_report, report_audit, report_audit_contract, workspace_dossier
from tests.test_metadata_report import fixture, encode
from tests.test_process_limits_summary import sample

ROOT = Path(__file__).resolve().parents[1]


def notebook():
    return {'schema_version': 1, 'records': [{
        'id': 1, 'title': '<script>alert(1)</script>', 'state': 'revisto',
        'objective': 'Fixture local', 'notes': 'Texto & notas',
    }]}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.ids = []
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if 'href' in attrs:
            self.hrefs.append(attrs['href'])
        if 'src' in attrs or any(key.startswith('on') for key in attrs):
            raise AssertionError('Conteúdo ativo inesperado.')


class WorkspaceDossierTests(unittest.TestCase):
    def test_process_limits_present_only_for_verified_projection(self):
        data = encode(dict(fixture(), inventory=sample('Windows')))
        args = dict(inventory_kind='process', structured_inventory=True)
        raw = metadata_report.parse_report(data, **args)
        package = metadata_report.parse_report(data, output_format='zip', **args)
        book = encode(notebook())
        page = workspace_dossier.build(book, metadata_json=raw)
        self.assertEqual(page, workspace_dossier.build(book, metadata_zip=package))
        self.assertIn(b'Limites declarados do processo', page)
        self.assertIn(b'4,55%', page)
        self.assertNotIn(b'private-hostname', page)
        with self.assertRaises(ValueError):
            workspace_dossier.build(book, metadata_json=raw.replace(
                b'"resources_reserved":false', b'"resources_reserved":true'))

    def test_metadata_formats_equal_and_literal_text(self):
        raw = encode(fixture())
        metadata_json = metadata_report.parse_report(raw)
        metadata_zip = metadata_report.parse_report(raw, output_format='zip')
        page = workspace_dossier.build(encode(notebook()), metadata_json=metadata_json)
        self.assertEqual(page, workspace_dossier.build(
            encode(notebook()), metadata_zip=metadata_zip))
        self.assertIn(b'&lt;script&gt;alert(1)&lt;/script&gt;', page)
        self.assertIn(b'Texto &amp; notas', page)
        parser = Page()
        parser.feed(page.decode('utf-8'))
        self.assertFalse(set(parser.tags) & {'script', 'iframe', 'object', 'form', 'img'})
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertTrue(all(href.startswith('#') and href[1:] in parser.ids
                            for href in parser.hrefs))

    def test_real_audit_failures_preserved_and_no_original_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-original.json'
            path.write_bytes(b'null')
            report = report_audit.audit([('a2-json', path), ('a2-json', path.with_suffix('.missing'))])
            path.unlink()
            result = workspace_dossier.build(
                encode(notebook()), audit=report_audit_contract.encode_report(report))
            self.assertIn('Inválidos: 1'.encode(), result)
            self.assertIn(b'Falhas de leitura: 1', result)
            self.assertNotIn(b'private-original', result)
            self.assertIn('Não foi fornecido relatório A2'.encode(), result)

    def test_notebook_closed_contract_and_utf16_limit(self):
        for bad in (b'null', b'\xff', b'{"schema_version":1,"schema_version":1,"records":[]}',
                    b' ' * (workspace_dossier.MAX_NOTEBOOK + 1)):
            with self.subTest(bad=bad[:20]), self.assertRaises(ValueError):
                workspace_dossier.decode_notebook(bad)
        for key, value in (('id', True), ('id', 0), ('title', '🙂' * 51),
                           ('notes', '\x00'), ('state', 'executado'), ('title', '\ud800')):
            data = notebook()
            data['records'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                workspace_dossier.decode_notebook(encode(data))
        data = notebook()
        data['records'].append(copy.deepcopy(data['records'][0]))
        with self.assertRaises(ValueError):
            workspace_dossier.decode_notebook(encode(data))
        data = notebook()
        data['records'][0]['title'] = '🙂' * 50
        self.assertEqual(workspace_dossier.decode_notebook(encode(data)), data['records'])

    def test_cli_complete_dossier_and_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            book, meta, audit = (root / name for name in ('book.json', 'a2.zip', 'audit.json'))
            book.write_bytes(encode(notebook()))
            meta.write_bytes(metadata_report.parse_report(encode(fixture()), output_format='zip'))
            report = report_audit.audit([('a2-zip', meta)])
            audit.write_bytes(report_audit_contract.encode_report(report))
            cmd = [sys.executable, '-m', 'scripts.workspace_dossier',
                   '--notebook', str(book), '--metadata-zip', str(meta), '--audit', str(audit)]
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, workspace_dossier.build(
                book.read_bytes(), metadata_zip=meta.read_bytes(), audit=audit.read_bytes()))
            self.assertEqual(result.stderr, b'')
            for invalid in (b'null', b'{"x":1,"x":2}'):
                audit.write_bytes(invalid)
                result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual((result.returncode, result.stdout), (2, b''))
            audit.unlink()
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            book.write_bytes(b'null')
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((result.returncode, result.stdout), (2, b''))

    def test_absence_and_exclusive_metadata(self):
        with self.assertRaises(ValueError):
            workspace_dossier.build(encode(notebook()))
        with self.assertRaises(ValueError):
            workspace_dossier.build(encode(notebook()), metadata_json=b'', metadata_zip=b'')


if __name__ == '__main__':
    unittest.main()
