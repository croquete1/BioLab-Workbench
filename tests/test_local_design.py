"""F06.3 — geometria das vistas autónomas com exemplos exclusivamente sintéticos."""
from html import escape
from pathlib import Path
import unittest
from xml.etree import ElementTree

from scripts import (demo_panel, hardware_compare, report_audit_compare,
                     report_audit_contract, report_audit_view, report_style, workspace_package)
from tests.browser_support import BrowserDirectory
from tests.e2e_keyboard import Browser, READY_JS
from tests.local_design_geometry import (RESIZE_SIZES, SCALES, WIDTHS, focus_at_edge,
                                         geometry_reference, native_viewports, resize_screen,
                                         set_sample_scale, verify_sample)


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
      return [css.padding, css.borderWidth, css.borderStyle, css.borderRadius,
              box(el.firstElementChild).top - box(el).top,
              box(el).bottom - box(el.lastElementChild).bottom];
    }),
    clips: [...document.querySelectorAll('.table-scroll')].filter(clipped).length,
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
                self.check_shared_style_tier(name, css)
                self.assertNotIn('@import', css)
                self.assertNotIn('url(', css)
                if name != 'notebook':
                    self.assertNotIn('<script', html)

    def check_shared_style_tier(self, name, css):
        # O caderno também funciona diretamente a partir do checkout.
        self.assertTrue(css.startswith(report_style.BASE))
        if name != 'notebook':
            self.assertTrue(css.startswith(report_style.REPORT))
        # DESIGN.md exige TABLES nas quatro vistas com tabelas. REPORT por
        # si só não preserva as regiões de deslocamento e as colunas.
        if name in ('demo', 'inventory', 'audit', 'comparison'):
            self.assertTrue(css.startswith(report_style.TABLES), f'{name}: falta TABLES')

    def test_shared_style_tiers_reject_missing_tables_layer(self):
        self.check_shared_style_tier('notebook', report_style.BASE)
        self.check_shared_style_tier('dossier', report_style.REPORT)
        with self.assertRaises(AssertionError):
            self.check_shared_style_tier('dossier', report_style.BASE)
        for name in ('demo', 'inventory', 'audit', 'comparison'):
            with self.subTest(view=name):
                self.check_shared_style_tier(name, report_style.TABLES)
                with self.assertRaisesRegex(AssertionError, f'{name}: falta TABLES'):
                    self.check_shared_style_tier(name, report_style.REPORT)

    def test_reflow_controls_and_print(self):
        with BrowserDirectory(prefix='biolab-layout-') as directory:
            browser = Browser(directory)
            try:
                native = browser.page.evaluate('window.devicePixelRatio')
                for name, data in examples().items():
                    page = Path(directory) / (name + '.html')
                    page.write_bytes(data)
                    for width in WIDTHS:
                        inset = 12 if width <= 480 else 16
                        with self.subTest(view=name, width=width, native=native):
                            tools = browser.open(page, width, height=900)
                            reference = geometry_reference(tools)
                            geometry = tools.evaluate(GEOMETRY)
                            self.assertEqual(geometry['overflow'], 0)
                            self.assertEqual(geometry['clips'], 0)
                            self.assertEqual(geometry['externals'], 0)
                            if width <= 768:
                                self.assertEqual(geometry['gutter'], inset)
                            self.assertAlmostEqual(geometry['gutter'], geometry['right'], delta=1)
                            self.assertTrue(geometry['panels'])
                            self.check_panels(geometry['panels'], inset, reference)
                            if name == 'notebook':
                                self.check_editor(tools, width, inset, reference)
                            if name == 'demo':
                                self.check_anchor(tools, reference)
                    if name == 'demo':
                        self.check_preview(browser.open(page, 960, height=578))
                    with self.subTest(view=name, media='print'):
                        self.check_print(browser.open(page, 720))
            finally:
                browser.close()

    def check_panels(self, panels, inset, reference):
        for panel in panels:
            self.assertEqual(panel[:4], [f'{inset}px', reference['border'], 'solid', '8px'])
            # A origem inclui a borda. A tolerância de cálculo das coordenadas
            # é inferior aos 0,5 px do arredondamento a inteiros anterior.
            for gap in panel[4:]:
                self.assertAlmostEqual(gap, reference['gap'], delta=0.01, msg=panel)

    def test_strokes_at_integral_and_fractional_scales(self):
        with BrowserDirectory(prefix='biolab-scales-') as directory:
            browser = Browser(directory)
            try:
                # Ler antes de Browser.open aplicar a emulação da janela.
                native = browser.page.evaluate('window.devicePixelRatio')
                for name, data in examples().items():
                    page = Path(directory) / (name + '.html')
                    page.write_bytes(data)
                    tools = browser.open(page, 1280, height=900)
                    for percent in SCALES:
                        with self.subTest(view=name, native=native, percent=percent):
                            set_sample_scale(tools, native, percent)
                            verify_sample(tools, native, percent)
            finally:
                browser.close()

    def test_scales_reject_broken_borders_focus_and_controls(self):
        # Cada mutação usa um único elemento de uma página temporária. A folha
        # original e a referência permanecem intactas, incluindo no caso negativo.
        with BrowserDirectory(prefix='biolab-stroke-control-') as directory:
            page = Path(directory) / 'notebook.html'
            page.write_bytes(workspace_package.contents()['notebook.html'])
            browser = Browser(directory)
            try:
                native = browser.page.evaluate('window.devicePixelRatio')
                tools = browser.open(page, 360, height=700)
                for percent in SCALES:
                    set_sample_scale(tools, native, percent)
                    verify_sample(tools, native, percent)
                    for selector, rule, error in (
                        ('section', 'border: none', 'Bordas'),
                        ('section', 'border-right-width: 2px', 'Bordas'),
                        ('section', 'border-style: dashed', 'Bordas'),
                        ('#pesquisa', 'outline: none', 'Foco'),
                        ('#pesquisa', 'outline-width: 2px', 'Foco'),
                        ('#pesquisa', 'outline-offset: 2px', 'Foco'),
                        ('#guardar', 'min-height: 43px', 'Controlos'),
                        # O botão pode crescer com a quebra do rótulo. O campo
                        # de uma linha permite isolar a redução visual de 1%.
                        ('#titulo', 'height: 44px; transform: scaleY(0.99)', 'Controlos'),
                    ):
                        with self.subTest(native=native, percent=percent, rule=rule):
                            field = f'document.querySelector("{selector}")'
                            tools.evaluate(f'{field}.style.cssText = "{rule}"; true')
                            try:
                                with self.assertRaisesRegex(AssertionError, error):
                                    verify_sample(tools, native, percent)
                            finally:
                                tools.evaluate(f'{field}.removeAttribute("style"); true')
                            verify_sample(tools, native, percent)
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

    def check_anchor(self, tools, reference):
        target = tools.evaluate("""(async () => {
          document.querySelector('a[href="#inventario"]').click();
          await new Promise(resolve => requestAnimationFrame(() => resolve()));
          const target = document.querySelector('#inventario');
          const css = getComputedStyle(target);
          const ring = parseFloat(css.outlineOffset) + parseFloat(css.outlineWidth);
          return {
            visible: document.activeElement === target
                && target.getBoundingClientRect().top >= Math.max(6, ring),
            outline: [css.outlineWidth, css.outlineStyle, css.outlineOffset]
          };
        })()""", await_promise=True)
        self.assertTrue(target['visible'], target)
        self.assertEqual(target['outline'], reference['outline'])

        self.check_link(focus_at_edge(tools))

    def check_link(self, result, *, keep_scroll=False):
        start = result['start']
        self.assertGreaterEqual(start['gap'], 0, result)
        self.assertLess(start['gap'], 6, result)
        for moment in ('immediate', 'painted'):
            state = result[moment]
            self.assertTrue(state['active'], (moment, result))
            self.assertTrue(state['hit'], (moment, result))
            self.assertGreaterEqual(state['top'], 6, (moment, result))
            self.assertGreaterEqual(state['bottom'], 6, (moment, result))
            if keep_scroll:
                self.assertEqual(state['scroll'], start['scroll'], (moment, result))
        if keep_scroll:
            self.assertEqual(result['siblings'], start['siblings'], result)
            self.assertEqual(result['restored'], dict(start, active=False), result)

    def test_report_navigation_at_both_edges_and_reverse_tab(self):
        with BrowserDirectory(prefix='biolab-nav-') as directory:
            browser = Browser(directory)
            try:
                for name, data in examples().items():
                    if name == 'notebook':
                        continue  # O caderno não tem menu de secções.
                    page = Path(directory) / (name + '.html')
                    page.write_bytes(data)
                    for width in WIDTHS:
                        with self.subTest(view=name, width=width):
                            tools = browser.open(page, width, height=144)
                            for bottom in (False, True):
                                with self.subTest(bottom=bottom):
                                    result = focus_at_edge(tools, bottom=bottom, keep_scroll=True)
                                    self.check_link(result, keep_scroll=True)
                            self.check_reverse_tab(tools)
            finally:
                browser.close()

    def check_reverse_tab(self, tools):
        start = tools.evaluate("""(() => {
          const [first, second] = document.querySelectorAll('nav a');
          second.focus();
          window.scrollBy(0, first.getBoundingClientRect().top - 2);
          return [second === document.activeElement, first.getBoundingClientRect().top];
        })()""")
        self.assertTrue(start[0], start)
        self.assertTrue(0 <= start[1] < 6, start)
        tools.press('Tab', shift=True)
        self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
        end = tools.evaluate("""(() => {
          const first = document.querySelector('nav a');
          const rect = first.getBoundingClientRect();
          const css = getComputedStyle(first);
          return [document.activeElement === first, rect.top, innerHeight - rect.bottom,
                  [css.outlineWidth, css.outlineStyle, css.outlineOffset]];
        })()""")
        self.assertTrue(end[0], end)
        self.assertGreaterEqual(min(end[1:3]), 6, end)
        self.assertEqual(end[3], geometry_reference(tools)['outline'])

    def check_editor(self, tools, width, inset, reference):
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
            labelGap: box('pesquisa').top - label.bottom - Math.max(6, ring),
            fileAligned: box('importar').bottom === box('modo-importacao').bottom,
            outline: [style.outlineWidth, style.outlineStyle, style.outlineOffset],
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
        self.assertEqual(result['outline'], reference['outline'])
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
                reference = native_viewports(browser.page)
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
                self.check_resize(tools, reference)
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

    def test_resize_at_exact_css_dimensions(self):
        # A janela do navegador arredonda à grelha física do monitor. Uma segunda
        # janela, definida em CSS, exige sempre as dimensões exatas em innerWidth
        # e innerHeight. A cópia inclui o caderno completo com a sua própria CSP.
        with BrowserDirectory(prefix='biolab-viewport-') as directory:
            page = Path(directory) / 'viewport.html'
            notebook = workspace_package.contents()['notebook.html'].decode('utf-8')
            page.write_text('<!doctype html><meta charset="utf-8">'
                            '<iframe style="border:0" width="320" height="700" '
                            f'srcdoc="{escape(notebook)}"></iframe>', encoding='utf-8')
            browser = Browser(directory)
            try:
                tools = browser.open(page, 1440, height=1024)
                tools.evaluate("""(() => {
                  const el = id => frames[0].document.getElementById(id);
                  el('titulo').value = 'Registo';
                  el('objetivo').value = 'Verificar a interface';
                  el('guardar').click();
                  el('titulo').value = 'Em curso';
                  el('pesquisa').value = 'registo';
                  el('pesquisa').dispatchEvent(new Event('input'));
                  return true;
                })()""")
                self.check_resize(tools)
            finally:
                browser.close()

    def check_resize(self, tools, reference=None):
        context = 'window' if reference is not None else 'frames[0]'

        def read(expression):
            return tools.evaluate(f'(w => {expression})({context})')

        def resize(width, height):
            if reference is not None:
                self.assertEqual(resize_screen(tools, width, height), reference[width, height])
            else:
                tools.evaluate(f'frames[0].frameElement.width = {width}; '
                               f'frames[0].frameElement.height = {height}; true')
                self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
                self.assertEqual(read('[w.innerWidth, w.innerHeight]'), [width, height])

        resize(*RESIZE_SIZES[0])
        read("w.document.getElementById('pesquisa').focus()")
        self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
        for width, height in RESIZE_SIZES[1:]:
            resize(width, height)
            state = read("""{
              const document = w.document;
              const field = document.activeElement;
              const rect = field.getBoundingClientRect();
              return [field.id, field.value, document.getElementById('titulo').value,
                      document.getElementById('contagem').textContent,
                      Math.min(rect.top, w.innerHeight - rect.bottom)];
            }""")
            self.assertEqual(state[:4], ['pesquisa', 'registo', 'Em curso', '(1/1)'])
            self.assertGreaterEqual(state[4], 6)

        # A leitura do início da página não deve voltar à pesquisa por si só.
        read("w.scrollTo(0, 0)")
        self.assertTrue(tools.evaluate(READY_JS, await_promise=True))
        resize(320, 700)
        self.assertEqual(read('[w.scrollY, w.document.activeElement.id]'), [0, 'pesquisa'])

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
