"""F06.3: navegação por teclado com eventos sintetizados num browser real.

Usa o protocolo DevTools do Chromium/Edge já instalado, apenas com a biblioteca
padrão: depuração remota numa porta efémera em 127.0.0.1, perfil temporário e
browser terminado no fim. Os eventos chegam ao pipeline de entrada do browser
(`Input.dispatchKeyEvent`), não ao DOM por `dispatchEvent`; mesmo assim são
sintetizados — não equivalem a teclado físico, leitor de ecrã nem tecnologia
assistiva, e não certificam acessibilidade.
"""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlsplit

from scripts import demo_panel
from tests.e2e_demo_browser import browser_path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'
WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
# Limites explícitos: nenhuma espera do teste é ilimitada.
STARTUP_S = 20
CALL_S = 15
MAX_FRAME = 8 * 1024 * 1024

KEYS = {
    'Tab': ('Tab', 9, None),
    'Enter': ('Enter', 13, '\r'),
    ' ': ('Space', 32, ' '),
    'ArrowRight': ('ArrowRight', 39, None),
}

# Descritor estável do elemento focado: etiqueta, id, href e nome acessível declarado.
FOCUS_JS = """(() => {
  const e = document.activeElement;
  if (!e || e === document.body) return 'BODY';
  let d = e.tagName;
  if (e.id) d += '#' + e.id;
  const href = e.getAttribute('href');
  if (href) d += ' ' + href;
  const label = e.getAttribute('aria-label');
  if (label) d += ' [' + label + ']';
  return d;
})()"""

# Condição de prontidão objetiva: documento completo e dois frames pintados.
READY_JS = """new Promise(resolve => {
  const go = () => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)));
  if (document.readyState === 'complete') go();
  else addEventListener('load', go, {once: true});
})"""

SCROLL_JS = """(() => {
  const r = document.querySelector('[tabindex="0"]');
  return {viewport: innerWidth, scrollWidth: r.scrollWidth, clientWidth: r.clientWidth,
          scrollLeft: r.scrollLeft, focused: document.activeElement === r,
          documentWidth: document.documentElement.scrollWidth,
          layoutWidth: document.documentElement.clientWidth};
})()"""


# A deslocação por teclado pode ser animada: esperar até o scrollLeft ficar
# igual durante 10 frames seguidos (prazo de 3 s) e devolver os frames gastos.
SETTLE_JS = """new Promise(resolve => {
  const r = document.querySelector('[tabindex="0"]');
  let last = r.scrollLeft, still = 0, frames = 0;
  const started = performance.now();
  const step = () => {
    frames += 1;
    still = r.scrollLeft === last ? still + 1 : 0;
    last = r.scrollLeft;
    if (still >= 10 || performance.now() - started > 3000) resolve(frames);
    else requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
})"""


class DevToolsError(RuntimeError):
    pass


class DevTools:
    """Cliente WebSocket mínimo (RFC 6455) para um alvo DevTools local."""

    def __init__(self, ws_url):
        parts = urlsplit(ws_url)
        # Fail-closed: só alvos de depuração na interface local.
        if parts.scheme != 'ws' or parts.hostname != '127.0.0.1' or not parts.port:
            raise DevToolsError(f'alvo DevTools não local: {ws_url}')
        self.sock = socket.create_connection(('127.0.0.1', parts.port), timeout=CALL_S)
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        self.sock.sendall((
            f'GET {parts.path} HTTP/1.1\r\nHost: 127.0.0.1:{parts.port}\r\n'
            'Upgrade: websocket\r\nConnection: Upgrade\r\n'
            f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'
        ).encode('ascii'))
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = self.sock.recv(4096)
            if not chunk or len(head) > 65536:
                raise DevToolsError('handshake WebSocket incompleto')
            head += chunk
        head, self.buffer = head.split(b'\r\n\r\n', 1)
        lines = head.decode('latin-1').split('\r\n')
        if not lines[0].startswith('HTTP/1.1 101'):
            raise DevToolsError(f'handshake recusado: {lines[0]}')
        expected = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode('ascii')).digest()).decode('ascii')
        headers = {k.strip().lower(): v.strip()
                   for k, _, v in (line.partition(':') for line in lines[1:])}
        if headers.get('sec-websocket-accept') != expected:
            raise DevToolsError('Sec-WebSocket-Accept inválido')
        self.next_id = 0

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _read(self, size):
        while len(self.buffer) < size:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise DevToolsError('ligação DevTools fechada')
            self.buffer += chunk
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def _send(self, opcode, payload):
        mask = os.urandom(4)
        header = bytes([0x80 | opcode])
        size = len(payload)
        if size < 126:
            header += bytes([0x80 | size])
        elif size < 65536:
            header += bytes([0x80 | 126]) + struct.pack('!H', size)
        else:
            header += bytes([0x80 | 127]) + struct.pack('!Q', size)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(header + mask + masked)

    def _message(self):
        parts = []
        while True:
            first, second = self._read(2)
            opcode, size = first & 0x0F, second & 0x7F
            if second & 0x80:
                raise DevToolsError('o servidor não pode mascarar frames')
            if size == 126:
                size = struct.unpack('!H', self._read(2))[0]
            elif size == 127:
                size = struct.unpack('!Q', self._read(8))[0]
            if size > MAX_FRAME:
                raise DevToolsError('frame DevTools acima do limite')
            payload = self._read(size)
            if opcode == 0x8:
                raise DevToolsError('o browser fechou a ligação')
            if opcode == 0x9:
                self._send(0xA, payload)
                continue
            if opcode in (0x1, 0x0):
                parts.append(payload)
                if first & 0x80:
                    return json.loads(b''.join(parts).decode('utf-8'))

    def call(self, method, **params):
        self.next_id += 1
        ident = self.next_id
        self._send(0x1, json.dumps({'id': ident, 'method': method,
                                    'params': params}).encode('utf-8'))
        deadline = time.monotonic() + CALL_S
        while time.monotonic() < deadline:
            message = self._message()
            if message.get('id') == ident:
                if 'error' in message:
                    raise DevToolsError(f'{method}: {message["error"]}')
                return message.get('result', {})
        raise DevToolsError(f'{method}: sem resposta em {CALL_S} s')

    def evaluate(self, expression, await_promise=False):
        result = self.call('Runtime.evaluate', expression=expression,
                           returnByValue=True, awaitPromise=await_promise)
        if 'exceptionDetails' in result:
            raise DevToolsError(f'exceção na página: {result["exceptionDetails"]}')
        return result['result'].get('value')

    def press(self, key, shift=False):
        code, virtual, text = KEYS[key]
        common = {'key': key, 'code': code, 'windowsVirtualKeyCode': virtual,
                  'nativeVirtualKeyCode': virtual, 'modifiers': 8 if shift else 0}
        if text is None:
            self.call('Input.dispatchKeyEvent', type='rawKeyDown', **common)
        else:
            self.call('Input.dispatchKeyEvent', type='keyDown', text=text,
                      unmodifiedText=text, **common)
        self.call('Input.dispatchKeyEvent', type='keyUp', **common)

    def focus(self):
        return self.evaluate(FOCUS_JS)


class Browser:
    """Browser headless com perfil temporário e porta de depuração efémera."""

    def __init__(self, directory):
        self.profile = Path(directory) / 'perfil'
        self.process = subprocess.Popen(
            [browser_path(), '--headless', '--disable-gpu', '--no-first-run',
             '--no-default-browser-check', '--disable-extensions',
             '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
             f'--user-data-dir={self.profile}', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            self.port = self._port()
            self.page = DevTools(self._page_target())
        except BaseException:
            self.close()
            raise

    def _port(self):
        marker = self.profile / 'DevToolsActivePort'
        deadline = time.monotonic() + STARTUP_S
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise DevToolsError(f'browser terminou com código {self.process.returncode}')
            try:
                first = marker.read_text(encoding='ascii').splitlines()[0]
                return int(first)
            except (OSError, IndexError, ValueError):
                time.sleep(0.1)
        raise DevToolsError('DevToolsActivePort não apareceu')

    def version(self):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=CALL_S)
        try:
            connection.request('GET', '/json/version')
            return json.loads(connection.getresponse().read(MAX_FRAME)).get('Browser')
        finally:
            connection.close()

    def _page_target(self):
        deadline = time.monotonic() + STARTUP_S
        while time.monotonic() < deadline:
            connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=CALL_S)
            try:
                connection.request('GET', '/json/list')
                targets = json.loads(connection.getresponse().read(MAX_FRAME))
            finally:
                connection.close()
            for target in targets:
                if target.get('type') == 'page' and target.get('webSocketDebuggerUrl'):
                    return target['webSocketDebuggerUrl']
            time.sleep(0.1)
        raise DevToolsError('nenhum separador DevTools disponível')

    def open(self, page, width, height=812):
        tools = self.page
        tools.call('Emulation.setDeviceMetricsOverride', width=width, height=height,
                   deviceScaleFactor=1, mobile=False)
        # Em headless a janela não tem foco do sistema; sem isto o foco não é aplicado.
        tools.call('Emulation.setFocusEmulationEnabled', enabled=True)
        tools.call('Page.enable')
        tools.call('Page.navigate', url=Path(page).resolve().as_uri())
        deadline = time.monotonic() + STARTUP_S
        while tools.evaluate('location.protocol') != 'file:':
            if time.monotonic() > deadline:
                raise DevToolsError('navegação não terminou')
            time.sleep(0.05)
        tools.evaluate(READY_JS, await_promise=True)
        return tools

    def close(self):
        page = getattr(self, 'page', None)
        if page is not None:
            page.close()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)


def generate(module, *args, payload=b''):
    result = subprocess.run([sys.executable, '-m', module, *args], cwd=ROOT,
                            input=payload, capture_output=True, timeout=15)
    if result.returncode != 0 or result.stderr:
        raise AssertionError(f'{module}: {result.returncode} {result.stderr!r}')
    return result.stdout


def report_envelope():
    return json.dumps({
        'schema_version': 1,
        'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }).encode('utf-8')


def comparison_envelope():
    previous = demo_panel.fixture_inventory()
    current = demo_panel.fixture_inventory()
    current['memory'].update(status='partial', available_bytes=None)
    current['graphics'] = {'status': 'unavailable', 'devices': []}
    return json.dumps({'schema_version': 1, 'previous': previous,
                       'current': current}).encode('utf-8')


def pages(directory):
    """Gera as páginas reais a partir do checkout, sem as alterar."""
    root = Path(directory)
    generated = {
        'a1': generate('scripts.demo_panel'),
        'a2': generate('scripts.metadata_report', '--format', 'html', payload=report_envelope()),
        'a2-adaptador': generate('scripts.metadata_report', '--format', 'html', '--adapter',
                                 str(FIXTURES / 'adapter-describe-v1.json'),
                                 payload=report_envelope()),
        'comparacao': generate('scripts.hardware_compare', '--format', 'html',
                               payload=comparison_envelope()),
    }
    result = {}
    for name, content in generated.items():
        path = root / f'{name}.html'
        path.write_bytes(content)
        result[name] = path
    return result


class DevToolsClientTests(unittest.TestCase):
    """Fronteira do cliente, sem browser: só alvos ws:// em 127.0.0.1."""

    def test_non_local_targets_are_refused_before_connecting(self):
        for url in ('ws://example.org:9222/devtools/page/x', 'wss://127.0.0.1:9222/x',
                    'ws://0.0.0.0:9222/x', 'ws://localhost:9222/x', 'ws://127.0.0.1/x',
                    'http://127.0.0.1:9222/x'):
            with self.subTest(url=url):
                with self.assertRaises(DevToolsError):
                    DevTools(url)


TAB_ORDER = {
    'a1': ['A #conteudo', 'A #registos', 'A #referencias', 'A #comparacao', 'A #inventario',
           'A #limites', 'SUMMARY', 'A #registos'],
    'a2': ['A #conteudo', 'A #referencias', 'A #comparacao', 'A #inventario', 'A #limites',
           'DIV [Tabela de diferenças]', 'A #conteudo'],
    'a2-adaptador': ['A #conteudo', 'A #referencias', 'A #comparacao', 'A #inventario',
                     'A #adaptador', 'A #limites', 'DIV [Tabela de diferenças]', 'A #conteudo'],
    'comparacao': ['A #conteudo', 'A #comparacao', 'A #limites',
                   'DIV [Tabela de comparação de inventários]', 'A #conteudo'],
}
REPEATS = 5


def log(kind, **fields):
    print(f'{kind} system={platform.system()} {json.dumps(fields, sort_keys=True, ensure_ascii=False)}',
          flush=True)


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix='biolab-kbd-')
        cls.pages = pages(cls.directory.name)
        cls.browser = Browser(cls.directory.name)
        log('KEYBOARD_BROWSER', browser=cls.browser.version(), python=platform.python_version(),
            pages={name: hashlib.sha256(path.read_bytes()).hexdigest()
                   for name, path in cls.pages.items()})

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.directory.cleanup()

    def tabs(self, tools, count, shift=False):
        sequence = []
        for _ in range(count):
            tools.press('Tab', shift=shift)
            sequence.append(tools.focus())
        return sequence

    def test_tab_and_shift_tab_follow_document_order_without_trap(self):
        for name, expected in TAB_ORDER.items():
            with self.subTest(page=name):
                tools = self.browser.open(self.pages[name], 1280)
                self.assertEqual(tools.focus(), 'BODY')
                forward = self.tabs(tools, len(expected))
                self.assertEqual(forward, expected)
                # Sem armadilha: depois do último elemento o foco volta ao atalho. O Edge
                # para antes em BODY (interface do browser); o Chrome do CI salta direto.
                wrap = self.tabs(tools, 1)
                if wrap == ['BODY']:
                    wrap += self.tabs(tools, 1)
                self.assertIn(wrap, (['BODY', expected[0]], [expected[0]]))
                tools = self.browser.open(self.pages[name], 1280)
                self.tabs(tools, len(expected))
                backward = self.tabs(tools, len(expected) - 1, shift=True)
                self.assertEqual(backward, expected[-2::-1])
                log('KEYBOARD_TAB_ORDER', page=name, forward=forward, backward=backward, wrap=wrap)

    def test_enter_on_skip_link_moves_focus_to_main(self):
        for name, after in [('a2', 'DIV [Tabela de diferenças]'), ('a1', 'SUMMARY'),
                            ('comparacao', 'DIV [Tabela de comparação de inventários]')]:
            with self.subTest(page=name):
                tools = self.browser.open(self.pages[name], 1280)
                self.assertEqual(self.tabs(tools, 1), ['A #conteudo'])
                tools.press('Enter')
                self.assertEqual(tools.focus(), 'MAIN#conteudo')
                self.assertEqual(tools.evaluate('location.hash'), '#conteudo')
                # O Tab seguinte continua a partir do conteúdo principal, sem voltar à navegação.
                self.assertEqual(self.tabs(tools, 1), [after])

    def test_enter_on_section_link_focuses_section_at_top(self):
        cases = [('a2', 3, 'comparacao'), ('a2-adaptador', 5, 'adaptador'),
                 ('comparacao', 3, 'limites')]
        for name, position, target in cases:
            with self.subTest(page=name, target=target):
                tools = self.browser.open(self.pages[name], 1280)
                self.assertEqual(self.tabs(tools, position)[-1], f'A #{target}')
                tools.press('Enter')
                self.assertEqual(tools.focus(), f'SECTION#{target}')
                top = tools.evaluate(
                    f"Math.round(document.getElementById('{target}').getBoundingClientRect().top) + 0")
                # Secções curtas no fim da página podem não alcançar o topo; não pode ficar fora da janela.
                self.assertGreaterEqual(top, 0)
                self.assertLess(top, tools.evaluate('innerHeight'))
                log('KEYBOARD_SECTION', page=name, target=target, top=top)

    def test_details_toggles_with_space_and_enter_keeping_focus(self):
        tools = self.browser.open(self.pages['a1'], 1280)
        self.assertEqual(self.tabs(tools, 7)[-1], 'SUMMARY')
        state = "document.activeElement.parentElement.open"
        initial = tools.evaluate(state)
        tools.press(' ')
        self.assertEqual(tools.evaluate(state), not initial)
        self.assertEqual(tools.focus(), 'SUMMARY')
        tools.press('Enter')
        self.assertEqual(tools.evaluate(state), initial)
        self.assertEqual(tools.focus(), 'SUMMARY')

    def test_narrow_table_region_scrolls_with_arrows_after_readiness(self):
        # Prontidão objetiva antes de cada ensaio (READY_JS em Browser.open);
        # estado registado antes e depois. Repetido em navegações novas.
        for name, region_position in [('a2', 6), ('a2-adaptador', 7), ('comparacao', 4)]:
            for trial in range(1, REPEATS + 1):
                with self.subTest(page=name, trial=trial):
                    tools = self.browser.open(self.pages[name], 375)
                    before = tools.evaluate(SCROLL_JS)
                    self.assertEqual(before['viewport'], 375)
                    self.assertEqual(before['scrollLeft'], 0)
                    self.assertGreater(before['scrollWidth'], before['clientWidth'])
                    self.assertEqual(self.tabs(tools, region_position)[-1][:4], 'DIV ')
                    for _ in range(5):
                        tools.press('ArrowRight')
                    immediate = tools.evaluate(SCROLL_JS)['scrollLeft']
                    frames = tools.evaluate(SETTLE_JS, await_promise=True)
                    after = tools.evaluate(SCROLL_JS)
                    self.assertIs(after['focused'], True)
                    self.assertGreater(after['scrollLeft'], 0)
                    # Sem transbordo: largura do documento dentro da área útil (exclui a barra vertical).
                    self.assertLessEqual(after['documentWidth'], after['layoutWidth'])
                    log('KEYBOARD_SCROLL', page=name, trial=trial, before=before, after=after,
                        immediate_scroll_left=immediate, settle_frames=frames)


if __name__ == '__main__' and sys.argv[1:] == ['--explorar']:
    with tempfile.TemporaryDirectory(prefix='biolab-kbd-') as directory:
        generated = pages(directory)
        browser = Browser(directory)
        try:
            for name, path in generated.items():
                tools = browser.open(path, 1280)
                sequence = []
                for _ in range(12):
                    tools.press('Tab')
                    sequence.append(tools.focus())
                print(name, json.dumps(sequence, ensure_ascii=False, indent=1))
        finally:
            browser.close()
    sys.exit(0)

if __name__ == '__main__':
    unittest.main()
