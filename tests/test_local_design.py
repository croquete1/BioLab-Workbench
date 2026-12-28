"""F06.3 — geometria das vistas autónomas com exemplos exclusivamente sintéticos."""
from pathlib import Path
import unittest
from xml.etree import ElementTree

from scripts import (demo_panel, hardware_compare, report_audit_compare,
                     report_audit_contract, report_audit_view, report_style, workspace_package)
from tests.browser_support import BrowserDirectory
from tests.e2e_keyboard import Browser, READY_JS


def examples():
    package = workspace_package.contents()
    report = report_audit_contract.decode_report(workspace_package.example_diagnostic())
    comparison = report_audit_compare.compare(report, report)
    inventory = hardware_compare.build_comparison({
        'schema_version': 1,
        'previous': demo_panel.fixture_inventory(),
        'current': demo_panel.fixture_inventory(),
    })
    return {
        'notebook': package['notebook.html'],
        'dossier': package['dossier-exemplo.html'],
        'demo': demo_panel.render_panel().encode('utf-8'),
        'inventory': hardware_compare.render_html(inventory).encode('utf-8'),
        'audit': report_audit_view.render_html(report).encode('utf-8'),
        'comparison': report_audit_compare.render(comparison, 'html'),
    }


GEOMETRY = """(() => {
  const box = el => el.getBoundingClientRect();
  const sections = [...document.querySelectorAll('section')];
  const viewport = document.documentElement.clientWidth;
  function clipped(area) {
    const {left, right} = box(area);
    const caption = area.querySelector('caption');
    const headers = [...area.querySelectorAll('thead th')];
    if (Number(getComputedStyle(area).getPropertyValue('--columns')) !== headers.length) return true;
    const split = el => {
      const cell = box(el);
      return cell.right > left + 1 && cell.left < right - 1
          && (cell.left < left - 1 || cell.right > right + 1);
    };
    const first = split(caption) || headers.some(split);
    area.scrollLeft = area.scrollWidth;
    const last = Math.abs(box(caption).left - left) > 1 || headers.some(split);
    area.scrollLeft = 0;
    return first || last;
  }
  return {
    overflow: document.documentElement.scrollWidth - viewport,
    gutter: Math.round(box(sections[0]).left),
    right: Math.round(viewport - box(sections[0]).right),
    panels: sections.map(el => {
      const css = getComputedStyle(el);
      return [css.padding, css.borderWidth, css.borderRadius,
              Math.round(box(el.firstElementChild).top - box(el).top),
              Math.round(box(el).bottom - box(el.lastElementChild).bottom)];
    }),
    clips: [...document.querySelectorAll('.table-scroll')].filter(clipped).length,
    small: [...document.querySelectorAll('input, button, textarea, select, a, summary')]
      .filter(el => el.getClientRects().length && Math.min(box(el).height, box(el).width) < 44).length,
    externals: performance.getEntriesByType('resource').length
  };
})()"""


class LocalDesignTests(unittest.TestCase):
    def test_self_contained_shared_styles(self):
        for name, data in examples().items():
            with self.subTest(view=name):
                html = data.decode('utf-8')
                self.assertEqual(html.count('<style>'), 1)
                css = html.split('<style>', 1)[1].split('</style>', 1)[0].strip()
                # O caderno também funciona diretamente a partir do checkout.
                self.assertTrue(css.startswith(report_style.BASE))
                self.assertNotIn('@import', css)
                self.assertNotIn('url(', css)
                if name != 'notebook':
                    self.assertTrue(css.startswith(report_style.REPORT))
                    self.assertNotIn('<script', html)

    def test_reflow_controls_and_print(self):
        with BrowserDirectory(prefix='biolab-layout-') as directory:
            browser = Browser(directory)
            try:
                for name, data in examples().items():
                    page = Path(directory) / (name + '.html')
                    page.write_bytes(data)
                    for width in (320, 346, 360, 480, 600, 768, 1280):
                        inset = 12 if width <= 480 else 16
                        with self.subTest(view=name, width=width):
                            tools = browser.open(page, width, height=900)
                            geometry = tools.evaluate(GEOMETRY)
                            self.assertEqual(geometry['overflow'], 0)
                            self.assertEqual(geometry['clips'], 0)
                            self.assertEqual(geometry['small'], 0)
                            self.assertEqual(geometry['externals'], 0)
                            if width <= 768:
                                self.assertEqual(geometry['gutter'], inset)
                            self.assertAlmostEqual(geometry['gutter'], geometry['right'], delta=1)
                            self.assertTrue(geometry['panels'])
                            for panel in geometry['panels']:
                                self.assertEqual(panel, [f'{inset}px', '1px', '8px',
                                                         inset + 1, inset + 1])
                            if name == 'notebook':
                                self.check_editor(tools, width, inset)
                            if name == 'demo':
                                self.check_anchor(tools)
                    if name == 'demo':
                        self.check_preview(browser.open(page, 960, height=578))
                    with self.subTest(view=name, media='print'):
                        self.check_print(browser.open(page, 720))
            finally:
                browser.close()

    def check_preview(self, tools):
        preview = Path(__file__).resolve().parents[1] / 'docs' / 'assets' / 'painel-demo.svg'
        root = ElementTree.parse(preview).getroot()
        self.assertEqual(root.get('viewBox'), '0 0 960 578')
        labels = ' '.join(element.text for element in root.iter('{http://www.w3.org/2000/svg}text'))
        content = tools.evaluate("""[...document.querySelectorAll(
            'header > p, header h1, header nav a, #registos h2, #registos h3, #registos p'
          )].map(el => el.innerText).join(' ')""")
        self.assertEqual(labels.split(), content.split())

    def check_anchor(self, tools):
        self.assertTrue(tools.evaluate("""(async () => {
          document.querySelector('a[href="#inventario"]').click();
          await new Promise(resolve => requestAnimationFrame(() => resolve()));
          const target = document.querySelector('#inventario');
          const css = getComputedStyle(target);
          const ring = parseFloat(css.outlineOffset) + parseFloat(css.outlineWidth);
          return document.activeElement === target && ring >= 6
              && target.getBoundingClientRect().top >= ring;
        })()""", await_promise=True))

        self.assertTrue(tools.evaluate("""(() => {
          const link = document.querySelector('nav a');
          window.scrollBy(0, link.getBoundingClientRect().top - 2);
          link.focus();
          return document.activeElement === link && link.getBoundingClientRect().top >= 6;
        })()"""))

    def check_editor(self, tools, width, inset):
        # A escolha do ficheiro inicia logo a importação. O modo deve antecedê-la.
        result = tools.evaluate("""(() => {
          const byId = id => document.getElementById(id);
          const box = id => byId(id).getBoundingClientRect();
          byId('pesquisa').focus();
          const style = getComputedStyle(byId('pesquisa'));
          const ring = parseFloat(style.outlineOffset) + parseFloat(style.outlineWidth);
          const label = byId('pesquisa').labels[0].getBoundingClientRect();
          const edit = byId('editor').closest('section').getBoundingClientRect();
          const list = byId('registos').closest('section').getBoundingClientRect();
          return {
            modeFirst: !!(byId('modo-importacao').compareDocumentPosition(byId('importar'))
                          & Node.DOCUMENT_POSITION_FOLLOWING),
            labelGap: box('pesquisa').top - label.bottom - ring,
            fileAligned: box('importar').bottom === box('modo-importacao').bottom,
            ring,
            controlsAligned: box('titulo').top === box('pesquisa').top,
            searchWidth: box('pesquisa').width,
            filterWidth: box('filtro').width,
            panelGap: Math.round(list.top > edit.top ? list.top - edit.bottom : list.left - edit.right),
            historyAligned: box('desfazer').top === box('refazer').top,
            actionHeights: box('guardar').height === box('limpar').height,
            batchHidden: !byId('lote').getClientRects().length,
            phaseAlongside: box('titulo').top === box('fase').top
          };
        })()""")
        self.assertTrue(result['modeFirst'])
        self.assertGreaterEqual(result['labelGap'], 1)
        self.assertGreaterEqual(result['ring'], 6)
        self.assertEqual(result['panelGap'], inset)
        self.assertTrue(result['historyAligned'])
        self.assertTrue(result['actionHeights'])
        self.assertTrue(result['batchHidden'])
        if width >= 768:
            self.assertTrue(result['fileAligned'])
        if width == 1280:
            self.assertTrue(result['controlsAligned'])
            self.assertGreaterEqual(result['searchWidth'], 312)
            self.assertGreaterEqual(result['filterWidth'], 216)
            self.assertTrue(result['phaseAlongside'])

    def check_tab_clearance(self, tools):
        # O navegador pode deixar só a primeira linha da caixa de notas à vista.
        tools.evaluate("""(() => {
          document.getElementById('objetivo').focus();
          const field = document.getElementById('notas').getBoundingClientRect();
          window.scrollBy(0, field.top - innerHeight + 30);
          return true;
        })()""")
        for expected in ('notas', 'guardar'):
            tools.press('Tab')
            state = tools.evaluate("""(() => {
              const field = document.activeElement;
              const rect = field.getBoundingClientRect();
              return [field.id, Math.min(rect.top, innerHeight - rect.bottom)];
            })()""")
            self.assertEqual(state[0], expected)
            self.assertGreaterEqual(state[1], 6, expected)

    def test_mobile_feedback_filters_and_history(self):
        with BrowserDirectory(prefix='biolab-feedback-') as directory:
            page = Path(directory) / 'notebook.html'
            page.write_bytes(workspace_package.contents()['notebook.html'])
            browser = Browser(directory)
            try:
                tools = browser.open(page, 320, height=700)
                self.check_tab_clearance(tools)
                results = tools.evaluate("""(() => {
                  const el = id => document.getElementById(id);
                  const mode = el('modo-importacao');
                  const normal = mode.getBoundingClientRect().height;
                  mode.value = 'append';
                  const wraps = mode.getBoundingClientRect().height > normal
                      && getComputedStyle(mode).whiteSpace === 'normal';
                  const filter = el('filtro');
                  filter.value = 'revisto';
                  const sizing = getComputedStyle(filter);
                  const adaptive = sizing.whiteSpace === 'normal'
                      && (!CSS.supports('field-sizing: content') || sizing.fieldSizing === 'content');
                  filter.value = '';
                  const batch = () => !el('lote').hidden && !el('alterar-lote').disabled;
                  const search = text => {
                    el('pesquisa').value = text;
                    el('pesquisa').dispatchEvent(new Event('input'));
                    return el('contagem').textContent;
                  };
                  const feedback = id => {
                    const status = el('status');
                    const rect = status.getBoundingClientRect();
                    return status.closest('[role=status]').id === id && !!status.textContent
                        && rect.top >= 0 && rect.bottom <= innerHeight;
                  };
                  el('titulo').value = 'Registo';
                  el('objetivo').value = 'Verificar a interface';
                  el('guardar').focus();
                  el('guardar').click();
                  const saved = feedback('aviso-editor') && batch();
                  const empty = search('ausente') === '(0/1)' && el('lote').hidden
                      && el('alterar-lote').disabled && el('lista').innerText.length > 0;
                  const restored = search('registo') === '(1/1)' && batch();
                  el('desfazer').focus();
                  el('desfazer').click();
                  const undo = feedback('aviso-acoes') && !batch() && !el('refazer').disabled;
                  const undoFocus = document.activeElement === el('refazer');
                  el('refazer').focus();
                  el('refazer').click();
                  const redo = batch() && el('lista').querySelector('.remove').innerText.length > 0;
                  const redoFocus = document.activeElement === el('desfazer');
                  el('titulo').value = 'Em curso';
                  el('alterar-lote').click();
                  const blocked = feedback('aviso-registos') && !el('status').classList.contains('info')
                      && el('titulo').value === 'Em curso';
                  return {wraps, adaptive, saved, empty, restored, undo, undoFocus, redo, redoFocus, blocked};
                })()""")
                for name, result in results.items():
                    with self.subTest(state=name):
                        self.assertTrue(result)
                self.check_import_focus(tools)
                self.check_resize(tools)
            finally:
                browser.close()

    def test_async_import_feedback_preserves_keyboard_position(self):
        # Ficheiros sintéticos e leitura deliberadamente suspensa até o foco mudar.
        with BrowserDirectory(prefix='biolab-import-focus-') as directory:
            page = Path(directory) / 'notebook.html'
            page.write_bytes(workspace_package.contents()['notebook.html'])
            browser = Browser(directory)
            try:
                for width, height in ((320, 320), (360, 400), (320, 700)):
                    for mode in ('invalid', 'cancel', 'append', 'append-remove',
                                 'replace', 'replace-reused', 'scrolled', 'append-scrolled', 'replace-scrolled'):
                        with self.subTest(width=width, height=height, mode=mode):
                            tools = browser.open(page, width, height=height)
                            result = tools.evaluate("""(async () => {
                              const mode = MODE;
                              const el = id => document.getElementById(id);
                              const input = el('importar');
                              const within = field => {
                                const box = field.getBoundingClientRect();
                                return box.top >= 6 && box.bottom <= innerHeight - 6;
                              };
                              el('titulo').value = 'Original';
                              el('objetivo').value = 'Fixture';
                              el('guardar').click();
                              el('modo-importacao').value = mode.startsWith('append') ? 'append' : 'replace';
                              const file = new DataTransfer();
                              const valid = {schema_version: 1, records: [{id: mode === 'replace-reused' ? 1 : 10, title: 'Novo',
                                state: 'rascunho', objective: 'Fixture', notes: ''}]};
                              file.items.add(new File([['invalid', 'scrolled'].includes(mode) ? '{}' : JSON.stringify(valid)], 'fixture.json'));
                              input.files = file.files;
                              const original = File.prototype.arrayBuffer;
                              const confirmOriginal = window.confirm;
                              let release;
                              File.prototype.arrayBuffer = function() {
                                const file = this;
                                return new Promise(resolve => { release = () => original.call(file).then(resolve); });
                              };
                              window.confirm = () => mode !== 'cancel';
                              try {
                                input.focus(); input.dispatchEvent(new Event('change'));
                                const card = mode.startsWith('append') || mode.startsWith('replace');
                                const field = card ? el('lista').querySelector(
                                  ['append-remove', 'replace-reused'].includes(mode) ? '.remove' : 'button') : el('notas');
                                field.focus();
                                await new Promise(resolve => requestAnimationFrame(resolve));
                                const before = within(field);
                                if (mode.endsWith('scrolled')) {
                                  window.scrollTo(0, 0);
                                  await new Promise(resolve => requestAnimationFrame(resolve));
                                }
                                const done = new Promise(resolve => {
                                  const watcher = new MutationObserver(() => {
                                    if (!input.disabled) { watcher.disconnect(); resolve(); }
                                  });
                                  watcher.observe(input, {attributes: true, attributeFilter: ['disabled']});
                                });
                                release(); await done;
                                await new Promise(resolve => requestAnimationFrame(resolve));
                                const focused = document.activeElement;
                                const preserved = mode.startsWith('append') ? focused !== document.body && focused.textContent === field.textContent
                                  && el('lista').contains(focused)
                                  : mode.startsWith('replace') ? focused === el('pesquisa') : focused === field;
                                return {before, preserved, visible: within(focused), scroll: scrollY,
                                  count: el('contagem').textContent,
                                  notice: el('status').closest('[role=status]').id,
                                  message: el('status').textContent, titles: [...el('lista').querySelectorAll('h3')].map(e=>e.textContent)};
                              } finally {
                                File.prototype.arrayBuffer = original; window.confirm = confirmOriginal;
                              }
                            })()""".replace('MODE', repr(mode)), await_promise=True)
                            self.assertTrue(result['before'], result)
                            self.assertTrue(result['preserved'], result)
                            if mode.endswith('scrolled'):
                                self.assertEqual(result['scroll'], 0, result)
                            else:
                                self.assertTrue(result['visible'], result)
                            self.assertEqual(result['notice'], 'aviso-ficheiros')
                            self.assertTrue(result['message'])
                            titles = (['Original', 'Novo'] if mode.startswith('append') else
                                      ['Novo'] if mode.startswith('replace') else ['Original'])
                            self.assertEqual(result['titles'], titles)
                            self.assertEqual(result['count'], f'({len(titles)}/{len(titles)})')
            finally:
                browser.close()

    def check_import_focus(self, tools):
        self.assertTrue(tools.evaluate("""(async () => {
          const input = document.getElementById('importar');
          const file = new DataTransfer();
          file.items.add(new File(['{}'], 'invalido.json'));
          input.files = file.files;
          input.focus();
          await new Promise(resolve => {
            const watcher = new MutationObserver(() => {
              if (!input.disabled) { watcher.disconnect(); resolve(); }
            });
            watcher.observe(input, {attributes: true, attributeFilter: ['disabled']});
            input.dispatchEvent(new Event('change'));
          });
          const status = document.getElementById('status');
          return document.activeElement === input && status.closest('[role=status]').id === 'aviso-ficheiros'
              && status.textContent.includes('recusada')
              && document.getElementById('titulo').value === 'Em curso';
        })()""", await_promise=True))

    def check_resize(self, tools):
        def resize(width, height):
            tools.call('Emulation.setDeviceMetricsOverride', width=width, height=height,
                       deviceScaleFactor=1, mobile=False)
            self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
            self.assertEqual(tools.evaluate('[innerWidth, innerHeight]'), [width, height])

        resize(1280, 950)
        tools.evaluate("document.getElementById('pesquisa').focus(); true")
        self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
        for width, height in ((320, 700), (700, 320), (360, 700)):
            resize(width, height)
            state = tools.evaluate("""(() => {
              const field = document.activeElement;
              const rect = field.getBoundingClientRect();
              return [field.id, field.value, document.getElementById('titulo').value,
                      document.getElementById('contagem').textContent,
                      Math.min(rect.top, innerHeight - rect.bottom)];
            })()""")
            self.assertEqual(state[:4], ['pesquisa', 'registo', 'Em curso', '(1/1)'])
            self.assertGreaterEqual(state[4], 6)

        # A leitura do início da página não deve voltar à pesquisa por si só.
        tools.evaluate("window.scrollTo(0, 0); true")
        self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
        resize(320, 700)
        self.assertEqual(tools.evaluate('[scrollY, document.activeElement.id]'), [0, 'pesquisa'])

    def check_print(self, tools):
        tools.call('Emulation.setEmulatedMedia', media='print')
        try:
            self.assertTrue(tools.evaluate("""[...document.querySelectorAll('nav, a, button')]
                .every(el => !el.getClientRects().length)"""))
            self.assertTrue(tools.evaluate("""[...document.querySelectorAll('.table-scroll')]
                .every(el => el.scrollWidth <= el.clientWidth)"""))
        finally:
            tools.call('Emulation.setEmulatedMedia', media='')


if __name__ == '__main__':
    unittest.main()
