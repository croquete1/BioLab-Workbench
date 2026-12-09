"""Provas da exportação HTML local sem modificar o contrato JSON."""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import demo_panel, metadata_report

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def envelope():
    return {
        'schema_version': 1,
        'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }


def encode(data):
    return json.dumps(data).encode('utf-8')


class HtmlReport(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.tags = []
        self.text = []
        self.ids = set()
        self.regions = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attributes = dict(attrs)
        if 'id' in attributes:
            self.ids.add(attributes['id'])
        if tag == 'section':
            self.regions.append(attributes)
        for key in ('href', 'src'):
            if key in attributes and not attributes[key].startswith('#'):
                raise AssertionError('Referência externa inesperada.')

    def handle_data(self, data):
        self.text.append(data)


class MetadataHtmlTests(unittest.TestCase):
    def render(self, data):
        return metadata_report.parse_report(encode(data), output_format='html').decode('utf-8')

    def test_complete_report_and_internal_navigation(self):
        data = envelope()
        page = self.render(data)
        self.assertEqual(page, self.render(data))
        dom = HtmlReport(page)
        self.assertEqual(dom.tags.count('table'), 2)
        self.assertEqual(dom.tags.count('tr'), 9)  # 2 cabeçalhos, 3 referências, 4 diferenças.
        self.assertEqual(len(dom.regions), 4)
        for region in dom.regions:
            self.assertIn(region['aria-labelledby'], dom.ids)
            self.assertEqual(region['tabindex'], '-1')
        self.assertNotIn('script', dom.tags)
        self.assertNotIn('form', dom.tags)
        for entry in data['comparison']['entries']:
            self.assertIn(entry['identifier'], dom.text)
            for key in ('previous_sha256', 'current_sha256'):
                self.assertIn(entry[key] or 'Ausente no manifesto', dom.text)
        self.assertEqual(page.count('Ausente no manifesto'), 2)
        self.assertIn('Conteúdo não verificado; revisão não verificada', page)
        self.assertIn('capacidade de cálculo não verificada', page)

    def test_inventory_fields_not_consumed_are_not_rendered(self):
        data = envelope()
        data['inventory']['host'] = '<script>private-fixture</script>'
        data['inventory']['graphics']['devices'][0]['name'] = 'private-device'
        page = self.render(data)
        self.assertNotIn('private-fixture', page)
        self.assertNotIn('private-device', page)
        self.assertIn('disponível 0 bytes', page)

    def test_rejects_mismatched_and_malformed_envelopes(self):
        data = envelope()
        for key, value in [('identifier', '<script>'), ('sha256', 'c' * 64)]:
            modified = copy.deepcopy(data)
            modified['references']['references'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.render(modified)
        for payload in (b'{}', b'\xff', b' ' * (metadata_report.MAX_INPUT + 1)):
            with self.assertRaises(ValueError):
                metadata_report.parse_report(payload, output_format='html')

    def test_maximum_comparison_and_reference_count(self):
        data = envelope()
        a, b = 'a' * 64, 'b' * 64
        current = [{'identifier': f'new-{i:03}', 'sha256': a} for i in range(256)]
        entries = [
            {'identifier': entry['identifier'], 'state': 'added',
             'previous_sha256': None, 'current_sha256': a} for entry in current
        ] + [
            {'identifier': f'old-{i:03}', 'state': 'removed',
             'previous_sha256': b, 'current_sha256': None} for i in range(256)
        ]
        data['references'].update(reference_count=256, references=current)
        data['comparison'].update(added=256, removed=256, changed=0, unchanged=0, entries=entries)
        dom = HtmlReport(self.render(data))
        self.assertEqual(dom.tags.count('tr'), 770)
        self.assertEqual(dom.text.count('Ausente no manifesto'), 512)

    def test_process_formats_and_rejection_without_partial_output(self):
        data = envelope()
        command = [sys.executable, '-m', 'scripts.metadata_report']
        def run(args, payload):
            return subprocess.run(command + args, input=payload, cwd=ROOT,
                                  capture_output=True, timeout=15)
        payload = encode(data)
        default = run([], payload)
        explicit = run(['--format', 'json'], payload)
        html = run(['--format', 'html'], payload)
        for result in (default, explicit, html):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b'')
        self.assertEqual(default.stdout, explicit.stdout)
        self.assertEqual(default.stdout, metadata_report.parse_report(payload))
        self.assertEqual(html.stdout, self.render(data).encode('utf-8'))
        for args, invalid in [(['--format', 'html'], b'{}'), (['--format', 'pdf'], payload)]:
            failed = run(args, invalid)
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(failed.stdout, b'')


if __name__ == '__main__':
    unittest.main()
