"""F06.3: navegação por teclado com eventos sintetizados num browser real.

Usa o protocolo DevTools do Chromium/Edge já instalado, apenas com a biblioteca
padrão: depuração remota numa porta efémera em 127.0.0.1, perfil temporário e
browser terminado no fim. Os eventos chegam ao pipeline de entrada do browser
(`Input.dispatchKeyEvent`), não ao DOM por `dispatchEvent`; mesmo assim são
sintetizados — não equivalem a teclado físico, leitor de ecrã nem tecnologia
assistiva, e não certificam acessibilidade.
"""
import base64
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import urlsplit

from scripts import demo_panel, hardware_compare, hardware_summary, nvidia_telemetry, report_audit_view
from tests.e2e_demo_browser import browser_path
from tests.browser_support import BrowserDirectory, CLEANUP_S, DEVTOOLS_FLAGS, workspace_browser_evidence

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'
WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
# Limites explícitos: nenhuma espera do teste é ilimitada.
STARTUP_S = 20
# Apenas aquisição inicial do marcador, não navegação nem testes.
PORT_STARTUP_S = (20, 40)
DISCOVERY_PROBE_S = 5
CALL_S = 15
CLOSE_S = 5
MAX_FRAME = 8 * 1024 * 1024
MAX_MESSAGE = 16 * 1024 * 1024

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
# igual durante 10 frames seguidos, com prazo. Devolve o estado explícito:
# `settled` só é verdadeiro se estabilizou antes do prazo; esgotar o prazo
# com movimento contínuo dá `settled: false`, que o teste recusa.
SETTLE_TEMPLATE = """new Promise(resolve => {
  const r = document.querySelector('[tabindex="0"]');
  let last = r.scrollLeft, still = 0, frames = 0;
  const started = performance.now();
  const step = () => {
    frames += 1;
    still = r.scrollLeft === last ? still + 1 : 0;
    last = r.scrollLeft;
    // Prazo primeiro: um décimo frame igual depois do prazo não conta.
    if (performance.now() - started >= %d) resolve({settled: false, frames});
    else if (still >= 10) resolve({settled: true, frames});
    else requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
})"""
SETTLE_MS = 3000
SETTLE_JS = SETTLE_TEMPLATE % SETTLE_MS


def require_settled(result):
    """Recusa tudo o que não seja estabilização explícita antes do prazo."""
    if not isinstance(result, dict) or result.get('settled') is not True:
        raise DevToolsError(f'deslocação não estabilizou dentro do prazo: {result!r}')
    return result['frames']


class DevToolsError(RuntimeError):
    pass


class DevToolsDeadlineError(DevToolsError):
    """Prazo de transporte esgotado, distinto de erro de protocolo."""


class StartupTargetTimeout(DevToolsError):
    """Processo vivo, mas sem alvo HTTP pronto no prazo de arranque."""


class StartupPortTimeout(DevToolsError):
    """Browser ainda vivo, mas sem marcador válido dentro do prazo."""


def remaining(deadline, clock):
    """Tempo que falta até ao prazo absoluto; erro se já passou."""
    left = deadline - clock()
    if left <= 0:
        raise DevToolsDeadlineError('prazo absoluto esgotado')
    return left


def recv_before(sock, deadline, clock, size=65536):
    """Um `recv` limitado pelo prazo absoluto, não só pelo timeout de cada leitura."""
    sock.settimeout(remaining(deadline, clock))
    try:
        chunk = sock.recv(size)
    except socket.timeout:
        raise DevToolsDeadlineError('prazo absoluto esgotado durante a leitura') from None
    remaining(deadline, clock)
    return chunk


def send_before(sock, data, deadline, clock):
    """`sendall` limitado pelo tempo que falta; o prazo é revalidado depois."""
    sock.settimeout(remaining(deadline, clock))
    try:
        sock.sendall(data)
    except socket.timeout:
        raise DevToolsDeadlineError('prazo absoluto esgotado durante o envio') from None
    remaining(deadline, clock)


def http_json(port, path, deadline, clock=time.monotonic):
    """GET HTTP de descoberta em 127.0.0.1, inteiro dentro do prazo absoluto.

    Exige `Content-Length` (o servidor DevTools envia-o) e lê exatamente esse
    número de bytes, com o mesmo limite de tamanho das mensagens.
    """
    sock = socket.create_connection(('127.0.0.1', port),
                                    timeout=remaining(deadline, clock))
    try:
        send_before(sock, f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n'
                    'Connection: close\r\n\r\n'.encode('ascii'), deadline, clock)
        data = b''
        header_limit = 64 * 1024
        while b'\r\n\r\n' not in data:
            # Até três bytes adicionais podem ser o início do delimitador.
            if len(data) > header_limit + 3:
                raise DevToolsError('cabeçalhos HTTP DevTools acima do limite')
            chunk = recv_before(sock, deadline, clock)
            if not chunk:
                raise DevToolsError('cabeçalhos HTTP DevTools incompletos')
            data += chunk
        head, _, body = data.partition(b'\r\n\r\n')
        if len(head) > header_limit:
            raise DevToolsError('cabeçalhos HTTP DevTools acima do limite')
        lines = head.decode('latin-1').split('\r\n')
        status = lines[0].split(' ', 2)[:2]
        if status not in (['HTTP/1.0', '200'], ['HTTP/1.1', '200']):
            raise DevToolsError(f'resposta HTTP DevTools inválida: {lines[0][:80]!r}')
        # A descoberta só suporta Content-Length. Não aceitar transfer
        # encoding concorrente, obs-fold ou espaços no nome de um campo.
        lengths = []
        for line in lines[1:]:
            name, sep, value = line.partition(':')
            if (not sep or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
                    or any((ord(char) < 32 and char != '\t') or ord(char) == 127
                           for char in value)):
                raise DevToolsError('campo HTTP DevTools inválido')
            if name.lower() == 'transfer-encoding':
                raise DevToolsError('Transfer-Encoding DevTools não suportado')
            if name.lower() == 'content-length':
                lengths.append(value.strip(' \t'))
        # Um único comprimento decimal ASCII; não converter números enormes.
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            raise DevToolsError('Content-Length DevTools ausente ou inválido')
        decimal = lengths[0].lstrip('0') or '0'
        if len(decimal) > len(str(MAX_MESSAGE)):
            raise DevToolsError('Content-Length DevTools acima do limite')
        length = int(decimal)
        if length > MAX_MESSAGE:
            raise DevToolsError('Content-Length DevTools acima do limite')
        while len(body) < length:
            chunk = recv_before(sock, deadline, clock)
            if not chunk:
                raise DevToolsError('corpo HTTP DevTools incompleto')
            body += chunk
    finally:
        sock.close()
    document = json.loads(body[:length])
    remaining(deadline, clock)
    return document


class DevTools:
    """Cliente WebSocket mínimo (RFC 6455) para um alvo DevTools local.

    Cada operação tem um prazo monotónico absoluto, fixado antes do primeiro
    envio e aplicado a cada leitura (handshake incluído). Uma resposta que só
    fica completa depois do prazo é recusada, mesmo que já esteja no buffer.
    O tamanho agregado de uma mensagem fragmentada é limitado antes de ler o
    fragmento seguinte.
    """

    def __init__(self, ws_url, timeout=CALL_S, clock=time.monotonic,
                 max_message=MAX_MESSAGE):
        parts = urlsplit(ws_url)
        # Fail-closed: só alvos de depuração na interface local.
        if parts.scheme != 'ws' or parts.hostname != '127.0.0.1' or not parts.port:
            raise DevToolsError(f'alvo DevTools não local: {ws_url}')
        self.timeout, self.clock, self.max_message = timeout, clock, max_message
        deadline = clock() + timeout
        sock = socket.create_connection(('127.0.0.1', parts.port),
                                        timeout=remaining(deadline, clock))
        try:
            self._handshake(sock, f'127.0.0.1:{parts.port}', parts.path, deadline)
        except BaseException:
            sock.close()
            raise

    @classmethod
    def over(cls, sock, path='/x', timeout=CALL_S, clock=time.monotonic,
             max_message=MAX_MESSAGE):
        """Handshake sobre um socket já ligado (regressões com `socketpair`)."""
        self = cls.__new__(cls)
        self.timeout, self.clock, self.max_message = timeout, clock, max_message
        try:
            self._handshake(sock, '127.0.0.1:1', path, clock() + timeout)
        except BaseException:
            sock.close()
            raise
        return self

    def _handshake(self, sock, host, path, deadline):
        self.sock = sock
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        send_before(sock, (
            f'GET {path} HTTP/1.1\r\nHost: {host}\r\n'
            'Upgrade: websocket\r\nConnection: Upgrade\r\n'
            f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'
        ).encode('ascii'), deadline, self.clock)
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = recv_before(sock, deadline, self.clock, 4096)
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

    def _read(self, size, deadline):
        while len(self.buffer) < size:
            chunk = recv_before(self.sock, deadline, self.clock)
            if not chunk:
                raise DevToolsError('ligação DevTools fechada')
            self.buffer += chunk
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def _send(self, opcode, payload, deadline):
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
        send_before(self.sock, header + mask + masked, deadline, self.clock)

    def _message(self, deadline):
        parts, total = [], 0
        while True:
            first, second = self._read(2, deadline)
            opcode, size = first & 0x0F, second & 0x7F
            if second & 0x80:
                raise DevToolsError('o servidor não pode mascarar frames')
            if size == 126:
                size = struct.unpack('!H', self._read(2, deadline))[0]
            elif size == 127:
                size = struct.unpack('!Q', self._read(8, deadline))[0]
            if size > MAX_FRAME:
                raise DevToolsError('frame DevTools acima do limite')
            data_frame = opcode in (0x1, 0x0)
            # Limite agregado verificado antes de ler/acumular o fragmento.
            if data_frame and total + size > self.max_message:
                raise DevToolsError('mensagem DevTools acima do limite agregado')
            payload = self._read(size, deadline)
            if opcode == 0x8:
                raise DevToolsError('o browser fechou a ligação')
            if opcode == 0x9:
                self._send(0xA, payload, deadline)
                continue
            if data_frame:
                parts.append(payload)
                total += size
                if first & 0x80:
                    return json.loads(b''.join(parts).decode('utf-8'))

    def call(self, method, deadline=None, **params):
        """Chamada com prazo absoluto: o menor entre `timeout` e `deadline` dado."""
        self.next_id += 1
        ident = self.next_id
        # Prazo absoluto fixado antes do envio e válido até à receção completa.
        own = self.clock() + self.timeout
        deadline = own if deadline is None else min(own, deadline)
        self._send(0x1, json.dumps({'id': ident, 'method': method,
                                    'params': params}).encode('utf-8'), deadline)
        while True:
            message = self._message(deadline)
            # Recusa uma resposta completada depois do prazo, mesmo já em buffer.
            remaining(deadline, self.clock)
            if message.get('id') == ident:
                if 'error' in message:
                    raise DevToolsError(f'{method}: {message["error"]}')
                return message.get('result', {})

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


# Marca o documento atual antes de navegar; o documento novo não a tem.
STALE_MARK_JS = "window.__biolabPrevious = %s; true"
STALE_CHECK_JS = "window.__biolabPrevious === undefined"


class Browser:
    """Browser headless com perfil temporário e porta de depuração efémera."""

    def __init__(self, directory):
        executable = browser_path()
        for attempt, timeout in enumerate(PORT_STARTUP_S, 1):
            # Nunca reutilizar o perfil de um processo cujo arranque falhou.
            self.profile = Path(tempfile.mkdtemp(prefix='perfil-', dir=directory))
            self.page = None
            self.process = subprocess.Popen(
                [executable, *DEVTOOLS_FLAGS,
                 f'--user-data-dir={self.profile}', 'about:blank'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                self.port = self._port(timeout)
                self.page = DevTools(self._page_target(timeout))
            except (StartupPortTimeout, StartupTargetTimeout) as error:
                self.close()
                # Recuperar apenas prontidão anterior ao handshake/navegação.
                stage = 'marker' if isinstance(error, StartupPortTimeout) else 'target'
                print(f'BROWSER_STARTUP {stage}_timeout attempt={attempt} '
                      f'limit_s={timeout}', file=sys.stderr, flush=True)
                if attempt == len(PORT_STARTUP_S):
                    raise
                continue
            except BaseException:
                self.close()
                raise
            if attempt > 1:
                print(f'BROWSER_STARTUP recovered attempt={attempt}', file=sys.stderr, flush=True)
            return

    def _port(self, timeout):
        marker = self.profile / 'DevToolsActivePort'
        deadline = time.monotonic() + timeout
        while True:
            if self.process.poll() is not None:
                raise DevToolsError(f'browser terminou com código {self.process.returncode}')
            if time.monotonic() >= deadline:
                break
            try:
                first = marker.read_text(encoding='ascii').splitlines()[0]
                port = int(first)
            except (OSError, IndexError, ValueError):
                pass
            else:
                if 1 <= port <= 65535 and time.monotonic() < deadline:
                    return port
            left = deadline - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(0.1, left))
        if self.process.poll() is not None:
            raise DevToolsError(f'browser terminou com código {self.process.returncode}')
        raise StartupPortTimeout('DevToolsActivePort não apareceu dentro do prazo')

    def version(self):
        return http_json(self.port, '/json/version', time.monotonic() + CALL_S).get('Browser')

    def confirm_workspace_browser(self) -> None:
        # Consultar a sessão em branco, antes de executar JavaScript do caderno.
        version = self.page.call('Browser.getVersion')
        command = self.page.call('Browser.getBrowserCommandLine')
        if type(version) is not dict or type(command) is not dict:
            raise DevToolsError('Respostas de arranque inválidas.')
        evidence = workspace_browser_evidence(
            sys.platform, self.page.evaluate('navigator.platform'), version.get('product'),
            command.get('arguments'), str(self.profile))
        print(evidence, file=sys.stderr, flush=True)

    def _page_target(self, timeout=STARTUP_S):
        # Uma ligação ainda não pronta não consome todo o orçamento.
        # As sondagens curtas partilham um único prazo absoluto; nunca
        # repetir erros de protocolo ou aceitar uma resposta tardia.
        clock = time.monotonic
        deadline = clock() + timeout
        while clock() < deadline:
            if self.process.poll() is not None:
                raise DevToolsError(f'browser terminou com código {self.process.returncode}')
            probe_deadline = min(deadline, clock() + DISCOVERY_PROBE_S)
            try:
                targets = http_json(self.port, '/json/list', probe_deadline, clock=clock)
            except (DevToolsDeadlineError, socket.timeout, ConnectionRefusedError):
                targets = []
            if clock() < probe_deadline:
                if type(targets) is not list:
                    raise DevToolsError('lista de alvos DevTools inválida')
                for target in targets:
                    if type(target) is not dict:
                        raise DevToolsError('alvo DevTools inválido')
                    if target.get('type') != 'page' or not target.get('webSocketDebuggerUrl'):
                        continue
                    url = target['webSocketDebuggerUrl']
                    if type(url) is not str:
                        raise DevToolsError('URL DevTools inválido')
                    parts = urlsplit(url)
                    if (parts.scheme != 'ws' or parts.hostname != '127.0.0.1'
                            or parts.port != self.port or parts.username is not None
                            or parts.password is not None):
                        raise DevToolsError('alvo DevTools divergente da porta selecionada')
                    if self.process.poll() is not None:
                        raise DevToolsError(f'browser terminou com código {self.process.returncode}')
                    if clock() < probe_deadline:
                        return url
                    break
            left = deadline - clock()
            if left <= 0:
                break
            time.sleep(min(0.1, left))
        if self.process.poll() is not None:
            raise DevToolsError(f'browser terminou com código {self.process.returncode}')
        raise StartupTargetTimeout('alvo HTTP DevTools não ficou pronto dentro do prazo')

    def open(self, page, width, height=812, startup_s=STARTUP_S):
        """Navega e só devolve quando o documento ativo é o desta navegação.

        Identidade da navegação, não só do URL: o `loaderId` devolvido por
        `Page.navigate` tem de ser o do frame principal, e a marca deixada no
        documento anterior tem de ter desaparecido. Assim, reabrir o mesmo URL
        nunca aceita o documento anterior. `errorText` é sempre um erro.
        """
        tools = self.page
        tools.call('Emulation.setDeviceMetricsOverride', width=width, height=height,
                   deviceScaleFactor=1, mobile=False)
        # Em headless a janela não tem foco do sistema; sem isto o foco não é aplicado.
        tools.call('Emulation.setFocusEmulationEnabled', enabled=True)
        tools.call('Page.enable')
        url = Path(page).resolve().as_uri()
        tools.evaluate(STALE_MARK_JS % json.dumps(os.urandom(8).hex()))
        navigation = tools.call('Page.navigate', url=url)
        if navigation.get('errorText'):
            raise DevToolsError(f'Page.navigate: {navigation["errorText"]}')
        loader = navigation.get('loaderId')
        if not loader:
            raise DevToolsError('Page.navigate sem loaderId: navegação nova não identificada')
        clock = getattr(tools, 'clock', time.monotonic)
        deadline = clock() + startup_s
        while True:
            # Cada consulta usa só o orçamento restante, e o prazo é verificado
            # antes de aceitar o frame: um frame correto mas tardio é recusado.
            frame = tools.call('Page.getFrameTree', deadline=deadline)['frameTree']['frame']
            remaining(deadline, clock)
            if frame.get('loaderId') == loader and frame.get('url') == url:
                break
            time.sleep(min(0.05, remaining(deadline, clock)))
        if tools.call('Runtime.evaluate', deadline=deadline, expression=STALE_CHECK_JS,
                      returnByValue=True).get('result', {}).get('value') is not True:
            raise DevToolsError('o documento ativo ainda é o anterior')
        tools.evaluate(READY_JS, await_promise=True)
        return tools

    def close(self):
        page = getattr(self, 'page', None)
        process = getattr(self, 'process', None)
        try:
            if page is not None and process is not None and process.poll() is None:
                # Pedir ao Chromium que feche o perfil antes de terminar o processo.
                # O próprio encerramento pode fechar a ligação antes da resposta.
                try:
                    page.call('Browser.close', deadline=time.monotonic() + CLOSE_S)
                except (DevToolsError, OSError, ValueError):
                    pass
                try:
                    process.wait(timeout=CLOSE_S)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            try:
                if page is not None:
                    page.close()
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)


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


def diagnostic_fixture(root):
    """Diagnóstico misto v5 real; remover as entradas antes da apresentação."""
    valid = root / 'private-valid.json'
    invalid = root / 'private-invalid.json'
    missing = root / 'private-missing.json'
    raw = root / 'private-inventory.json'
    references = root / 'private-references.json'
    telemetry = root / 'private-telemetry.json'
    comparison = root / 'private-comparison.json'
    inventory = demo_panel.fixture_inventory()
    valid.write_text(json.dumps(hardware_summary.validate_inventory(inventory)), encoding='utf-8')
    raw.write_text(json.dumps(inventory), encoding='utf-8')
    references.write_bytes((FIXTURES / 'a2-current-v1.json').read_bytes())
    # Estado indisponível sintético, sem consultar o hardware do runner.
    telemetry.write_bytes(nvidia_telemetry.encode_report(nvidia_telemetry.result('unavailable')))
    comparison.write_bytes(generate('scripts.hardware_compare',
                                    '--include-vram-distribution', payload=comparison_envelope()))
    invalid.write_bytes(b'null')
    entries = [
        ('inventory-summary', valid, 'coherent'),
        ('references', references, 'coherent'),
        ('nvidia-telemetry', telemetry, 'coherent'),
        ('inventory-projection', raw, 'coherent'),
        ('inventory-comparison', comparison, 'coherent'),
        ('inventory-comparison', invalid, 'invalid'),
        ('inventory-comparison', missing, 'unreadable'),
        ('inventory-summary', invalid, 'invalid'),
        ('inventory-summary', missing, 'unreadable'),
    ]
    items = [entries[i % len(entries)] for i in range(32)]
    command = [sys.executable, '-m', 'scripts.report_audit']
    for kind, path, _ in items:
        command.extend(('--item', kind, str(path)))
    result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
    if result.returncode != 2 or result.stderr:
        raise AssertionError('O diagnóstico misto não devolveu o código esperado.')
    data = report_audit_view.decode_report(result.stdout)
    expected = [{'position': i, 'kind': kind, 'state': state}
                for i, (kind, _, state) in enumerate(items, 1)]
    if data['schema_version'] != 5 or data['items'] != expected:
        raise AssertionError('Versão, ordem ou estados divergentes na conferência real.')
    path = root / 'diagnostico.json'
    path.write_bytes(result.stdout)
    # O consumidor só necessita do diagnóstico, não dos documentos originais.
    for source in (valid, invalid, raw, references, telemetry, comparison):
        source.unlink()
    return generate('scripts.report_audit_view', str(path))


def distribution_fixture(root):
    previous, current = demo_panel.fixture_inventory(), demo_panel.fixture_inventory()
    for offset, inventory in ((0, previous), (256, current)):
        inventory['graphics'] = {'status': 'observed', 'devices': [
            {'vram_status': 'observed', 'vram_total_bytes': (offset + i + 1) * 1024**2,
             'name': 'private-device'} for i in range(256)]}
    payload = json.dumps({'schema_version': 1, 'previous': previous,
                          'current': current}).encode('utf-8')
    result = generate('scripts.hardware_compare', '--include-vram-distribution', payload=payload)
    data = json.loads(result)
    if len(data['vram_distribution']) != 512:
        raise AssertionError('União máxima incompleta.')
    (root / 'comparacao-vram.json').write_bytes(result)
    return generate('scripts.hardware_compare', '--include-vram-distribution',
                    '--format', 'html', payload=payload)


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
        'diagnostico': diagnostic_fixture(root),
        'comparacao-vram': distribution_fixture(root),
    }
    result = {}
    for name, content in generated.items():
        path = root / f'{name}.html'
        path.write_bytes(content)
        result[name] = path
    return result


class FakeClock:
    """Relógio simulado: só avança quando o transporte simulado o manda."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FakeSocket:
    """Transporte simulado, sem rede: entrega fragmentos com atrasos no relógio.

    `script` é uma lista de (atraso em s, bytes). Um atraso maior do que o
    timeout em vigor comporta-se como `socket.timeout`. A resposta ao handshake
    é calculada a partir da chave enviada pelo cliente.
    """

    def __init__(self, clock, script, handshake_delay=0.0, send_delay=0.0, status='101'):
        self.clock, self.script = clock, list(script)
        self.handshake_delay, self.send_delay, self.status = handshake_delay, send_delay, status
        self.sent, self.timeout, self.closed, self.handshaken = b'', None, False, False
        self.send_delays, self.send_timeouts = [], []

    def settimeout(self, value):
        self.timeout = value

    def sendall(self, data):
        self.send_timeouts.append(self.timeout)
        if self.handshaken:
            delay = self.send_delays.pop(0) if self.send_delays else self.send_delay
            self._deliver(delay, b'')
        self.sent += data

    def _deliver(self, delay, data):
        if self.timeout is not None and delay > self.timeout:
            self.clock.now += self.timeout
            raise socket.timeout('simulado')
        self.clock.now += delay
        return data

    def recv(self, size):
        if not self.handshaken:
            self.handshaken = True
            key = self.sent.split(b'Sec-WebSocket-Key: ')[1].split(b'\r\n')[0]
            accept = base64.b64encode(hashlib.sha1(key + WS_GUID.encode('ascii')).digest())
            return self._deliver(self.handshake_delay, (
                f'HTTP/1.1 {self.status} Switching Protocols\r\n'.encode('ascii')
                + b'Upgrade: websocket\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n'))
        if not self.script:
            return b''
        delay, data = self.script.pop(0)
        return self._deliver(delay, data)

    def close(self):
        self.closed = True


def frame(payload, final=True, opcode=0x1):
    """Frame de servidor (sem máscara)."""
    first = (0x80 if final else 0) | opcode
    size = len(payload)
    if size < 126:
        return bytes([first, size]) + payload
    return bytes([first, 126]) + struct.pack('!H', size) + payload


def fragments(message, count):
    data = json.dumps(message).encode('utf-8')
    step = -(-len(data) // count)
    chunks = [data[i:i + step] for i in range(0, len(data), step)]
    return [frame(chunk, final=index == len(chunks) - 1, opcode=0x1 if index == 0 else 0x0)
            for index, chunk in enumerate(chunks)]


class DevToolsClientTests(unittest.TestCase):
    """Fronteira e prazos do cliente, sem browser nem rede (transporte simulado)."""

    def test_non_local_targets_are_refused_before_connecting(self):
        for url in ('ws://example.org:9222/devtools/page/x', 'wss://127.0.0.1:9222/x',
                    'ws://0.0.0.0:9222/x', 'ws://localhost:9222/x', 'ws://127.0.0.1/x',
                    'http://127.0.0.1:9222/x'):
            with self.subTest(url=url):
                with self.assertRaises(DevToolsError):
                    DevTools(url)

    def client(self, script, **options):
        clock = FakeClock()
        sock = FakeSocket(clock, script, **{k: options.pop(k) for k in
                                           ('handshake_delay', 'send_delay', 'status')
                                           if k in options})
        return DevTools.over(sock, clock=clock, **options), sock, clock

    def test_fragmented_reply_past_absolute_deadline_is_refused(self):
        # RED da revisão: 3 fragmentos, 6 s cada, aceite aos 18 s com CALL_S = 15.
        reply = {'id': 1, 'result': {'ok': True}}
        tools, _, clock = self.client([(6.0, chunk) for chunk in fragments(reply, 3)])
        with self.assertRaises(DevToolsError):
            tools.call('Teste.metodo')
        self.assertLessEqual(clock.now, CALL_S)

    def test_fragmented_reply_within_deadline_is_accepted(self):
        reply = {'id': 1, 'result': {'ok': True}}
        tools, _, _ = self.client([(1.0, chunk) for chunk in fragments(reply, 3)])
        self.assertEqual(tools.call('Teste.metodo'), {'ok': True})

    def test_slow_send_is_bounded_even_with_reply_buffered(self):
        # As duas respostas chegam juntas na primeira chamada. Na segunda, o envio
        # lento esgota o prazo: a resposta em buffer não pode ser aceite.
        data = frame(b'{"id": 1, "result": {}}') + frame(b'{"id": 2, "result": {}}')
        tools, sock, clock = self.client([(0.1, data)])
        self.assertEqual(tools.call('Teste.um'), {})
        started = clock.now
        sock.send_delay = CALL_S + 1
        with self.assertRaises(DevToolsError):
            tools.call('Teste.dois')
        self.assertLessEqual(clock.now - started, CALL_S)
        # Dentro do prazo, a mesma resposta em buffer é aceite.
        tools, sock, _ = self.client([(0.1, data)])
        tools.call('Teste.um')
        sock.send_delay = CALL_S - 1
        self.assertEqual(tools.call('Teste.dois'), {})

    def test_pong_uses_the_call_deadline(self):
        ping = frame(b'p', opcode=0x9)
        tools, sock, clock = self.client([(0.1, ping), (0.1, frame(b'{"id": 1, "result": {}}'))])
        sock.send_delays = [0.0, CALL_S + 5]
        with self.assertRaises(DevToolsError):
            tools.call('Teste.metodo')
        self.assertLessEqual(clock.now, CALL_S + 0.1)

    def test_handshake_send_has_a_timeout(self):
        _, sock, _ = self.client([])
        self.assertTrue(sock.send_timeouts)
        self.assertTrue(all(t is not None and 0 < t <= CALL_S for t in sock.send_timeouts))

    def test_slow_http_discovery_is_bounded(self):
        clock = FakeClock()
        body = b'[{"type": "page"}]'
        response = (b'HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n' % len(body)) + body
        script = [(6.0, response[i:i + 10]) for i in range(0, len(response), 10)]

        class HttpSocket(FakeSocket):
            def recv(self, size):
                self.handshaken = True
                return FakeSocket.recv(self, size)

        def connect(address, timeout=None):
            sock = HttpSocket(clock, script)
            sock.settimeout(timeout)
            return sock

        with mock.patch.object(socket, 'create_connection', connect):
            with self.assertRaises(DevToolsError):
                http_json(9222, '/json/list', CALL_S, clock)
            self.assertLessEqual(clock.now, CALL_S)
            script[:] = [(0.1, response)]
            clock.now = 0.0
            self.assertEqual(http_json(9222, '/json/list', CALL_S, clock), [{'type': 'page'}])

    def http_response(self, chunks):
        clock = FakeClock()
        sock = mock.Mock()
        sock.recv.side_effect = [*chunks, b'']
        with mock.patch.object(socket, 'create_connection', return_value=sock):
            try:
                return http_json(9222, '/json/list', CALL_S, clock)
            finally:
                sock.close.assert_called_once_with()

    def test_http_discovery_rejects_noncanonical_status_and_length(self):
        for status, headers in (
                (b'HTTP/1.1 2000 OK', b'Content-Length: 2'),
                (b'HTTP/1.0 200x OK', b'Content-Length: 2'),
                (b'HTTP/1.1 200 OK', b'Content-Length: 2\r\ncontent-length: 2'),
                (b'HTTP/1.1 200 OK', b'Content-Length: 3\r\nContent-Length: 2'),
                (b'HTTP/1.1 200 OK', b'Content-Length: \xb2'),
                (b'HTTP/1.1 200 OK', b'Content-Length: \x852'),
                (b'HTTP/1.1 200 OK', b'Content-Length: ' + b'9' * 5000),
                (b'HTTP/1.1 200 OK', b'Content-Length: %d' % (MAX_MESSAGE + 1)),
                (b'HTTP/1.1 200 OK', b'X-Other: 2')):
            with self.subTest(status=status, headers=headers[:60]):
                with self.assertRaises(DevToolsError):
                    self.http_response([status + b'\r\n' + headers + b'\r\n\r\n{}'])

    def test_http_discovery_rejects_conflicting_framing_and_invalid_fields(self):
        for headers in (
                b'Transfer-Encoding: chunked\r\nContent-Length: 2',
                b'Content-Length: 2\r\ntRaNsFeR-EnCoDiNg: identity',
                b'Content-Length: 2\r\nTransfer-Encoding:',
                b'Content-Length : 2',
                b'Content-Length\t: 2',
                b'X-Header: value\r\n Content-Length: 2',
                b'X-Header: value\r\n\tContent-Length: 2',
                b'Bad Field: value\r\nContent-Length: 2',
                b'Header without colon\r\nContent-Length: 2',
                b'X-Header: bad\x00value\r\nContent-Length: 2'):
            with self.subTest(headers=headers):
                with self.assertRaises(DevToolsError):
                    self.http_response([b'HTTP/1.1 200 OK\r\n' + headers + b'\r\n\r\n[]'])
        # O cliente aceita nomes de campo HTTP válidos, sem interpretar outros
        # campos que não intervêm no comprimento da resposta.
        self.assertEqual(self.http_response([
            b'HTTP/1.1 200 OK\r\nX-Header: value\r\ncOnTeNt-LeNgTh:\t2 \t\r\n\r\n[]'
        ]), [])

    def test_http_discovery_bounds_header_even_when_delimiter_arrives(self):
        prefix = b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nX-Padding: '
        limit = 65536
        at_limit = prefix + b'x' * (limit - len(prefix))
        for tail in ([b'\r\n\r', b'\n{}'], [b'\r\n\r\n{}']):
            with self.subTest(tail=tail):
                self.assertEqual(self.http_response([at_limit, *tail]), {})
        for extra in (1, 4096):
            with self.subTest(extra=extra):
                with self.assertRaises(DevToolsError):
                    self.http_response([at_limit, b'x' * extra + b'\r\n\r\n{}'])

    def test_http_discovery_valid_status_and_fragmented_body(self):
        for status in (b'HTTP/1.0 200 OK', b'HTTP/1.1 200 OK'):
            for length in (b'0002', b'0' * 5000 + b'2'):
                with self.subTest(status=status, leading_zeros=len(length) - 1):
                    self.assertEqual(
                        self.http_response([status + b'\r\nCo',
                                            b'ntent-Length: ' + length + b'\r\n\r\n{', b'}']),
                        {},
                    )
        with self.assertRaises(DevToolsError):
            self.http_response([b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{'])

    def test_unrelated_events_do_not_extend_the_deadline(self):
        events = [(5.0, frame(json.dumps({'method': 'Evento.x'}).encode('utf-8')))
                  for _ in range(4)]
        tools, _, clock = self.client(events + [(0.1, frame(b'{"id": 1, "result": {}}'))])
        with self.assertRaises(DevToolsError):
            tools.call('Teste.metodo')
        self.assertLessEqual(clock.now, CALL_S)

    def test_aggregate_message_limit_is_checked_before_reading_fragment(self):
        reply = {'id': 1, 'result': {'x': 'y' * 1100}}
        chunks = fragments(reply, 3)
        tools, sock, _ = self.client([(0.0, chunk) for chunk in chunks], max_message=800)
        with self.assertRaises(DevToolsError) as caught:
            tools.call('Teste.metodo')
        self.assertIn('agregado', str(caught.exception))
        # Só o cabeçalho do terceiro fragmento foi lido: o payload ficou por consumir.
        header = 4 if chunks[2][1] == 126 else 2
        self.assertEqual(tools.buffer, chunks[2][header:])
        tools, _, _ = self.client([(0.0, chunk) for chunk in fragments(reply, 3)],
                                  max_message=2000)
        self.assertEqual(tools.call('Teste.metodo'), reply['result'])

    def test_slow_handshake_is_bounded_and_socket_closed(self):
        clock = FakeClock()
        sock = FakeSocket(clock, [], handshake_delay=CALL_S + 5)
        with self.assertRaises(DevToolsError):
            DevTools.over(sock, clock=clock)
        self.assertTrue(sock.closed)
        self.assertLessEqual(clock.now, CALL_S)

    def test_refused_handshake_closes_socket(self):
        clock = FakeClock()
        sock = FakeSocket(clock, [], status='403')
        with self.assertRaises(DevToolsError):
            DevTools.over(sock, clock=clock)
        self.assertTrue(sock.closed)

    def test_settle_requires_explicit_success(self):
        self.assertEqual(require_settled({'settled': True, 'frames': 12}), 12)
        # Prazo esgotado com movimento contínuo, ou o formato antigo (só frames).
        for result in ({'settled': False, 'frames': 180}, 180, None, {'frames': 3}):
            with self.subTest(result=result):
                with self.assertRaises(DevToolsError):
                    require_settled(result)


class FakeTools:
    """Página DevTools simulada para `Browser.open`, sem browser."""

    def __init__(self, navigate, frames, stale_gone=True, frame_delay=0.05):
        self.navigate, self.frames, self.stale_gone = navigate, list(frames), stale_gone
        self.clock, self.frame_delay = FakeClock(), frame_delay
        self.calls = []

    def call(self, method, deadline=None, **params):
        self.calls.append(method)
        if method == 'Page.navigate':
            return self.navigate(params['url'])
        if method == 'Page.getFrameTree':
            self.clock.now += self.frame_delay
            frame = self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]
            return {'frameTree': {'frame': frame}}
        if params.get('expression') == STALE_CHECK_JS:
            return {'result': {'value': self.stale_gone}}
        return {}

    def evaluate(self, expression, await_promise=False):
        self.calls.append(expression[:24])
        if expression == STALE_CHECK_JS:
            return self.stale_gone
        return True


class NavigationIdentityTests(unittest.TestCase):
    """`Browser.open` nunca aceita o documento anterior como alvo."""

    def open(self, tools, startup_s=STARTUP_S):
        browser = Browser.__new__(Browser)
        browser.page = tools
        return browser.open('pagina.html', 375, startup_s=startup_s)

    def url(self):
        return Path('pagina.html').resolve().as_uri()

    def test_navigate_error_text_is_refused(self):
        # RED da revisão: errorText com o documento anterior ainda em `file:`.
        tools = FakeTools(lambda url: {'frameId': 'F', 'loaderId': 'L2',
                                       'errorText': 'net::ERR_FILE_NOT_FOUND'},
                          [{'loaderId': 'L1', 'url': self.url()}])
        with self.assertRaises(DevToolsError):
            self.open(tools)
        self.assertNotIn('Page.getFrameTree', tools.calls)

    def test_same_url_reopen_waits_for_new_loader(self):
        url = self.url()
        tools = FakeTools(lambda u: {'frameId': 'F', 'loaderId': 'L2'},
                          [{'loaderId': 'L1', 'url': url}])
        with self.assertRaises(DevToolsError):
            self.open(tools, startup_s=0.2)
        tools = FakeTools(lambda u: {'frameId': 'F', 'loaderId': 'L2'},
                          [{'loaderId': 'L1', 'url': url}, {'loaderId': 'L2', 'url': url}])
        self.assertIs(self.open(tools), tools)

    def test_correct_frame_after_navigation_deadline_is_refused(self):
        url = self.url()
        tools = FakeTools(lambda u: {'frameId': 'F', 'loaderId': 'L2'},
                          [{'loaderId': 'L2', 'url': url}], frame_delay=2.0)
        with self.assertRaises(DevToolsError):
            self.open(tools, startup_s=1.0)
        self.assertNotIn('Runtime.evaluate', tools.calls)

    def test_missing_loader_or_stale_document_is_refused(self):
        url = self.url()
        tools = FakeTools(lambda u: {'frameId': 'F'}, [{'loaderId': 'L1', 'url': url}])
        with self.assertRaises(DevToolsError):
            self.open(tools)
        tools = FakeTools(lambda u: {'frameId': 'F', 'loaderId': 'L2'},
                          [{'loaderId': 'L2', 'url': url}], stale_gone=False)
        with self.assertRaises(DevToolsError):
            self.open(tools)


TAB_ORDER = {
    'a1': ['A #conteudo', 'A #registos', 'A #referencias', 'A #comparacao', 'A #inventario',
           'A #limites', 'SUMMARY', 'A #registos'],
    'a2': ['A #conteudo', 'A #referencias', 'A #comparacao', 'A #inventario', 'A #limites',
           'DIV [Tabela de diferenças]', 'A #conteudo'],
    'a2-adaptador': ['A #conteudo', 'A #referencias', 'A #comparacao', 'A #inventario',
                     'A #adaptador', 'A #limites', 'DIV [Tabela de diferenças]', 'A #conteudo'],
    'comparacao': ['A #conteudo', 'A #comparacao', 'A #limites',
                   'DIV [Tabela de comparação de inventários]', 'A #conteudo'],
    'diagnostico': ['A #conteudo', 'A #resumo', 'A #tipos', 'A #documentos', 'A #limites',
                    'DIV [Distribuição por tipo]', 'DIV [Resultados por posição]', 'A #conteudo'],
    'comparacao-vram': ['A #conteudo', 'A #comparacao', 'A #distribuicao-vram', 'A #limites',
                       'DIV [Tabela de comparação de inventários]', 'DIV [Distribuição de VRAM]',
                       'A #conteudo'],
}
REPEATS = 5


def log(kind, **fields):
    print(f'{kind} system={platform.system()} {json.dumps(fields, sort_keys=True, ensure_ascii=False)}',
          flush=True)


class BrowserCleanupTests(unittest.TestCase):
    def test_cooperative_close_waits_before_closing_connection(self):
        browser = Browser.__new__(Browser)
        browser.page = mock.Mock()
        browser.process = mock.Mock()
        browser.process.poll.side_effect = [None, 0]
        events = mock.Mock()
        events.attach_mock(browser.page, 'page')
        events.attach_mock(browser.process, 'process')
        browser.close()
        self.assertEqual(events.mock_calls, [
            mock.call.process.poll(),
            mock.call.page.call('Browser.close', deadline=mock.ANY),
            mock.call.process.wait(timeout=CLOSE_S),
            mock.call.page.close(),
            mock.call.process.poll(),
        ])

    def test_close_falls_back_to_terminate_and_kill(self):
        browser = Browser.__new__(Browser)
        browser.page = mock.Mock()
        browser.process = mock.Mock()
        browser.process.poll.return_value = None
        browser.page.call.side_effect = DevToolsError('ligação fechada')
        browser.process.wait.side_effect = [
            subprocess.TimeoutExpired('browser', CLOSE_S),
            subprocess.TimeoutExpired('browser', 10),
            0,
        ]
        browser.close()
        browser.page.close.assert_called_once_with()
        browser.process.terminate.assert_called_once_with()
        browser.process.kill.assert_called_once_with()
        self.assertEqual(browser.process.wait.call_args_list, [
            mock.call(timeout=CLOSE_S), mock.call(timeout=10), mock.call(timeout=10),
        ])

    def test_profile_cleanup_retries_transient_error(self):
        original = tempfile.TemporaryDirectory.cleanup
        folder = BrowserDirectory()
        path = Path(folder.name)
        try:
            with mock.patch.object(tempfile.TemporaryDirectory, 'cleanup',
                                   side_effect=[OSError(errno.ENOTEMPTY, 'ocupado'), None]) as clean:
                with mock.patch.object(time, 'sleep') as sleep:
                    folder.cleanup()
                self.assertEqual(clean.call_count, 2)
                sleep.assert_called_once()
        finally:
            original(folder)
        self.assertFalse(path.exists())

    def test_profile_cleanup_persistent_and_unexpected_errors_propagate(self):
        folder = BrowserDirectory()
        try:
            error = OSError(errno.ENOTEMPTY, 'ocupado')
            with mock.patch.object(tempfile.TemporaryDirectory, 'cleanup', side_effect=error):
                with mock.patch.object(time, 'monotonic', side_effect=[0, CLEANUP_S]):
                    with self.assertRaises(OSError) as caught:
                        folder.cleanup()
                self.assertIs(caught.exception, error)
            error = OSError(errno.EIO, 'erro de disco')
            with mock.patch.object(tempfile.TemporaryDirectory, 'cleanup', side_effect=error):
                with self.assertRaises(OSError) as caught:
                    folder.cleanup()
                self.assertIs(caught.exception, error)
        finally:
            folder.cleanup()


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = BrowserDirectory(prefix='biolab-kbd-')
        cls.addClassCleanup(cls.directory.cleanup)
        cls.pages = pages(cls.directory.name)
        cls.browser = Browser(cls.directory.name)
        cls.addClassCleanup(cls.browser.close)
        log('KEYBOARD_BROWSER', browser=cls.browser.version(), python=platform.python_version(),
            pages={name: hashlib.sha256(path.read_bytes()).hexdigest()
                   for name, path in cls.pages.items()})

    def tabs(self, tools, count, shift=False):
        sequence = []
        for _ in range(count):
            tools.press('Tab', shift=shift)
            sequence.append(tools.focus())
        return sequence

    def test_a2_reader_reflows_verified_manifests_and_queue(self):
        folder = Path(self.directory.name)
        package, page = folder / 'with-queue.zip', folder / 'reader.html'
        before, after = (str(FIXTURES / f'queue-{name}-v1.json') for name in ('before', 'reopened'))
        package.write_bytes(generate('scripts.metadata_report', '--format', 'zip',
                                     '--previous-queue', before, '--queue', after,
                                     payload=report_envelope()))
        page.write_bytes(generate('scripts.a2_view', 'zip', str(package),
                                  '--before', before, '--after', after, '--synthetic'))
        for width in (320, 375, 768, 1280):
            with self.subTest(width=width):
                tools = self.browser.open(page, width)
                self.assertTrue(tools.evaluate(
                    "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
                    " && Array.from(document.querySelectorAll('table,td,th,pre')).every("
                    "e => e.scrollWidth <= e.clientWidth + 1)"))
                self.assertEqual(tools.evaluate(
                    "Array.from(document.querySelectorAll('.readable table'),"
                    "t => [t.tHead.rows[0].cells.length, t.tBodies[0].rows.length])"),
                    [[4, 4], [7, 6], [5, 6]])
                self.assertEqual(self.tabs(tools, 7)[-1], 'A #reabertura')
                tools.press('Enter')
                self.assertEqual(tools.focus(), 'SECTION#reabertura [Reabertura da fila]')
                self.assertEqual(tools.evaluate(
                    "document.querySelector('#reabertura article').className"), 'consistent')
                self.assertEqual(self.tabs(tools, 1), ['A #conteudo'])
                tools.press('Enter')
                self.assertEqual(tools.focus(), 'MAIN#conteudo')

    def test_queue_recovery_presents_saved_descriptions_and_no_actions(self):
        page = Path(self.directory.name) / 'recovery-local.html'
        page.write_bytes(generate(
            'scripts.queue_recovery', '--before', str(FIXTURES / 'queue-before-v1.json'),
            '--after', str(FIXTURES / 'queue-reopened-v1.json'), '--format', 'html', '--synthetic'))
        for width in (320, 375, 768, 1280):
            with self.subTest(width=width):
                tools = self.browser.open(page, width)
                self.assertEqual(tools.evaluate(
                    "document.querySelectorAll('script,form,button,a,input').length"), 0)
                self.assertEqual(tools.evaluate(
                    "Array.from(document.querySelector('table').rows,"
                    "r => Array.from(r.querySelectorAll('td'), c => Number(c.textContent)))"),
                    [[], [2, 2, 2], [2, 0, 0], [1, 1, 1], [1, 1, 1], [2, 2, 2],
                     [1, 3, 3], [9, 9, 9]])
                self.assertEqual(self.tabs(tools, 1), ['SUMMARY'])
                tools.press(' ')
                self.assertTrue(tools.evaluate("document.querySelector('details').open"))
                self.assertTrue(tools.evaluate(
                    "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
                    " && Array.from(document.querySelectorAll('table,td,th,details')).every("
                    "e => e.scrollWidth <= e.clientWidth + 1)"))
                tools.press('Enter')
                self.assertFalse(tools.evaluate("document.querySelector('details').open"))
                self.assertEqual(tools.focus(), 'SUMMARY')

    def test_catalog_reflows_and_navigates_without_losing_values(self):
        page = Path(self.directory.name) / 'catalog-local.html'
        page.write_bytes(generate(
            'scripts.catalog_changes', '--catalog', str(FIXTURES / 'adapter-catalog-v1.json'),
            '--previous', str(FIXTURES / 'catalog-observation-1.json'), '--previous-kind', 'process',
            '--current', str(FIXTURES / 'catalog-observation-2.json'), '--current-kind', 'process',
            '--format', 'html', '--synthetic'))
        fits = """document.documentElement.scrollWidth <= document.documentElement.clientWidth &&
            Array.from(document.querySelectorAll('table,td,pre,section')).every(
                e => e.scrollWidth <= e.clientWidth + 1)"""
        for width in (320, 375, 768, 1280):
            with self.subTest(width=width):
                tools = self.browser.open(page, width)
                self.assertTrue(tools.evaluate(fits))
                self.assertEqual(tools.evaluate(
                    "Array.from(document.querySelectorAll('table'), t => "
                    "[t.tHead.rows[0].cells.length, t.tBodies[0].rows.length])"), [[7, 5]] * 3)
                self.assertEqual(tools.evaluate(
                    "Array.from(document.querySelector('table').rows[3].querySelectorAll('bdi'), "
                    "e => e.textContent)"), ['2', '3', '1', '+1', '-1', '-2'])
                self.assertEqual(self.tabs(tools, 2), ['SUMMARY', 'A #item-1'])
                tools.press('Enter')
                self.assertEqual(tools.focus(), 'SECTION#item-1')
                self.assertEqual(self.tabs(tools, 1), ['SUMMARY'])
                tools.press(' ')
                self.assertTrue(tools.evaluate("document.querySelector('#item-1 details').open"))
                self.assertTrue(tools.evaluate(fits))
                tools.press('Enter')
                self.assertFalse(tools.evaluate("document.querySelector('#item-1 details').open"))
                self.assertEqual(self.tabs(tools, 1), ['A #inicio'])
                self.assertEqual(self.tabs(tools, 1, shift=True), ['SUMMARY'])
                self.assertEqual(self.tabs(tools, 1), ['A #inicio'])
                tools.press('Enter')
                self.assertEqual(tools.focus(), 'MAIN#inicio')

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
                            ('comparacao', 'DIV [Tabela de comparação de inventários]'),
                            ('diagnostico', 'DIV [Distribuição por tipo]'),
                            ('comparacao-vram', 'DIV [Tabela de comparação de inventários]')]:
            with self.subTest(page=name):
                tools = self.browser.open(self.pages[name], 1280)
                self.assertEqual(self.tabs(tools, 1), ['A #conteudo'])
                tools.press('Enter')
                self.assertEqual(tools.focus(), 'MAIN#conteudo')
                self.assertEqual(tools.evaluate('location.hash'), '#conteudo')
                # O Tab seguinte continua a partir do conteúdo principal, sem voltar à navegação.
                self.assertEqual(self.tabs(tools, 1), [after])

        # No painel estreito, o contorno do foco tem de ficar dentro da janela.
        tools = self.browser.open(self.pages['a1'], 320)
        self.assertEqual(self.tabs(tools, 1), ['A #conteudo'])
        tools.press('Enter')
        self.assertEqual(tools.focus(), 'MAIN#conteudo')
        outline = tools.evaluate("""(() => {
            const main = document.activeElement;
            const style = getComputedStyle(main);
            const rect = main.getBoundingClientRect();
            const extension = parseFloat(style.outlineOffset) + parseFloat(style.outlineWidth);
            return {
                width: parseFloat(style.outlineWidth), style: style.outlineStyle,
                left: rect.left - extension, right: rect.right + extension,
                viewport: document.documentElement.clientWidth
            };
        })()""")
        self.assertGreaterEqual(outline['width'], 3)
        self.assertNotEqual(outline['style'], 'none')
        self.assertGreaterEqual(outline['left'], 0)
        self.assertLessEqual(outline['right'], outline['viewport'])

    def test_enter_on_section_link_focuses_section_at_top(self):
        cases = [('a2', 3, 'comparacao'), ('a2-adaptador', 5, 'adaptador'),
                 ('comparacao', 3, 'limites'), ('diagnostico', 3, 'tipos'),
                 ('diagnostico', 4, 'documentos'), ('comparacao-vram', 3, 'distribuicao-vram')]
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

    def test_demo_panel_exposes_computed_accessible_semantics(self):
        generated = subprocess.run(
            [sys.executable, '-m', 'scripts.demo_panel'], cwd=ROOT,
            capture_output=True, timeout=15,
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.assertEqual(generated.stderr, b'')

        page = Path(self.directory.name) / 'painel-acessibilidade.html'
        page.write_bytes(generated.stdout)
        tools = self.browser.open(page, 1280)
        nodes = tools.call('Accessibility.getFullAXTree').get('nodes')
        self.assertIsInstance(nodes, list)
        entries = [
            (node.get('role', {}).get('value', ''),
             node.get('name', {}).get('value', ''))
            for node in nodes if node.get('ignored') is not True
        ]
        roles = {role for role, _ in entries}
        self.assertTrue({
            'RootWebArea', 'banner', 'navigation', 'main', 'contentinfo',
            'region', 'table', 'columnheader', 'rowheader',
        } <= roles)
        self.assertIn(('RootWebArea', 'BioLab Workbench — demonstração local'), entries)
        self.assertIn(('navigation', 'Secções do painel'), entries)
        self.assertEqual(
            {name for role, name in entries if role == 'region'},
            {
                'Exemplos de estados de registo', 'Referências declaradas',
                'Comparação de manifestos fictícios', 'Inventário sintético',
                'Proveniência e limitações',
            },
        )
        self.assertIn(('table', 'Identificadores e digests fictícios'), entries)
        self.assertEqual(
            {name for role, name in entries if role == 'columnheader'},
            {'Identificador', 'SHA-256 declarado'},
        )
        self.assertEqual(
            {name for role, name in entries if role == 'rowheader'},
            {'fixture-1', 'fixture-2'},
        )
        accessible_text = '\n'.join(name for _, name in entries)
        for expected in (
                'Estado: pendente', 'Estado: falhou', 'Estado: cancelado',
                'Incerteza científica: não aplicável à fixture.',
                'Origem: fixtures próprias, sem significado biológico.',
                'RAM (observado): total 8589934592 bytes; disponível 0 bytes',
                'Registo 1: VRAM não suportado; total desconhecido'):
            with self.subTest(text=expected):
                self.assertIn(expected, accessible_text)
        log('PANEL_AX_TREE', browser=self.browser.version(), nodes=len(entries),
            regions=5, result='PASS')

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
                    frames = require_settled(tools.evaluate(SETTLE_JS, await_promise=True))
                    after = tools.evaluate(SCROLL_JS)
                    self.assertIs(after['focused'], True)
                    self.assertGreater(after['scrollLeft'], 0)
                    # Sem transbordo: largura do documento dentro da área útil (exclui a barra vertical).
                    self.assertLessEqual(after['documentWidth'], after['layoutWidth'])
                    log('KEYBOARD_SCROLL', page=name, trial=trial, before=before, after=after,
                        immediate_scroll_left=immediate, settle_frames=frames)

    def test_new_reports_preserve_all_cells_and_no_declared_external_resources(self):
        root = Path(self.directory.name)
        audit = report_audit_view.decode_report((root / 'diagnostico.json').read_bytes())
        self.assertEqual(audit['schema_version'], 5)
        self.assertEqual(tuple(report_audit_view.counts_by_kind(audit)),
                         ('inventory-summary', 'references', 'nvidia-telemetry',
                          'inventory-projection', 'inventory-comparison'))
        self.assertEqual(report_audit_view.counts_by_kind(audit)['inventory-comparison'],
                         {'coherent': 4, 'invalid': 3, 'unreadable': 3})
        self.assertFalse(any(root.glob('private-*.json')))
        group_rows = [[report_audit_view.KIND_LABELS[kind],
                       *[str(counts[state]) for state in report_audit_view.STATES],
                       str(sum(counts.values()))]
                      for kind, counts in report_audit_view.counts_by_kind(audit).items()]
        audit_rows = [[str(row['position']), report_audit_view.KIND_LABELS[row['kind']],
                       report_audit_view.LABELS[row['state']]] for row in audit['items']]
        comparison = json.loads((root / 'comparacao-vram.json').read_bytes())
        inventory_rows = []
        for section, title, labels in hardware_compare.TEXT_SECTIONS:
            for key, label in labels:
                item = comparison['sections'][section][key]
                inventory_rows.append([title, label,
                                       hardware_compare.display_value(key, item['previous']),
                                       hardware_compare.display_value(key, item['current']),
                                       hardware_compare.CHANGE_LABELS[item['state']]])
        distribution_rows = [[str(row['vram_total_bytes']) + ' bytes',
                              str(row['previous']), str(row['current']),
                              hardware_compare.CHANGE_LABELS[row['state']]]
                             for row in comparison['vram_distribution']]
        self.assertEqual(len(audit_rows), 32)
        self.assertEqual(len(inventory_rows), 19)
        self.assertEqual(len(distribution_rows), 512)
        self.assertEqual(sum(row['previous'] for row in comparison['vram_distribution']), 256)
        self.assertEqual(sum(row['current'] for row in comparison['vram_distribution']), 256)
        for name, expected in (('diagnostico', [group_rows, audit_rows]),
                               ('comparacao-vram', [inventory_rows, distribution_rows])):
            for width in (375, 1280):
                with self.subTest(page=name, width=width):
                    started = time.monotonic()
                    tools = self.browser.open(self.pages[name], width)
                    elapsed_ms = round((time.monotonic() - started) * 1000)
                    actual = tools.evaluate("""Array.from(document.querySelectorAll('table'),
                        t => Array.from(t.querySelectorAll('tbody tr'),
                        r => Array.from(r.cells, c => c.textContent.trim())))""")
                    self.assertEqual(actual, expected)
                    self.assertEqual(tools.evaluate("document.querySelectorAll('script, iframe, "
                                                   "object, embed, link, img, form, [src]').length"), 0)
                    self.assertIs(tools.evaluate("""Array.from(document.querySelectorAll('a[href]'))
                        .every(a => a.getAttribute('href').startsWith('#') &&
                        document.getElementById(a.getAttribute('href').slice(1)) !== null)"""), True)
                    self.assertIs(tools.evaluate("""document.documentElement.scrollWidth <=
                        document.documentElement.clientWidth"""), True)
                    self.assertNotIn('private-', tools.evaluate('document.body.textContent'))
                    log('DIAGNOSTIC_BROWSER', page=name, width=width,
                        rows=[len(rows) for rows in actual], navigation_ready_ms=elapsed_ms)

    def test_new_reports_both_table_regions_scroll_after_keyboard_focus(self):
        # Usar o seletor da região específica em vez de medir sempre a primeira.
        original = "document.querySelector('[tabindex=\"0\"]')"
        for name, positions in (('diagnostico', (6, 7)), ('comparacao-vram', (5, 6))):
            for region, position in enumerate(positions):
                with self.subTest(page=name, region=region):
                    selector = f'document.querySelectorAll(\'[tabindex="0"]\')[{region}]'
                    scroll = SCROLL_JS.replace(original, selector)
                    settle = SETTLE_JS.replace(original, selector)
                    self.assertNotEqual(scroll, SCROLL_JS)
                    self.assertNotEqual(settle, SETTLE_JS)
                    tools = self.browser.open(self.pages[name], 375)
                    before = tools.evaluate(scroll)
                    self.assertEqual(before['scrollLeft'], 0)
                    self.assertGreater(before['scrollWidth'], before['clientWidth'])
                    self.assertEqual(self.tabs(tools, position)[-1], TAB_ORDER[name][position - 1])
                    self.assertIs(tools.evaluate(scroll)['focused'], True)
                    for _ in range(5):
                        tools.press('ArrowRight')
                    frames = require_settled(tools.evaluate(settle, await_promise=True))
                    after = tools.evaluate(scroll)
                    self.assertIs(after['focused'], True)
                    self.assertGreater(after['scrollLeft'], 0)
                    self.assertLessEqual(after['documentWidth'], after['layoutWidth'])
                    log('DIAGNOSTIC_SCROLL', page=name, region=region, before=before,
                        after=after, settle_frames=frames)

    def test_tenth_still_frame_after_deadline_is_not_settled(self):
        # Página parada, mas o 10.º frame igual só chega depois do prazo de 300 ms
        # (bloqueio de 400 ms antes dele). O prazo é verificado primeiro.
        tools = self.browser.open(self.pages['a2'], 375)
        tools.evaluate("""(() => {
          const original = requestAnimationFrame.bind(window);
          let count = 0;
          window.requestAnimationFrame = callback => original(time => {
            count += 1;
            if (count === 10) { const end = performance.now() + 400;
                                while (performance.now() < end) {} }
            callback(time);
          });
          return true;
        })()""")
        result = tools.evaluate(SETTLE_TEMPLATE % 300, await_promise=True)
        self.assertEqual(result, {'settled': False, 'frames': 10})
        log('KEYBOARD_SETTLE_LATE', frames=result['frames'])

    def test_continuous_motion_until_deadline_is_not_settled(self):
        # Regressão sintética no mesmo browser: a região move-se em todos os frames,
        # por isso a espera tem de terminar no prazo com `settled: false`.
        path = Path(self.directory.name) / 'movimento.html'
        path.write_text(
            '<!doctype html><meta charset="utf-8"><div tabindex="0" style="width:100px;'
            'overflow-x:scroll"><div style="width:100000px;height:10px"></div></div>'
            '<script>const r=document.querySelector("[tabindex]");'
            'const s=()=>{r.scrollLeft+=1;requestAnimationFrame(s)};'
            'requestAnimationFrame(s);</script>', encoding='utf-8')
        tools = self.browser.open(path, 375)
        result = tools.evaluate(SETTLE_TEMPLATE % 300, await_promise=True)
        self.assertIs(result['settled'], False)
        self.assertGreater(result['frames'], 10)
        with self.assertRaises(DevToolsError):
            require_settled(result)
        log('KEYBOARD_SETTLE_NEGATIVE', frames=result['frames'])


if __name__ == '__main__' and sys.argv[1:] == ['--explorar']:
    with BrowserDirectory(prefix='biolab-kbd-') as directory:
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
