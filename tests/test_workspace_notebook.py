"""Caderno autónomo: contrato HTML e percurso real num Chromium preexistente."""
import json
from html.parser import HTMLParser
from pathlib import Path
import time
import unittest

from scripts import workspace_notebook
from tests.browser_support import BrowserDirectory
from tests.e2e_keyboard import Browser

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'workbench' / 'notebook.html'


class NotebookParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.labels = []
        self.external = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'label':
            self.labels.append(attrs['for'])
        if tag in ('iframe', 'object', 'embed', 'link') or 'src' in attrs:
            self.external.append(tag)


PROBE = r"""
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
    observer.observe(input, {attributes: true, attributeFilter: ['disabled']});
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], 'caderno.json'));
    input.files = transfer.files;
    input.dispatchEvent(new Event('change'));
    if (!input.disabled) { observer.disconnect(); resolve(); }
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
    $('pesquisa').value = 'não existe mais';
    $('pesquisa').dispatchEvent(new Event('input'));
    check('extend-search', $('contagem').textContent === '(0/1)');
    $('pesquisa').value = 'Registo ausente';
    $('pesquisa').dispatchEvent(new Event('input'));
    check('replace-search', $('contagem').textContent === '(0/1)');
    $('pesquisa').value = 'Registo';
    $('pesquisa').dispatchEvent(new Event('input'));
    check('shorten-search', $('contagem').textContent === '(1/1)');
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
    await load(new Uint8Array([255, 254]));
    check('invalid-utf8', $('status').textContent.includes('recusada')
      && $('contagem').textContent === '(2/2)');
    $('titulo').value = 'Edição protegida';
    await load(saved);
    check('append-draft', $('status').textContent.includes('edição')
      && $('titulo').value === 'Edição protegida'
      && $('contagem').textContent === '(2/2)');
    $('limpar').click();
    const unknown = JSON.parse(saved);
    unknown.records[0].extra = true;
    await load(JSON.stringify(unknown));
    check('unknown-field', $('status').textContent.includes('recusada')
      && $('contagem').textContent === '(2/2)');
    $('desfazer').click();
    check('undo-bulk', $('resumo').textContent.includes('Em preparação: 2'));
    $('refazer').click();
    check('redo-bulk', $('resumo').textContent.includes('Revisto (apenas planeamento): 1'));
    click('Remover 2');
    $('titulo').value = 'Edição por guardar';
    $('desfazer').click();
    check('undo-protects-draft', $('contagem').textContent === '(1/1)'
      && $('titulo').value === 'Edição por guardar');
    $('limpar').click();
    $('desfazer').click();
    check('undo-removal', $('contagem').textContent === '(2/2)');
    $('titulo').value = 'Terceiro';
    $('objetivo').value = 'Novo plano';
    $('guardar').click();
    check('new-change-clears-redo', $('refazer').disabled
      && $('contagem').textContent === '(3/3)');
    $('modo-importacao').value = 'replace';
    await load(saved);
    check('replace-history', $('contagem').textContent === '(1/1)');
    $('desfazer').click();
    check('undo-replace', $('contagem').textContent === '(3/3)');
    $('refazer').click();
    check('redo-replace', $('contagem').textContent === '(1/1)');
    for (let i = 0; i < 21; i++) {
      $('titulo').value = 'Histórico ' + i;
      $('objetivo').value = 'Fixture';
      $('guardar').click();
    }
    for (let i = 0; i < 20; i++) $('desfazer').click();
    check('history-bounded', $('desfazer').disabled
      && $('contagem').textContent === '(2/2)');
    for (let i = 0; i < 20; i++) $('refazer').click();
    check('redo-bounded', $('refazer').disabled
      && $('contagem').textContent === '(22/22)');
    const invalidBooks = [
      ['duplicate-key', '{"schema_version":1,"schema_versi\\u006fn":1,"records":[]}'],
      ['fractional-version', '{"schema_version":1.0,"records":[]}'],
      ['fractional-id', saved.replace('"id":1', '"id":1e0')],
      ['isolated-surrogate', saved.replace('Registo editado', '\\ud800')],
      ['multiline-title', saved.replace('Registo editado', 'linha\\nseguinte')],
      ['cr-in-objective', saved.replace('Fixture de software', 'linha\\rseguinte')],
      ['vertical-tab', saved.replace('Registo editado', 'linha\\u000bseguinte')],
      ['empty-bom-title', saved.replace('Registo editado', '\\ufeff')]
    ];
    for (const [name, raw] of invalidBooks) {
      await load(raw);
      check(name, $('status').textContent.includes('recusada')
        && $('contagem').textContent === '(22/22)');
    }
    const preserved = JSON.parse(saved);
    preserved.records[0].title = '  Título  ';
    preserved.records[0].objective = '  Objetivo\n  ';
    preserved.records[0].notes = 'Chave ":" e emoji 🙂';
    await load(JSON.stringify(preserved));
    click('Editar 1');
    $('guardar').click();
    $('exportar').click();
    check('preserve-editor-text', await exported.text() === JSON.stringify(preserved));
    window.confirm = () => true;
    const row = preserved.records[0];
    const batch = ids => JSON.stringify({schema_version: 1, records: ids.map(id => ({...row, id}))});
    $('modo-importacao').value = 'replace';
    await load(batch([2, 4]));
    $('modo-importacao').value = 'append';
    await load(batch([2, 4, 7]));
    $('exportar').click();
    const merged = JSON.parse(await exported.text());
    check('append-fills-gaps', merged.records.map(item => item.id).join(',') === '2,4,1,3,5');
  } catch (error) {
    outcomes.push('ERROR: ' + error.message);
  }
  return outcomes;
})()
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
        self.verify_workflow(PAGE)

    def verify_workflow(self, page: Path) -> None:
        # O tempo virtual de --dump-dom pode terminar antes de Blob/File
        # completar I/O real. Esperar a Promise pelo cliente DevTools existente.
        with BrowserDirectory(prefix='biolab-notebook-') as directory:
            browser = Browser(directory)
            try:
                browser.confirm_workspace_browser()
                tools = browser.open(page, width=360, height=800)
                self.assertEqual(tools.evaluate(PROBE, await_promise=True), [
                    'create-and-text', 'edit', 'filter', 'extend-search',
                    'replace-search', 'shorten-search', 'search', 'export',
                    'invalid-preserves', 'cancel-import', 'remove', 'roundtrip',
                    'duplicate', 'size', 'append-cancel', 'append-remaps-id',
                    'bulk-cancel', 'bulk-visible-only', 'bulk-draft-preserved',
                    'append-atomic-limit', 'bulk-roundtrip', 'invalid-utf8',
                    'append-draft', 'unknown-field', 'undo-bulk', 'redo-bulk',
                    'undo-protects-draft', 'undo-removal', 'new-change-clears-redo',
                    'replace-history', 'undo-replace', 'redo-replace',
                    'history-bounded', 'redo-bounded', 'duplicate-key',
                    'fractional-version', 'fractional-id', 'isolated-surrogate',
                    'multiline-title', 'cr-in-objective', 'vertical-tab', 'empty-bom-title',
                    'preserve-editor-text', 'append-fills-gaps',
                ])
                self.assertTrue(tools.evaluate(
                    'document.documentElement.scrollWidth <= '
                    'document.documentElement.clientWidth'))
            finally:
                browser.close()

    def test_browser_imports_actual_local_file(self):
        self.verify_local_import(PAGE)

    def verify_local_import(self, page: Path) -> None:
        # Além da seleção simulada com File/DataTransfer, exercitar o input
        # nativo com um ficheiro regular descartável, sem modificar a página.
        with BrowserDirectory(prefix='biolab-notebook-file-') as directory:
            path = Path(directory) / 'caderno — local.json'
            path.write_text(json.dumps({'schema_version': 1, 'records': [{
                'id': 42, 'title': 'Fixture local', 'state': 'rascunho',
                'objective': 'Ler ficheiro local', 'notes': 'Sem ciência',
            }]}, ensure_ascii=False), encoding='utf-8')
            browser = Browser(directory)
            try:
                browser.confirm_workspace_browser()
                tools = browser.open(page, width=1280)
                root = tools.call('DOM.getDocument')['root']['nodeId']
                node = tools.call('DOM.querySelector', nodeId=root,
                                  selector='#importar')['nodeId']
                self.assertGreater(node, 0)
                tools.call('DOM.setFileInputFiles', nodeId=node, files=[str(path)])
                result = tools.evaluate("""new Promise(resolve => {
                    const step = () => {
                        const input = document.getElementById('importar');
                        const text = document.getElementById('status').textContent;
                        if (!input.disabled && text) {
                            resolve([text, document.getElementById('contagem').textContent,
                                     document.getElementById('lista').textContent]);
                        } else requestAnimationFrame(step);
                    };
                    step();
                })""", await_promise=True)
                self.assertIn('Caderno importado', result[0])
                self.assertEqual(result[1], '(1/1)')
                self.assertIn('Fixture local', result[2])
                self.assertIn('Editar 42', result[2])
            finally:
                browser.close()

    def test_browser_exports_actual_local_file(self):
        self.verify_local_export(PAGE)

    def verify_local_export(self, page: Path) -> bytes:
        with BrowserDirectory(prefix='biolab-notebook-download-') as directory:
            download = Path(directory) / 'downloads'
            download.mkdir()
            browser = Browser(directory)
            try:
                browser.confirm_workspace_browser()
                tools = browser.open(page, width=1280)
                tools.call('Browser.setDownloadBehavior', behavior='allow',
                           downloadPath=str(download))
                tools.evaluate("""(() => {
                    document.getElementById('titulo').value = 'Exportação real';
                    document.getElementById('objetivo').value = 'Fixture local';
                    document.getElementById('guardar').click();
                    document.getElementById('exportar').click();
                    return true;
                })()""")
                target = download / 'biolab-caderno.json'
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if target.is_file() and not list(download.glob('*.crdownload')):
                        try:
                            data = json.loads(target.read_text(encoding='utf-8'))
                        except (OSError, ValueError):
                            pass
                        else:
                            break
                    time.sleep(0.05)
                else:
                    self.fail('Exportação não concluída dentro do prazo.')
                exported = target.read_bytes()
                self.assertEqual(exported, workspace_notebook.encode_records(
                    workspace_notebook.decode_notebook(exported)))
                self.assertEqual(data, {'schema_version': 1, 'records': [{
                    'id': 1, 'title': 'Exportação real', 'state': 'rascunho',
                    'objective': 'Fixture local', 'notes': '',
                }]})
                tools = browser.open(page, width=1280)
                root = tools.call('DOM.getDocument')['root']['nodeId']
                node = tools.call('DOM.querySelector', nodeId=root,
                                  selector='#importar')['nodeId']
                tools.call('DOM.setFileInputFiles', nodeId=node, files=[str(target)])
                result = tools.evaluate("""new Promise(resolve => {
                    const step = () => {
                        const input = document.getElementById('importar');
                        const text = document.getElementById('status').textContent;
                        if (!input.disabled && text) {
                            resolve([text, document.getElementById('contagem').textContent,
                                     document.getElementById('lista').textContent]);
                        } else requestAnimationFrame(step);
                    };
                    step();
                })""", await_promise=True)
                self.assertIn('Caderno importado', result[0])
                self.assertEqual(result[1], '(1/1)')
                self.assertIn('Exportação real', result[2])
                self.assertEqual(target.read_bytes(), exported)
                return exported
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main()
