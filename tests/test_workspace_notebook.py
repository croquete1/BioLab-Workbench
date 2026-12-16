"""Caderno autónomo: contrato HTML e percurso real num Chromium preexistente."""
import json
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import unittest

from tests.browser_support import BrowserDirectory
from tests.e2e_demo_browser import browser_path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'workbench' / 'notebook.html'


class NotebookParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.labels = []
        self.external = []
        self.result = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'label':
            self.labels.append(attrs['for'])
        if tag == 'pre' and attrs.get('id') == 'notebook-test':
            self.result = []
        if tag in ('iframe', 'object', 'embed', 'link') or 'src' in attrs:
            self.external.append(tag)

    def handle_data(self, data):
        if self.result is not None:
            self.result.append(data)

    def handle_endtag(self, tag):
        if tag == 'pre' and isinstance(self.result, list):
            self.result = json.loads(''.join(self.result))


PROBE = r"""
<script>
(async () => {
  const $ = id => document.getElementById(id);
  const outcomes = [];
  const check = (name, value) => {
    if (!value) throw new Error(name);
    outcomes.push(name);
  };
  window.confirm = () => true;
  const click = text => Array.from(document.querySelectorAll('button'))
    .find(button => button.textContent === text).click();
  const load = bytes => new Promise(resolve => {
    const input = $('importar');
    const observer = new MutationObserver(() => {
      if (!input.disabled) { observer.disconnect(); resolve(); }
    });
    observer.observe($('status'), {childList: true, subtree: true});
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], 'caderno.json'));
    input.files = transfer.files;
    input.dispatchEvent(new Event('change'));
  });
  try {
    $('titulo').value = '<img src=x onerror=alert(1)>';
    $('objetivo').value = 'Fixture de software';
    $('guardar').click();
    check('create-and-text', $('contagem').textContent === '(1/1)'
      && $('lista').textContent.includes('<img src=x onerror=alert(1)>')
      && !$('lista').querySelector('img'));
    click('Editar 1');
    $('titulo').value = 'Registo editado';
    $('fase').value = 'preparacao';
    $('guardar').click();
    check('edit', $('lista').textContent.includes('Registo editado'));
    $('filtro').value = 'revisto';
    $('filtro').dispatchEvent(new Event('change'));
    check('filter', $('contagem').textContent === '(0/1)');
    $('filtro').value = '';
    $('filtro').dispatchEvent(new Event('change'));
    $('pesquisa').value = 'não existe';
    $('pesquisa').dispatchEvent(new Event('input'));
    check('search', $('contagem').textContent === '(0/1)');
    $('pesquisa').value = '';
    $('pesquisa').dispatchEvent(new Event('input'));
    let exported;
    URL.createObjectURL = blob => { exported = blob; return 'blob:invalid-test'; };
    document.addEventListener('click', event => {
      if (event.target instanceof HTMLAnchorElement) event.preventDefault();
    });
    $('exportar').click();
    const saved = await exported.text();
    check('export', JSON.parse(saved).records[0].title === 'Registo editado');
    await load('{"schema_version":1,"records":[{}]}');
    check('invalid-preserves', $('status').textContent.includes('recusada')
      && $('contagem').textContent === '(1/1)');
    window.confirm = () => false;
    await load('{"schema_version":1,"records":[]}');
    check('cancel-import', $('status').textContent.includes('cancelada')
      && $('contagem').textContent === '(1/1)');
    window.confirm = () => true;
    click('Remover 1');
    check('remove', $('contagem').textContent === '(0/0)');
    await load(saved);
    check('roundtrip', $('lista').textContent.includes('Registo editado')
      && $('contagem').textContent === '(1/1)');
    const duplicate = JSON.parse(saved);
    duplicate.records.push(duplicate.records[0]);
    await load(JSON.stringify(duplicate));
    check('duplicate', $('status').textContent.includes('recusada')
      && $('contagem').textContent === '(1/1)');
    await load('x'.repeat(131073));
    check('size', $('status').textContent.includes('recusada')
      && $('contagem').textContent === '(1/1)');
  } catch (error) {
    outcomes.push('ERROR: ' + error.message);
  }
  const result = document.createElement('pre');
  result.id = 'notebook-test';
  result.textContent = JSON.stringify(outcomes);
  document.body.append(result);
})();
</script>
"""


class WorkspaceNotebookTests(unittest.TestCase):
    def test_offline_page_structure(self):
        source = PAGE.read_text(encoding='utf-8')
        parser = NotebookParser()
        parser.feed(source)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertTrue(set(parser.labels) <= set(parser.ids))
        self.assertFalse(parser.external)
        self.assertIn("connect-src 'none'", source)
        self.assertIn('Não executa experiências', source)
        self.assertEqual(source.count('</body>'), 1)

    def test_browser_workflow(self):
        source = PAGE.read_text(encoding='utf-8')
        with BrowserDirectory(prefix='biolab-notebook-') as directory:
            root = Path(directory)
            page = root / 'notebook.html'
            page.write_text(source.replace('</body>', PROBE + '</body>'),
                            encoding='utf-8')
            result = subprocess.run([
                browser_path(), '--headless', '--disable-gpu', '--no-first-run',
                '--no-default-browser-check', '--disable-background-networking',
                '--disable-component-update', '--disable-sync', '--disable-extensions',
                f'--user-data-dir={root / "profile"}', '--virtual-time-budget=10000',
                '--dump-dom', page.as_uri(),
            ], capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            parser = NotebookParser()
            parser.feed(result.stdout.decode('utf-8'))
            self.assertEqual(parser.result, [
                'create-and-text', 'edit', 'filter', 'search', 'export',
                'invalid-preserves', 'cancel-import', 'remove', 'roundtrip',
                'duplicate', 'size',
            ], result.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
