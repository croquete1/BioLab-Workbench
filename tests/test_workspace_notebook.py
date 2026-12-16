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
        self.buffer = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'label':
            self.labels.append(attrs['for'])
        if tag == 'pre' and attrs.get('id') == 'notebook-test':
            self.buffer = []
        if tag in ('iframe', 'object', 'embed', 'link') or 'src' in attrs:
            self.external.append(tag)

    def handle_data(self, data):
        if self.buffer is not None:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag == 'pre' and self.buffer is not None:
            self.result = json.loads(''.join(self.buffer))
            self.buffer = None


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
    $('modo-importacao').value = 'append';
    window.confirm = () => false;
    await load(saved);
    check('append-cancel', $('contagem').textContent === '(1/1)');
    window.confirm = () => true;
    await load(saved);
    check('append-remaps-id', $('contagem').textContent === '(2/2)'
      && $('lista').textContent.includes('Editar 2'));
    click('Editar 2');
    $('titulo').value = 'Segundo';
    $('guardar').click();
    $('pesquisa').value = 'Segundo';
    $('pesquisa').dispatchEvent(new Event('input'));
    $('estado-lote').value = 'revisto';
    window.confirm = () => false;
    $('alterar-lote').click();
    check('bulk-cancel', $('lista').textContent.includes('Em preparação'));
    window.confirm = () => true;
    $('alterar-lote').click();
    check('bulk-visible-only', $('lista').textContent.includes('Revisto')
      && $('resumo').textContent.includes('Em preparação: 1')
      && $('resumo').textContent.includes('Revisto (apenas planeamento): 1'));
    $('titulo').value = 'Rascunho não guardado';
    $('estado-lote').value = 'rascunho';
    $('alterar-lote').click();
    check('bulk-draft-preserved', $('status').textContent.includes('edição')
      && $('titulo').value === 'Rascunho não guardado'
      && $('lista').textContent.includes('Revisto'));
    $('limpar').click();
    const tooMany = JSON.parse(saved);
    tooMany.records = Array.from({length: 100}, (_, i) =>
      ({...tooMany.records[0], id: i + 1}));
    await load(JSON.stringify(tooMany));
    check('append-atomic-limit', $('status').textContent.includes('recusada')
      && $('contagem').textContent === '(1/2)');
    $('pesquisa').value = '';
    $('pesquisa').dispatchEvent(new Event('input'));
    $('exportar').click();
    const both = JSON.parse(await exported.text()).records;
    check('bulk-roundtrip', both.length === 2 && both[0].state === 'preparacao'
      && both[1].state === 'revisto' && both[1].id !== both[0].id);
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

    def test_probe_parser_ignores_trailing_dom_text(self):
        parser = NotebookParser()
        parser.feed('<pre id="notebook-test">["ok"]</pre>\n<footer>texto</footer>\n')
        self.assertEqual(parser.result, ['ok'])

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
                'duplicate', 'size', 'append-cancel', 'append-remaps-id',
                'bulk-cancel', 'bulk-visible-only', 'bulk-draft-preserved',
                'append-atomic-limit', 'bulk-roundtrip',
            ], result.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
