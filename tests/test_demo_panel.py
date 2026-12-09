"""Validação estrutural do painel de demonstração, sem browser ou rede."""
from html.parser import HTMLParser
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter_ns
import subprocess
import sys
import unittest
from unittest.mock import patch
from io import StringIO

from scripts import demo_panel
from scripts.hardware_summary import parse_report


class PanelParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.attributes = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)


def parse(page):
    parser = PanelParser()
    parser.feed(page)
    parser.close()
    return parser


class DemoPanelTests(unittest.TestCase):
    def test_semantics_and_navigation(self):
        panel = parse(demo_panel.render_panel())
        self.assertEqual(panel.tags.count('h1'), 1)
        self.assertEqual(panel.tags.count('main'), 1)
        self.assertEqual(panel.tags.count('h2'), 5)
        self.assertIn(('html', {'lang': 'pt-PT'}), panel.attributes)
        ids = [attrs['id'] for _, attrs in panel.attributes if 'id' in attrs]
        links = [attrs['href'] for tag, attrs in panel.attributes if tag == 'a']
        self.assertEqual(len(ids), len(set(ids)))
        sections = {'registos', 'referencias', 'comparacao', 'inventario', 'limites'}
        self.assertEqual(set(ids), {'conteudo'} | sections |
                         {'titulo-' + section for section in sections})
        self.assertEqual({link[1:] for link in links}, {'conteudo'} | sections)
        self.assertTrue(all(link.startswith('#') and link[1:] in ids for link in links))
        self.assertIn('caption', panel.tags)
        self.assertIn('summary', panel.tags)
        self.assertEqual([a['scope'] for tag, a in panel.attributes if tag == 'th'],
                         ['col', 'col', 'row', 'row'])

    def test_each_region_is_named_by_its_visible_heading(self):
        panel = parse(demo_panel.render_panel())
        regions = [(i, attrs) for i, (tag, attrs) in enumerate(panel.attributes)
                   if tag == 'section']
        self.assertEqual(len(regions), 5)
        for index, attrs in regions:
            with self.subTest(section=attrs['id']):
                # O título visível é o primeiro elemento da região e dá-lhe o nome.
                expected = 'titulo-' + attrs['id']
                self.assertEqual(attrs['aria-labelledby'], expected)
                self.assertEqual(attrs['tabindex'], '-1')
                self.assertEqual(panel.attributes[index + 1], ('h2', {'id': expected}))

    def test_skip_link_precedes_navigation_and_targets_focusable_main(self):
        panel = parse(demo_panel.render_panel())
        links = [attrs for tag, attrs in panel.attributes if tag == 'a']
        self.assertEqual(links[0], {'class': 'skip-link', 'href': '#conteudo'})
        self.assertIn(('main', {'id': 'conteudo', 'tabindex': '-1'}), panel.attributes)
        # O destino recebe foco por navegação, sem introduzir uma paragem Tab extra.
        self.assertNotIn(('main', {'id': 'conteudo', 'tabindex': '0'}), panel.attributes)

    def test_no_external_content_or_execution_controls(self):
        panel = parse(demo_panel.render_panel())
        forbidden = {'script', 'iframe', 'object', 'embed', 'form', 'input',
                     'button', 'link', 'img', 'audio', 'video'}
        self.assertFalse(forbidden.intersection(panel.tags))
        for _, attrs in panel.attributes:
            self.assertFalse(any(key.startswith('on') or key in ('src', 'srcset', 'action')
                                 for key in attrs))
        self.assertNotIn('url(', demo_panel.render_panel().lower())

    def test_fixture_labels_and_declared_references(self):
        panel = parse(demo_panel.render_panel())
        text = ' '.join(panel.text)
        for label in ('Demonstração com dados fictícios', 'Estado: pendente',
                      'Estado: falhou', 'Estado: cancelado', 'não avaliada',
                      'Conteúdo não verificado', 'Revisão não verificada',
                      'fixture-1', 'fixture-2', 'a' * 64, 'b' * 64):
            self.assertIn(label, text)
        self.assertIn('F06.3 permanece aberta', text)

    def test_references_match_shared_cli_fixture(self):
        path = Path(__file__).parent / 'fixtures' / 'panel-references-v1.json'
        expected = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(demo_panel.fixture_references(), expected)
        section = demo_panel.render_panel().split('<section id="referencias" aria-labelledby="titulo-referencias" tabindex="-1">', 1)[1]
        section = section.split('</section>', 1)[0]
        self.assertIn(f"Referências: {expected['reference_count']}", section)
        rows = section.split('<tbody>', 1)[1].split('</tbody>', 1)[0].split('<tr>')[1:]
        self.assertEqual(len(rows), len(expected['references']))
        for row, entry in zip(rows, expected['references']):
            self.assertIn('<th scope="row">' + entry['identifier'] + '</th>', row)
            self.assertIn('<code>' + entry['sha256'] + '</code>', row)
        self.assertIn('Conteúdo não verificado', section)
        self.assertIn('Revisão não verificada', section)

    def test_generation_baseline_is_deterministic(self):
        expected = demo_panel.render_panel().encode('utf-8')
        for _ in range(10):
            demo_panel.render_panel().encode('utf-8')
        samples = []
        for _ in range(100):
            start = perf_counter_ns()
            actual = demo_panel.render_panel().encode('utf-8')
            samples.append(perf_counter_ns() - start)
            # A medição exclui a asserção; todos os resultados têm de ser idênticos.
            self.assertEqual(actual, expected)
        self.assertGreater(len(expected), 0)
        # Tempos em runners partilhados são observações, não um gate de latência.
        print('PANEL_BASELINE ' + json.dumps({
            'system': platform.system(), 'python': platform.python_version(),
            'warmups': 10, 'samples': len(samples), 'utf8_bytes': len(expected),
            'median_ns': median(samples), 'max_ns': max(samples),
        }, sort_keys=True), flush=True)

    def test_comparison_matches_shared_cli_fixture(self):
        path = Path(__file__).parent / 'fixtures' / 'panel-comparison-v1.json'
        expected = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(demo_panel.fixture_comparison(), expected)
        section = demo_panel.render_panel().split('<section id="comparacao" aria-labelledby="titulo-comparacao" tabindex="-1">', 1)[1]
        section = section.split('</section>', 1)[0]
        cards = section.split('<article>')[1:]
        self.assertEqual(len(cards), len(expected['entries']))
        labels = {'added': 'Adicionada', 'removed': 'Removida',
                  'changed': 'Alterada', 'unchanged': 'Inalterada'}
        for card, entry in zip(cards, expected['entries']):
            with self.subTest(identifier=entry['identifier']):
                self.assertIn('<h3>' + entry['identifier'] + '</h3>', card)
                self.assertIn('Estado: ' + labels[entry['state']], card)
                for label, field in [('anterior', 'previous_sha256'), ('atual', 'current_sha256')]:
                    value = entry[field]
                    display = 'Ausente no manifesto' if value is None else '<code>' + value + '</code>'
                    self.assertIn('<dt>SHA-256 ' + label + '</dt><dd>' + display + '</dd>', card)
        for label, field in [('Adicionadas', 'added'), ('Removidas', 'removed'),
                             ('Alteradas', 'changed'), ('Inalteradas', 'unchanged')]:
            self.assertIn(f"{label}: {expected[field]}", section)
        self.assertIn('Conteúdo e revisão não verificados', section)

    def test_inventory_uses_existing_consumer(self):
        expected = parse_report(json.dumps(demo_panel.fixture_inventory()).encode('utf-8'))
        panel = parse(demo_panel.render_panel())
        self.assertIn(expected, panel.text)
        self.assertIn('disponível 0 bytes', expected)
        self.assertIn('total desconhecido', expected)
        self.assertIn('Fonte da contagem do processo: API Python (os.process_cpu_count)', expected)
        with patch.object(demo_panel, 'parse_report', side_effect=ValueError):
            with self.assertRaises(ValueError):
                demo_panel.render_panel()

    def test_invalid_fixtures_never_publish_html(self):
        for factory, field in [('fixture_references', 'reference_count'),
                               ('fixture_comparison', 'changed')]:
            with self.subTest(factory=factory):
                invalid = getattr(demo_panel, factory)()
                invalid[field] += 1
                with patch.object(demo_panel, factory, return_value=invalid):
                    with self.assertRaises(ValueError):
                        demo_panel.render_panel()
                    with patch.object(sys, 'argv', ['demo_panel.py']), \
                         patch.object(sys, 'stdout', StringIO()) as output, \
                         patch.object(sys, 'stderr', StringIO()) as errors:
                        self.assertEqual(demo_panel.main(), 2)
                        self.assertEqual(output.getvalue(), '')
                        self.assertIn('Fixture de demonstração inválida', errors.getvalue())

    def test_rendered_text_is_escaped(self):
        with patch.object(demo_panel, 'parse_report', return_value='<script>fixture</script>'):
            page = demo_panel.render_panel()
        self.assertIn('&lt;script&gt;fixture&lt;/script&gt;', page)
        self.assertNotIn('script', parse(page).tags)

    def test_process_emits_deterministic_utf8_and_rejects_arguments(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/demo_panel.py'
        command = [sys.executable, str(script)]
        result = subprocess.run(command, input=b'', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode('utf-8'), demo_panel.render_panel())
        self.assertEqual(result.stderr, b'')
        invalid = subprocess.run(command + ['--run'], input=b'', capture_output=True, timeout=15)
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(invalid.stdout, b'')


if __name__ == '__main__':
    unittest.main()
