"""Infraestrutura partilhada das provas Chromium, sem instalar browsers."""
import errno
import os
from pathlib import PurePosixPath
import re
import stat
import sys
import tempfile
import time

CLEANUP_S = 5

# Mesmas restrições de arranque nos percursos de DOM e DevTools. Não dispensam
# a sandbox do navegador nem constituem isolamento de rede do sistema operativo.
LOCAL_BROWSER_FLAGS = (
    '--headless', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-extensions', '--disable-background-networking', '--disable-sync',
    '--disable-component-update', '--disable-domain-reliability', '--disable-breakpad',
    '--disable-quic', '--no-pings', '--host-resolver-rules=MAP * ~NOTFOUND',
    '--proxy-server=http://127.0.0.1:0',
)

DEVTOOLS_FLAGS = (
    *LOCAL_BROWSER_FLAGS,
    '--enable-automation', '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
)
# O lançador Chromium de Debian acrescenta esta opção às recebidas. Repetida sem
# valor não muda o efeito. Todas as outras continuam a exigir uma só ocorrência.
LAUNCHER_REPEATS = frozenset({'no-default-browser-check'})
FORBIDDEN_SWITCHES = frozenset({
    'no-sandbox', 'disable-setuid-sandbox', 'disable-seccomp-filter-sandbox',
    'disable-namespace-sandbox', 'disable-gpu-sandbox', 'disable-web-security',
    'disable-site-isolation-trials', 'allow-file-access-from-files', 'single-process',
    'no-proxy-server', 'proxy-auto-detect', 'proxy-pac-url', 'proxy-bypass-list',
    'ignore-certificate-errors', 'remote-allow-origins',
})


# Alternativa para instalações locais sem wrapper no PATH. Nunca escolher
# automaticamente entre caches pessoais, perfis, versões ou caminhos do cliente.
LINUX_BUNDLES = (
    '/opt/chrome-linux64/chrome',
    '/opt/chrome-for-testing/chrome-linux64/chrome',
    '/opt/google/chrome-for-testing/chrome',
    '/opt/chrome-linux/chrome',
    '/opt/chromium/chromium',
    '/usr/lib64/chromium/chromium',
    '/usr/lib/chromium-browser/chromium',
    '/usr/local/lib/chromium/chromium',
)
_ELF_MACHINES = {'x86_64': 62, 'aarch64': 183}
_ELF_HEADER_BYTES = 64


def _system_owned(info: os.stat_result) -> bool:
    return info.st_uid == 0 and not info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)


def _regular_program(info: os.stat_result) -> bool:
    return (_system_owned(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not info.st_mode & (stat.S_ISUID | stat.S_ISGID)
            and info.st_mode & 0o111 != 0 and info.st_size >= _ELF_HEADER_BYTES)


def _native_elf(header: bytes, machine: int) -> bool:
    # ELF64 little-endian, executável ou PIE. Não atesta o fornecedor do pacote.
    return (len(header) == _ELF_HEADER_BYTES and header[:7] == b'\x7fELF\x02\x01\x01'
            and int.from_bytes(header[16:18], 'little') in (2, 3)
            and int.from_bytes(header[18:20], 'little') == machine
            and int.from_bytes(header[20:24], 'little') == 1
            and int.from_bytes(header[52:54], 'little') == _ELF_HEADER_BYTES
            and int.from_bytes(header[56:58], 'little') > 0)


def verified_linux_bundle(candidate: str) -> bool:
    """Pré-condições adicionais só para o último recurso em caminhos fixos."""
    if sys.platform != 'linux' or candidate not in LINUX_BUNDLES:
        return False
    try:
        machine = _ELF_MACHINES.get(os.uname().machine)
        if machine is None:
            return False
        for parent in reversed(PurePosixPath(candidate).parents):
            info = os.lstat(parent)
            if not stat.S_ISDIR(info.st_mode) or not _system_owned(info):
                return False
        before = os.lstat(candidate)
        if not _regular_program(before):
            return False
        fd = os.open(candidate, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            current = os.fstat(fd)
            if not _regular_program(current) or not os.path.samestat(before, current):
                return False
            header = os.read(fd, _ELF_HEADER_BYTES)
            after = os.lstat(candidate)
            return (_native_elf(header, machine) and _regular_program(after)
                    and os.path.samestat(current, after)
                    and before.st_size == current.st_size == after.st_size)
        finally:
            os.close(fd)
    except OSError:
        return False


def workspace_browser_evidence(host: str, renderer: object, product: object,
                               arguments: object, profile: str) -> str:
    """Conferir as declarações do processo antes de carregar o caderno local."""
    systems = {'win32': r'Win32', 'linux': r'Linux [A-Za-z0-9_]{1,24}', 'darwin': r'MacIntel'}
    if (host not in systems or type(renderer) is not str
            or not re.fullmatch(systems[host], renderer) or type(product) is not str
            or not re.fullmatch(r'(?:Chrome|Chromium|HeadlessChrome|HeadlessShell|Edg|Edge|Microsoft Edge)'
                                r'/[0-9]{1,5}(?:\.[0-9]{1,8}){3}', product)):
        raise RuntimeError('Sistema ou versão do navegador não confirmado.')
    if (type(arguments) is not list or not 1 <= len(arguments) <= 512
            or any(type(arg) is not str or len(arg) > 32768 for arg in arguments)):
        raise RuntimeError('Argumentos do navegador inválidos.')

    def key(arg: str) -> str:
        return arg.partition('=')[0].lstrip('-/').casefold()

    # Não publicar o perfil, a linha de comando nem valores arbitrários do browser.
    required = {key(arg): arg for arg in (*DEVTOOLS_FLAGS, f'--user-data-dir={profile}')}
    seen = set()
    for arg in arguments:
        name = key(arg)
        if name in FORBIDDEN_SWITCHES:
            raise RuntimeError('Opção incompatível com a prova local.')
        if name in required:
            if arg != required[name] or (name in seen and name not in LAUNCHER_REPEATS):
                raise RuntimeError('Opção obrigatória repetida ou divergente.')
            seen.add(name)
    if seen != required.keys():
        raise RuntimeError('Opções de arranque incompletas.')
    return f'WORKSPACE_BROWSER system={host} renderer={renderer} product={product} flags=verified'


class BrowserDirectory(tempfile.TemporaryDirectory):
    """Perfil próprio: esperar de forma limitada por escritas residuais do browser."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        except OSError as cleanup_error:
            if exc_value is None:
                raise
            # A limpeza não deve ocultar a falha que levou à saída do teste.
            # Anotar só o código, sem publicar o caminho do perfil temporário.
            code = cleanup_error.errno
            suffix = f' (errno {code})' if type(code) is int else ''
            exc_value.add_note(f'Falhou também a limpeza do perfil Chromium{suffix}.')
            return False

    def cleanup(self):
        deadline = time.monotonic() + CLEANUP_S
        while True:
            try:
                super().cleanup()
                return
            except OSError as error:
                # A limpeza pode encontrar ficheiros ainda em uso no Windows
                # ou criados durante rmtree no Linux. Não ignorar falhas reais.
                if error.errno not in (errno.ENOTEMPTY, errno.EACCES, errno.EBUSY):
                    raise
                left = deadline - time.monotonic()
                if left <= 0:
                    raise
                time.sleep(min(0.1, left))
