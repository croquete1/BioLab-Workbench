"""Medições de CSS no próprio motor que desenha as seis vistas de F06.3."""

import json
import math

from tests.e2e_keyboard import READY_JS

SCALES = (100, 110, 120, 125, 150, 175, 200)
WIDTHS = (320, 346, 360, 480, 600, 768, 1280)
RESIZE_SIZES = ((1280, 950), (320, 700), (700, 320), (360, 700))

# A janela emulada pode indicar DPR 1 e continuar a arredondar à grelha do
# processo. Medir a amostra e a página no mesmo navegador, sem deduzir um
# fator de correção da medição que estamos a testar.
REFERENCE = """(() => {
  const sample = document.createElement('span');
  const control = document.createElement('span');
  sample.style.cssText = 'all: initial; position: fixed; visibility: hidden; ' +
      'top: 0; left: 0; border: 1px solid; ' +
      'outline: 3px solid; outline-offset: 3px';
  sample.style.padding = innerWidth <= 480 ? '12px' : '16px';
  control.style.cssText = 'all: initial; display: block; visibility: hidden; width: 44px; height: 44px';
  sample.append(control);
  document.body.append(sample);
  try {
    const ref = getComputedStyle(sample);
    const box = control.getBoundingClientRect();
    const rules = [...document.styleSheets[0].cssRules];
    const focus = rules.find(r => r.selectorText?.split(',').some(s => s.trim() === ':focus-visible'));
    const section = rules.find(r => r.selectorText === 'section');
    const edge = rules.find(r => r.selectorText === ':root' && r.style.getPropertyValue('--edge'));
    const controls = [...document.querySelectorAll('input,button,textarea,select,a,summary')]
        .filter(el => el.getClientRects().length);
    const small = [];
    for (const el of controls) {
      const rect = el.getBoundingClientRect();
      const minimum = getComputedStyle(el).minHeight;
      if (!minimum.endsWith('px') || !(parseFloat(minimum) >= 44)
          || el.offsetWidth < 44 || el.offsetHeight < 44
          || rect.width < box.width || rect.height < box.height) {
        small.push([el.id || el.tagName, minimum, el.offsetWidth, el.offsetHeight,
                    rect.width, rect.height]);
      }
    }
    return {
      declared: [edge?.style.getPropertyValue('--edge').trim(), section?.style.border,
                 focus?.style.outline, focus?.style.outlineOffset,
                 edge?.style.getPropertyValue('--control').trim()],
      border: ref.borderWidth,
      outline: [ref.outlineWidth, ref.outlineStyle, ref.outlineOffset],
      gap: box.top - sample.getBoundingClientRect().top,
      size: [control.offsetWidth, control.offsetHeight],
      rendered: [box.width, box.height],
      count: controls.length,
      small
    };
  } finally {
    sample.remove();
  }
})()"""


def _positive_pixels(value):
    if not isinstance(value, str) or not value.endswith('px'):
        return False
    pixels = float(value[:-2])
    return math.isfinite(pixels) and pixels > 0


def geometry_reference(tools):
    """Conferir as unidades declaradas antes de usar a medição do navegador."""
    data = tools.evaluate(REFERENCE)
    expected = ['1px solid var(--line)', 'var(--edge)', '3px solid var(--focus)', '3px', '2.75rem']
    if data['declared'] != expected:
        raise AssertionError(f'Medidas declaradas divergentes: {data["declared"]!r}')
    width, style, offset = data['outline']
    if style != 'solid' or not all(_positive_pixels(v) for v in (data['border'], width, offset)):
        raise AssertionError(f'Amostra de espessuras inválida: {data!r}')
    if data['size'] != [44, 44]:
        raise AssertionError(f'Dimensões CSS da amostra inválidas: {data["size"]!r}')
    if not data['count'] or data['small']:
        raise AssertionError(f'Controlos abaixo de 44 px ou ausentes: {data["small"]!r}, '
                             f'amostra desenhada: {data["rendered"]!r}')
    return data


def set_sample_scale(tools, native_scale, percent):
    """Variar só o zoom da cópia sintética, compensando a escala inicial do processo."""
    if type(native_scale) not in (int, float) or not math.isfinite(native_scale) or native_scale <= 0:
        raise ValueError('Escala inicial do navegador inválida.')
    if percent not in SCALES:
        raise ValueError('Escala de ensaio inválida.')
    zoom = percent / 100 / native_scale
    tools.evaluate(f'document.body.style.zoom = {zoom!r}; true')
    effective = tools.evaluate("parseFloat(getComputedStyle(document.body).zoom)")
    if not math.isclose(effective, zoom, rel_tol=0.00001):
        raise AssertionError(f'Zoom não aplicado: {effective!r}, esperado {zoom!r}')


def verify_sample(tools, native_scale, percent):
    """Comparar elementos reais da cópia com a amostra, também em escala unitária."""
    ref = geometry_reference(tools)
    if percent in (100, 200):
        pixels = [round(length * native_scale) for length in ref['rendered']]
        if (pixels != [44 * percent // 100] * 2 or ref['border'] != '1px'
                or ref['outline'] != ['3px', 'solid', '3px']):
            raise AssertionError(f'Escala integral sem correspondência exata: {ref!r}')
    result = tools.evaluate("""(() => {
      const field = document.getElementById('pesquisa') || document.querySelector('nav a');
      field.focus();
      const focus = getComputedStyle(field);
      return {
        active: document.activeElement === field,
        outline: [focus.outlineWidth, focus.outlineStyle, focus.outlineOffset],
        panels: [...document.querySelectorAll('section')].map(el => {
          const css = getComputedStyle(el);
          return [css.borderWidth, css.borderStyle];
        })
      };
    })()""")
    if not result['active'] or result['outline'] != ref['outline']:
        raise AssertionError(f'Foco divergente: {result["outline"]!r}, esperado {ref["outline"]!r}')
    expected = [ref['border'], 'solid']
    if not result['panels'] or any(panel != expected for panel in result['panels']):
        raise AssertionError(f'Bordas divergentes: {result["panels"]!r}, esperado {expected!r}')


def focus_at_edge(tools, *, bottom=False, keep_scroll=False):
    """Conservar a medição imediata, distinguindo foco, recorte e deslocação."""
    # O primeiro caso repete a sequência da VM. Nos outros, impedir apenas a
    # deslocação implícita de focus() para provar a proteção da própria vista.
    script = """(async (bottom, keepScroll) => {
      const links = [...document.querySelectorAll('nav a')];
      const link = bottom ? links[links.length - 1] : links[0];
      const rect = () => link.getBoundingClientRect();
      const gap = () => bottom ? innerHeight - rect().bottom : rect().top;
      const siblings = () => links.filter(a => a !== link).map(a => a.getBoundingClientRect().top);
      const position = () => {
        const {left, top, right, bottom} = rect();
        const hit = [top + 1, (top + bottom) / 2, bottom - 1].every(y =>
            link.contains(document.elementFromPoint((left + right) / 2, y)));
        return {active: document.activeElement === link, top, bottom: innerHeight - bottom,
                scroll: scrollY, hit};
      };
      window.scrollBy(0, bottom ? rect().bottom - innerHeight + 2 : rect().top - 2);
      const start = {gap: gap(), scroll: scrollY, siblings: siblings()};
      if (keepScroll) link.focus({preventScroll: true});
      else link.focus();
      const immediate = position();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const result = {start, immediate, painted: position(), siblings: siblings()};
      if (keepScroll) {
        link.blur();
        result.restored = {active: document.activeElement === link, gap: gap(),
                           scroll: scrollY, siblings: siblings()};
      }
      return result;
    })"""
    return tools.evaluate(f'{script}({json.dumps(bottom)}, {json.dumps(keep_scroll)})',
                          await_promise=True)


def resize_screen(tools, width, height):
    """Conferir as dimensões lógicas do ecrã e devolver as da janela desenhada."""
    tools.call('Emulation.setDeviceMetricsOverride', width=width, height=height,
               screenWidth=width, screenHeight=height, deviceScaleFactor=1, mobile=False)
    if not tools.evaluate(READY_JS, await_promise=True):
        raise AssertionError('Janela indisponível após redimensionamento.')
    screen, window = tools.evaluate('[[screen.width, screen.height], [innerWidth, innerHeight]]')
    if screen != [width, height]:
        raise AssertionError(f'Ecrã {screen!r}, esperado {[width, height]!r}')
    return window


def native_viewports(tools):
    """Medir antes de abrir o documento. A 120%, 700 px podem ocupar 841 píxeis físicos."""
    if tools.evaluate('location.href') != 'about:blank':
        raise AssertionError('A calibração requer a janela vazia inicial.')
    native = tools.evaluate('devicePixelRatio')
    sizes = {}
    for size in RESIZE_SIZES:
        window = resize_screen(tools, *size)
        if window != list(size):
            # Recusar diferenças sem correspondência exata na grelha física.
            # O motor converte a dimensão lógica em precisão simples e precisa
            # de um píxel inteiro para desenhar a última fração.
            projected = tools.evaluate("""(scale => {
              const visual = [visualViewport.width, visualViewport.height];
              const physical = [screen.width, screen.height].map(n => Math.ceil(Math.fround(n * scale)));
              if (!visual.every((n, i) => Math.round(n * scale) === physical[i])) return null;
              return visual.map(Math.round);
            })(""" + json.dumps(native) + ")")
            if window != projected:
                raise AssertionError(f'Janela {window!r}, ecrã {size!r}, projeção {projected!r}')
        sizes[size] = window
    return sizes
