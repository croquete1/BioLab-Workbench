"""Prova A1: ZIP do processo real, integridade e abertura local num browser."""
import hashlib
import json
from html.parser import HTMLParser
from io import BytesIO
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import unittest
from zipfile import ZipFile

from scripts import (demo_panel, hardware_compare, report_audit_compare,
                     report_audit_contract)
from tests.browser_support import BrowserDirectory

ROOT = Path(__file__).resolve().parents[1]
MEMBERS = ['LEIA-ME.txt', 'LICENSE.txt', 'SHA256SUMS', 'painel.html']


def assert_verified(test, root, kind, payload):
    """Exercitar a CLI pública antes da extração de membros fixos."""
    path = root / 'pacote — local.zip'
    path.write_bytes(payload)
    result = subprocess.run(
        [sys.executable, '-m', 'scripts.package_verify', kind, str(path)],
        cwd=ROOT, capture_output=True, timeout=15,
    )
    test.assertEqual(result.returncode, 0, result.stderr)
    test.assertEqual(result.stderr, b'')
    test.assertIn(b'Checksums e membros coerentes', result.stdout)
    test.assertEqual(path.read_bytes(), payload)
    print(f'PACKAGE_VERIFY system={platform.system()} kind={kind} result=PASS '
          f'bytes={len(payload)}', flush=True)


# Chrome/Chromium primeiro, para preservar o browser dos runners do CI. O Edge
# usa o mesmo motor Chromium e as mesmas opções headless; vem pré-instalado no
# Windows, pelo que evita instalar outro browser só para correr a prova local.
CHROMIUM_NAMES = ('google-chrome', 'google-chrome-stable', 'chrome', 'chromium')
EDGE_NAMES = ('msedge', 'microsoft-edge', 'microsoft-edge-stable')
# Em imagens Linux mínimas pode faltar o wrapper de /usr/bin. Procurar só
# executáveis instalados, sem escolher perfis pessoais ou caches por versão.
LINUX_CHROMIUM = (
    'chromium-browser',
    '/opt/google/chrome/chrome',
    '/usr/lib/chromium/chromium',
    '/usr/lib/chromium-browser/chromium-browser',
    '/usr/lib64/chromium-browser/chromium-browser',
)
LINUX_EDGE = ('/opt/microsoft/msedge/msedge',)
WINDOWS_CANDIDATES = (
    ('ProgramFiles', 'Google/Chrome/Application/chrome.exe'),
    ('ProgramFiles(x86)', 'Google/Chrome/Application/chrome.exe'),
    ('LOCALAPPDATA', 'Google/Chrome/Application/chrome.exe'),
    ('ProgramFiles(x86)', 'Microsoft/Edge/Application/msedge.exe'),
    ('ProgramFiles', 'Microsoft/Edge/Application/msedge.exe'),
)


def browser_path(which=shutil.which, environ=os.environ, windows=None,
                 is_file=lambda path: path.is_file(), *, linux=None):
    if windows is None:
        windows = sys.platform == 'win32'
    if linux is None:
        linux = sys.platform == 'linux'
    linux = linux and not windows
    for name in CHROMIUM_NAMES + (LINUX_CHROMIUM if linux else ()):
        found = which(name)
        if found:
            return found
    candidates = WINDOWS_CANDIDATES if windows else ()
    chrome = [item for item in candidates if 'Chrome' in item[1]]
    edge = [item for item in candidates if 'Edge' in item[1]]
    for variable, relative in chrome:
        root = environ.get(variable)
        if root and is_file(Path(root) / relative):
            return str(Path(root) / relative)
    for name in EDGE_NAMES + (LINUX_EDGE if linux else ()):
        found = which(name)
        if found:
            return found
    for variable, relative in edge:
        root = environ.get(variable)
        if root and is_file(Path(root) / relative):
            return str(Path(root) / relative)
    raise RuntimeError('Chrome/Chromium ou Edge preexistente indisponível.')


class BrowserPathTests(unittest.TestCase):
    """Seleção determinística do browser, sem abrir processos."""

    def test_chrome_in_path_wins_over_edge(self):
        found = {'chrome': '/x/chrome', 'msedge': '/x/msedge'}
        self.assertEqual(browser_path(found.get, {}, windows=False), '/x/chrome')

    def test_edge_in_path_used_without_chrome(self):
        found = {'microsoft-edge': '/x/edge'}
        self.assertEqual(browser_path(found.get, {}, windows=False), '/x/edge')

    def test_linux_alias_and_executable_installations_are_platform_specific(self):
        for name in (*LINUX_CHROMIUM, *LINUX_EDGE):
            with self.subTest(name=name):
                executable = name if name.startswith('/') else '/usr/bin/' + name
                available = {name: executable}
                self.assertEqual(browser_path(available.get, {}, False, linux=True), executable)
                for windows, linux in ((False, False), (True, True)):
                    with self.assertRaisesRegex(RuntimeError, 'indisponível'):
                        browser_path(available.get, {}, windows, linux=linux)
                available['chrome'] = '/opt/selected/chrome'
                self.assertEqual(browser_path(available.get, {}, False, linux=True),
                                 '/opt/selected/chrome')

    def test_linux_missing_executable_is_a_failure_even_with_browser_hints(self):
        env = {'CHROME_BIN': '/tmp/chrome', 'BROWSER': 'something',
               'PLAYWRIGHT_BROWSERS_PATH': '/tmp/cache'}
        with self.assertRaisesRegex(RuntimeError, 'indisponível'):
            browser_path(lambda name: None, env, False, lambda path: True, linux=True)

    def test_windows_chrome_install_wins_over_edge_install(self):
        env = {'ProgramFiles': 'C:/PF', 'ProgramFiles(x86)': 'C:/PF86'}
        existing = {Path('C:/PF86/Microsoft/Edge/Application/msedge.exe'),
                    Path('C:/PF/Google/Chrome/Application/chrome.exe')}
        self.assertEqual(
            browser_path(lambda name: None, env, True, existing.__contains__),
            str(Path('C:/PF/Google/Chrome/Application/chrome.exe')))

    def test_windows_edge_install_used_without_chrome(self):
        env = {'ProgramFiles(x86)': 'C:/PF86'}
        existing = {Path('C:/PF86/Microsoft/Edge/Application/msedge.exe')}
        self.assertEqual(
            browser_path(lambda name: None, env, True, existing.__contains__),
            str(Path('C:/PF86/Microsoft/Edge/Application/msedge.exe')))

    def test_windows_paths_ignored_elsewhere(self):
        env = {'ProgramFiles(x86)': 'C:/PF86'}
        with self.assertRaisesRegex(RuntimeError, 'indisponível'):
            browser_path(lambda name: None, env, False, lambda path: True)

    def test_missing_browser_fails_explicitly(self):
        with self.assertRaisesRegex(RuntimeError, 'Edge preexistente indisponível'):
            browser_path(lambda name: None, {}, True, lambda path: False)


class PanelDom(HTMLParser):
    def __init__(self):
        super().__init__()
        self.regions = []
        self.ids = set()
        self.text = []
        self.navigation = None
        self.navigation_buffer = None
        self.row_header_labels = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            self.ids.add(attributes['id'])
        if tag == 'section':
            self.regions.append(attributes)
        if tag == 'th' and attributes.get('scope') == 'row' and 'aria-label' in attributes:
            self.row_header_labels.append(attributes['aria-label'])
        if tag == 'pre' and attributes.get('id') == 'test-navigation-measurements':
            self.navigation_buffer = []

    def handle_endtag(self, tag):
        if tag == 'pre' and self.navigation_buffer is not None:
            self.navigation = json.loads(''.join(self.navigation_buffer))
            self.navigation_buffer = None

    def handle_data(self, data):
        self.text.append(data)
        if self.navigation_buffer is not None:
            self.navigation_buffer.append(data)


# Ativação nativa das ligações em cópia instrumentada, não simulação de leitor
# de ecrã nem de teclado físico. Confirmar destino e foco após cada clique.
NAVIGATION_JS = """
const navigationMeasurements = Array.from(document.querySelectorAll('a[href^="#"]'), link => {
    const target = link.getAttribute('href').slice(1);
    link.click();
    return {target, focus: document.activeElement.id, hash: location.hash};
});
const navigationNode = document.createElement('pre');
navigationNode.id = 'test-navigation-measurements';
// O registo é apenas para o parser de teste; não pode influenciar o reflow.
navigationNode.hidden = true;
navigationNode.textContent = JSON.stringify(navigationMeasurements);
document.body.appendChild(navigationNode);
"""


def assert_navigation(test, dom, targets):
    test.assertEqual(dom.navigation, [
        {'target': target, 'focus': target, 'hash': '#' + target}
        for target in targets
    ])
    print(f'OFFLINE_NAVIGATION system={platform.system()} targets={len(targets)} result=PASS',
          flush=True)


class DemoBrowserTests(unittest.TestCase):
    def test_real_package_extracts_and_opens_in_browser(self):
        generated = subprocess.run(
            [sys.executable, '-m', 'scripts.demo_package'], cwd=ROOT,
            capture_output=True, timeout=15,
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.assertEqual(generated.stderr, b'')
        payload = generated.stdout
        print(f'A1_PACKAGE system={platform.system()} python={platform.python_version()} '
              f'bytes={len(payload)} sha256={hashlib.sha256(payload).hexdigest()}', flush=True)
        with BrowserDirectory(prefix='biolab-demo-') as directory:
            root = Path(directory)
            assert_verified(self, root, 'demo', payload)
            extracted = root / 'extraído'
            extracted.mkdir()
            with ZipFile(BytesIO(payload)) as archive:
                self.assertEqual(archive.namelist(), MEMBERS)
                self.assertIsNone(archive.testzip())
                expected = [
                    hashlib.sha256(archive.read(name)).hexdigest() + '  ' + name
                    for name in MEMBERS if name != 'SHA256SUMS'
                ]
                self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(), expected)
                # O produtor é próprio; mesmo assim só extraímos a lista fixa validada.
                for name in MEMBERS:
                    (extracted / name).write_bytes(archive.read(name))
            page = extracted / 'painel.html'
            # Perfil descartável, URI local explícito e sandbox normal do browser.
            # As opções reduzem atividade de fundo; não são isolamento de rede.
            command = [
                browser_path(), '--headless', '--disable-gpu', '--no-first-run',
                '--no-default-browser-check', '--disable-background-networking',
                '--disable-component-update', '--disable-sync', '--disable-extensions',
                f'--user-data-dir={root / "profile"}', '--dump-dom', page.as_uri(),
            ]
            result = subprocess.run(command, capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            dom = PanelDom()
            dom.feed(result.stdout.decode('utf-8'))
            self.assertEqual(len(dom.regions), 5)
            self.assertEqual({region['id'] for region in dom.regions},
                             {'registos', 'referencias', 'comparacao', 'inventario', 'limites'})
            for region in dom.regions:
                self.assertIn(region['aria-labelledby'], dom.ids)
                self.assertEqual(region['tabindex'], '-1')
            text = ' '.join(dom.text)
            self.assertIn('BioLab Workbench', text)
            self.assertIn('Demonstração', text)
            self.assertIn('fictícios', text)
            self.assertIn('F06.3 permanece aberta', text)
            print(f'A1_BROWSER system={platform.system()} browser={Path(browser_path()).stem} '
                  f'file_uri=PASS regions=5', flush=True)
            source = page.read_text(encoding='utf-8')
            self.assertEqual(source.count('</body>'), 1)
            probe = root / 'prova-navegação.html'
            probe.write_text(source.replace('</body>', '<script>' + NAVIGATION_JS +
                                            '</script></body>'), encoding='utf-8')
            probe_command = command[:-3] + [
                f'--user-data-dir={root / "profile-navigation"}', '--dump-dom', probe.as_uri(),
            ]
            checked = subprocess.run(probe_command, capture_output=True, timeout=45)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            instrumented = PanelDom()
            instrumented.feed(checked.stdout.decode('utf-8'))
            assert_navigation(self, instrumented, [
                'conteudo', 'registos', 'referencias', 'comparacao', 'inventario', 'limites', 'registos',
            ])


# Instrumentação exclusiva de uma cópia de teste. O HTML original permanece
# sem scripts; as medições não alteram a página entregue ao operador.
LAYOUT_PROBE = "<script>" + NAVIGATION_JS + """
const table = document.querySelector('.table-scroll');
table.focus();
const measurements = {
    viewport: document.documentElement.clientWidth,
    documentWidth: document.documentElement.scrollWidth,
    tableWidth: table.clientWidth,
    tableContent: table.scrollWidth,
    focused: document.activeElement === table
};
const node = document.createElement('pre');
node.id = 'test-layout-measurements';
node.textContent = JSON.stringify(measurements);
document.body.appendChild(node);
</script>"""


class ReportDom(PanelDom):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.measurement = None
        self.in_measurement = False
        self.tables = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        self.tags.append(tag)
        if tag == 'table':
            self.tables.append([])
        elif tag == 'tr':
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []
        if tag == 'pre' and dict(attrs).get('id') == 'test-layout-measurements':
            self.in_measurement = True

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(''.join(self.cell).strip())
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.tables[-1].append(self.row)
            self.row = None
        if tag == 'pre':
            self.in_measurement = False

    def handle_data(self, data):
        super().handle_data(data)
        if self.cell is not None:
            self.cell.append(data)
        if self.in_measurement:
            self.measurement = json.loads(data)


class MetadataBrowserTests(unittest.TestCase):
    def open_page(self, page, profile, width):
        command = [
            browser_path(), '--headless', '--disable-gpu', '--no-first-run',
            '--no-default-browser-check', '--disable-background-networking',
            '--disable-component-update', '--disable-sync', '--disable-extensions',
            '--force-device-scale-factor=1', f'--window-size={width},900',
            f'--user-data-dir={profile}', '--dump-dom', page.as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr)
        dom = ReportDom()
        dom.feed(result.stdout.decode('utf-8'))
        return dom

    def assert_report_rows(self, dom, envelope):
        # Comparar a relação identidade/estado/digests, não apenas a presença global.
        labels = {'added': 'Adicionada', 'removed': 'Removida',
                  'changed': 'Alterada', 'unchanged': 'Inalterada'}
        refs = [['Identificador', 'SHA-256 declarado']]
        refs.extend([entry['identifier'], entry['sha256']]
                    for entry in envelope['references']['references'])
        changes = [['Identificador', 'Estado', 'SHA-256 anterior', 'SHA-256 atual']]
        changes.extend([entry['identifier'], labels[entry['state']],
                        entry['previous_sha256'] or 'Ausente no manifesto',
                        entry['current_sha256'] or 'Ausente no manifesto']
                       for entry in envelope['comparison']['entries'])
        self.assertEqual(dom.tables, [refs, changes])

    def test_metadata_report_opens_and_reflows(self):
        fixtures = ROOT / 'tests' / 'fixtures'
        envelope = {
            'schema_version': 1,
            'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory': demo_panel.fixture_inventory(),
        }
        generated = subprocess.run(
            [sys.executable, '-m', 'scripts.metadata_report', '--format', 'html'],
            input=json.dumps(envelope).encode('utf-8'), cwd=ROOT,
            capture_output=True, timeout=15,
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.assertEqual(generated.stderr, b'')
        with BrowserDirectory(prefix='biolab-report-') as directory:
            root = Path(directory)
            page = root / 'relatório.html'
            page.write_bytes(generated.stdout)
            dom = self.open_page(page, root / 'original', 1280)
            self.assertNotIn('script', dom.tags)
            self.assertEqual(dom.tags.count('table'), 2)
            self.assertEqual(dom.tags.count('tr'), 9)
            self.assert_report_rows(dom, envelope)
            self.assertEqual(len(dom.regions), 4)
            self.assertEqual({region['id'] for region in dom.regions},
                             {'referencias', 'comparacao', 'inventario', 'limites'})
            for region in dom.regions:
                self.assertIn(region['aria-labelledby'], dom.ids)
            self.assertEqual(dom.text.count('Ausente no manifesto'), 2)
            for entry in envelope['comparison']['entries']:
                self.assertIn(entry['identifier'], dom.text)
            self.assertIn('Metadados declarados, não verificados.', dom.text)
            self.assertIsNone(dom.measurement)

            source = generated.stdout.decode('utf-8')
            self.assertEqual(source.count('</body>'), 1)
            probe = root / 'prova.html'
            probe.write_text(source.replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')
            for width in (640, 1280):
                with self.subTest(width=width):
                    instrumented = self.open_page(probe, root / f'profile-{width}', width)
                    assert_navigation(self, instrumented, [
                        'conteudo', 'referencias', 'comparacao', 'inventario', 'limites', 'conteudo',
                    ])
                    measured = instrumented.measurement
                    self.assertIsNotNone(measured)
                    # Verificar largura efetiva, não apenas a opção solicitada ao browser.
                    self.assertLessEqual(abs(measured['viewport'] - width), 40)
                    self.assertEqual(measured['documentWidth'], measured['viewport'])
                    self.assertIs(measured['focused'], True)
                    if width == 640:
                        self.assertGreater(measured['tableContent'], measured['tableWidth'])
                    else:
                        self.assertEqual(measured['tableContent'], measured['tableWidth'])
                    print(f'A2_LAYOUT system={platform.system()} {json.dumps(measured, sort_keys=True)}',
                          flush=True)

    def test_audit_comparison_cli_opens_and_reflows(self):
        def audit_report(items):
            states = report_audit_contract.STATES
            return report_audit_contract.validate_report({
                'schema_version': report_audit_contract.version_for_kinds(
                    kind for kind, _state in items),
                'scope': 'explicit_local_documents',
                **dict.fromkeys(report_audit_contract.FLAGS, False),
                'requested': len(items),
                'counts': {state: sum(item_state == state
                                      for _kind, item_state in items)
                           for state in states},
                'items': [{'position': index, 'kind': kind, 'state': state}
                          for index, (kind, state) in enumerate(items, 1)],
            })

        previous = audit_report([
            ('benchmark', 'coherent'), ('inventory-summary', 'invalid'),
        ])
        current = audit_report([
            ('benchmark', 'invalid'), ('inventory-summary', 'coherent'),
            ('workspace-notebook', 'coherent'), ('benchmark', 'unreadable'),
        ])
        comparison = report_audit_compare.compare(previous, current)

        def metric_row(label, metric):
            return [label, str(metric['previous']), str(metric['current']),
                    f"{metric['delta']:+d}"]

        columns = ['Indicador', 'Primeiro', 'Segundo', 'Diferença']
        summary = [metric_row('Documentos', comparison['requested'])]
        summary.extend(metric_row(report_audit_contract.LABELS[state],
                                  comparison['counts'][state])
                       for state in report_audit_contract.STATES)
        details = [metric_row(item['kind'] + ' — ' +
                              report_audit_contract.LABELS[state], item['counts'][state])
                   for item in comparison['kinds']
                   for state in report_audit_contract.STATES]

        with BrowserDirectory(prefix='biolab-audit-compare-') as directory:
            root = Path(directory)
            previous_path = root / 'primeiro.json'
            current_path = root / 'segundo.json'
            previous_path.write_bytes(report_audit_contract.encode_report(previous))
            current_path.write_bytes(report_audit_contract.encode_report(current))
            generated = subprocess.run(
                [sys.executable, '-m', 'scripts.report_audit_compare', 'compare',
                 str(previous_path), str(current_path), '--format', 'html'],
                cwd=ROOT, capture_output=True, timeout=30,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            self.assertEqual(generated.stderr, b'')
            source = generated.stdout.decode('utf-8')
            self.assertNotIn('<script', source.lower())
            page = root / 'comparação.html'
            page.write_bytes(generated.stdout)
            rendered = self.open_page(page, root / 'profile-original', 1280)
            self.assertNotIn('script', rendered.tags)
            self.assertEqual(rendered.tables, [[columns, *summary], [columns, *details]])
            self.assertEqual({region['id']: region.get('aria-labelledby')
                              for region in rendered.regions}, {
                'resumo': 'titulo-resumo',
                'tipos': 'titulo-tipos',
                'limites': 'titulo-limites',
            })
            self.assertTrue({'titulo-resumo', 'titulo-tipos', 'titulo-limites'}
                            .issubset(rendered.ids))
            probe = root / 'comparação-instrumentada.html'
            self.assertEqual(source.count('</body>'), 1)
            probe.write_text(source.replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')

            for width in (480, 1280):
                with self.subTest(width=width):
                    dom = self.open_page(probe, root / f'profile-{width}', width)
                    self.assertEqual(dom.tables, [[columns, *summary], [columns, *details]])
                    self.assertEqual({region['id'] for region in dom.regions},
                                     {'resumo', 'tipos', 'limites'})
                    self.assertTrue(all(region['tabindex'] == '-1'
                                        for region in dom.regions))
                    rendered_text = ' '.join(dom.text)
                    self.assertIn('Contrato v1; fontes v1 / v7.', rendered_text)
                    self.assertIn('Diferença = segundo menos primeiro.', rendered_text)
                    self.assertIn('Autenticidade e conteúdo científico não verificados.',
                                  rendered_text)
                    assert_navigation(self, dom, [
                        'conteudo', 'resumo', 'tipos', 'limites', 'conteudo',
                    ])
                    measured = dom.measurement
                    self.assertIsNotNone(measured)
                    self.assertLessEqual(abs(measured['viewport'] - width), 40)
                    self.assertEqual(measured['documentWidth'], measured['viewport'])
                    self.assertIs(measured['focused'], True)
                    if width == 480:
                        self.assertGreater(measured['tableContent'], measured['tableWidth'])
                    else:
                        self.assertEqual(measured['tableContent'], measured['tableWidth'])
                    print(f'AUDIT_COMPARISON_LAYOUT system={platform.system()} '
                          f'{json.dumps(measured, sort_keys=True)}', flush=True)
            print(f'AUDIT_COMPARISON_BROWSER system={platform.system()} rows={len(details)} '
                  'viewports=480,1280 result=PASS', flush=True)

    def test_metadata_report_with_adapter_opens_navigates_and_reflows(self):
        # Secção opcional da #113: o teste anterior (sem descritor) não a abrange.
        fixtures = ROOT / 'tests' / 'fixtures'
        envelope = {
            'schema_version': 1,
            'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory': demo_panel.fixture_inventory(),
        }
        with BrowserDirectory(prefix='biolab-adapter-') as directory:
            root = Path(directory)
            generated = subprocess.run(
                [sys.executable, '-m', 'scripts.metadata_report', '--format', 'html',
                 '--adapter', str(fixtures / 'adapter-describe-v1.json')],
                input=json.dumps(envelope).encode('utf-8'), cwd=ROOT,
                capture_output=True, timeout=15,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            self.assertEqual(generated.stderr, b'')
            page = root / 'relatório-adaptador.html'
            page.write_bytes(generated.stdout)
            dom = self.open_page(page, root / 'original', 1280)
            self.assertNotIn('script', dom.tags)
            self.assertEqual(dom.tags.count('table'), 3)
            self.assertEqual(dom.tables[2], [
                ['Recurso', 'Valor declarado'],
                ['Threads de CPU', '4 threads'],
                ['RAM', '2048 MiB'],
                ['VRAM por dispositivo', '1024 MiB'],
                ['Disco temporário', '512 MiB'],
                ['Prazo', '600 s'],
            ])
            self.assertEqual({region['id'] for region in dom.regions},
                             {'referencias', 'comparacao', 'inventario', 'adaptador', 'limites'})
            for region in dom.regions:
                self.assertIn(region['aria-labelledby'], dom.ids)
            self.assertIn('Requisitos declarados, não confrontados.', dom.text)
            self.assertIn('CUDA (NVIDIA)', ''.join(dom.text))

            source = generated.stdout.decode('utf-8')
            self.assertEqual(source.count('</body>'), 1)
            probe = root / 'prova.html'
            probe.write_text(source.replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')
            # 640 px é a largura estreita já usada pelo teste anterior: o modo headless
            # no Windows não reduz a janela abaixo de ~480 px (375 px mediu 477).
            for width in (640, 1280):
                with self.subTest(width=width):
                    instrumented = self.open_page(probe, root / f'profile-{width}', width)
                    assert_navigation(self, instrumented, [
                        'conteudo', 'referencias', 'comparacao', 'inventario', 'adaptador',
                        'limites', 'conteudo',
                    ])
                    measured = instrumented.measurement
                    self.assertIsNotNone(measured)
                    self.assertLessEqual(abs(measured['viewport'] - width), 40)
                    # A secção do adaptador não pode provocar transbordo horizontal.
                    self.assertEqual(measured['documentWidth'], measured['viewport'])
                    self.assertIs(measured['focused'], True)
                    if width == 640:
                        self.assertGreater(measured['tableContent'], measured['tableWidth'])
                    print(f'A2_ADAPTER_LAYOUT system={platform.system()} '
                          f'{json.dumps(measured, sort_keys=True)}', flush=True)

    def test_metadata_report_with_queue_navigates_without_exposing_identities(self):
        fixtures = ROOT / 'tests' / 'fixtures'
        envelope = {
            'schema_version': 1,
            'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory': demo_panel.fixture_inventory(),
        }
        queue = {'schema_version': 1, 'format_valid': True,
                 'execution_authorized': False, 'review_verified': False,
                 'counts': {'queued': 1, 'running': 0, 'succeeded': 0,
                            'failed': 1, 'cancelled': 0, 'interrupted': 0},
                 'jobs': [
                     {'id': 1, 'key': 'private-queue-key', 'adapter_id': 'private-adapter',
                      'state': 'queued', 'attempts': 1000},
                     {'id': 2, 'key': 'private-failure-key', 'adapter_id': 'private-adapter',
                      'state': 'failed', 'attempts': 1},
                 ]}
        with BrowserDirectory(prefix='biolab-queue-report-') as directory:
            root = Path(directory)
            snapshot = root / 'fila.json'
            snapshot.write_text(json.dumps(queue), encoding='utf-8')
            generated = subprocess.run(
                [sys.executable, '-m', 'scripts.metadata_report', '--format', 'html',
                 '--queue', str(snapshot)], input=json.dumps(envelope).encode('utf-8'),
                cwd=ROOT, capture_output=True, timeout=15,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            self.assertEqual(generated.stderr, b'')
            source = generated.stdout.decode('utf-8')
            self.assertNotIn('private-queue-key', source)
            self.assertNotIn('private-failure-key', source)
            self.assertNotIn('private-adapter', source)
            page = root / 'fila.html'
            page.write_bytes(generated.stdout)
            dom = self.open_page(page, root / 'original', 1280)
            self.assertNotIn('script', dom.tags)
            self.assertEqual(dom.tables[2], [
                ['Estado', 'Tarefas'], ['Em fila', '1'], ['Em execução (declarado)', '0'],
                ['Concluídas (declarado)', '0'], ['Falhadas', '1'], ['Canceladas', '0'],
                ['Interrompidas', '0'],
            ])
            self.assertEqual({region['id'] for region in dom.regions},
                             {'referencias', 'comparacao', 'inventario', 'fila', 'limites'})
            self.assertIn('Estados declarados, não observação em tempo real.', dom.text)
            probe = root / 'prova.html'
            probe.write_text(source.replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')
            for width in (640, 1280):
                with self.subTest(width=width):
                    instrumented = self.open_page(probe, root / f'profile-{width}', width)
                    assert_navigation(self, instrumented, [
                        'conteudo', 'referencias', 'comparacao', 'inventario', 'fila',
                        'limites', 'conteudo',
                    ])
                    measured = instrumented.measurement
                    self.assertIsNotNone(measured)
                    self.assertLessEqual(abs(measured['viewport'] - width), 40)
                    self.assertEqual(measured['documentWidth'], measured['viewport'])
                    self.assertIs(measured['focused'], True)

    def test_queue_comparison_browser_cells_match_json_projection(self):
        from scripts import queue_summary

        fixtures = ROOT / 'tests' / 'fixtures'
        envelope = {
            'schema_version': 1,
            'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory': demo_panel.fixture_inventory(),
        }

        def snapshot(states):
            counts = dict.fromkeys(queue_summary.STATES, 0)
            jobs = []
            for i, state in enumerate(states, 1):
                counts[state] += 1
                jobs.append({'id': i, 'key': f'private-comparison-{i}',
                             'adapter_id': 'private-adapter', 'state': state, 'attempts': 1})
            return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
                    'counts': counts, 'execution_authorized': False, 'review_verified': False}

        states = queue_summary.STATES
        # Uma entrada por par (36), incluindo estados iguais.
        previous = snapshot([a for a in states for _ in states])
        current = snapshot([b for _ in states for b in states])
        current['jobs'][0]['key'] = 'private-conflict'
        # Remover o último registo atual e acrescentar um ID distinto.
        current['jobs'][-1]['id'] += 1
        with BrowserDirectory(prefix='biolab-queue-comparison-') as directory:
            root = Path(directory)
            left, right = root / 'anterior.json', root / 'atual.json'
            left.write_text(json.dumps(previous), encoding='utf-8')
            right.write_text(json.dumps(current), encoding='utf-8')
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--queue', str(right), '--previous-queue', str(left)]
            payload = json.dumps(envelope).encode('utf-8')
            outputs = {}
            for fmt in ('json', 'html'):
                generated = subprocess.run(command + ['--format', fmt], input=payload,
                                           cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(generated.returncode, 0, generated.stderr)
                self.assertEqual(generated.stderr, b'')
                self.assertNotIn(b'private-', generated.stdout)
                outputs[fmt] = generated.stdout
            report = json.loads(outputs['json'])['queue_comparison']
            self.assertEqual(report['matched'], 34)
            self.assertEqual(report['identity_conflicts'], 1)
            page = root / 'comparacao.html'
            page.write_bytes(outputs['html'])
            dom = self.open_page(page, root / 'original', 1280)
            self.assertNotIn('script', dom.tags)
            labels = ['Em fila', 'Em execução (declarado)', 'Concluídas (declarado)',
                      'Falhadas', 'Canceladas', 'Interrompidas']
            expected = [['Anterior / atual', *labels]]
            expected.extend([[label, *[str(report['state_pairs'][a][b]) for b in states]]
                             for a, label in zip(states, labels)])
            self.assertEqual(dom.tables[3], expected)
            expected = [['Estado', 'Só anterior', 'Só atual', 'Conflitos anteriores',
                         'Conflitos atuais']]
            expected.extend([[label, *[str(report[key][state]) for key in
                                       ('only_previous', 'only_current', 'conflicts_previous',
                                        'conflicts_current')]]
                             for state, label in zip(states, labels)])
            self.assertEqual(dom.tables[4], expected)
            self.assertIn('comparacao-fila', {region['id'] for region in dom.regions})
            probe = root / 'prova.html'
            probe.write_text(outputs['html'].decode('utf-8').replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')
            for width in (640, 1280):
                with self.subTest(width=width):
                    instrumented = self.open_page(probe, root / f'profile-{width}', width)
                    assert_navigation(self, instrumented, [
                        'conteudo', 'referencias', 'comparacao', 'inventario', 'fila',
                        'comparacao-fila', 'limites', 'conteudo',
                    ])
                    measured = instrumented.measurement
                    self.assertIsNotNone(measured)
                    self.assertLessEqual(abs(measured['viewport'] - width), 40)
                    self.assertEqual(measured['documentWidth'], measured['viewport'])
                    self.assertIs(measured['focused'], True)

    def test_maximum_package_extracts_and_preserves_every_browser_row(self):
        def records(prefix):
            identifiers = [f'{prefix}-{i:060d}' for i in range(256)]
            return [{'identifier': name, 'sha256': hashlib.sha256(name.encode('ascii')).hexdigest()}
                    for name in identifiers]

        current, previous = records('new'), records('old')
        entries = [
            {'identifier': entry['identifier'], 'state': 'added',
             'previous_sha256': None, 'current_sha256': entry['sha256']}
            for entry in current
        ] + [
            {'identifier': entry['identifier'], 'state': 'removed',
             'previous_sha256': entry['sha256'], 'current_sha256': None}
            for entry in previous
        ]
        fixtures = ROOT / 'tests' / 'fixtures'
        envelope = {
            'schema_version': 1,
            'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory': demo_panel.fixture_inventory(),
        }
        envelope['references'].update(reference_count=256, references=current)
        envelope['comparison'].update(added=256, removed=256, changed=0, unchanged=0, entries=entries)
        payload = json.dumps(envelope).encode('utf-8')
        generated = subprocess.run(
            [sys.executable, '-m', 'scripts.metadata_report', '--format', 'zip'],
            input=payload, cwd=ROOT, capture_output=True, timeout=15,
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.assertEqual(generated.stderr, b'')
        members = ['LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json']
        with BrowserDirectory(prefix='biolab-report-max-') as directory:
            root = Path(directory)
            assert_verified(self, root, 'metadata', generated.stdout)
            extracted = root / 'extraído'
            extracted.mkdir()
            with ZipFile(BytesIO(generated.stdout)) as archive:
                self.assertEqual(archive.namelist(), members)
                self.assertIsNone(archive.testzip())
                expected = [hashlib.sha256(archive.read(name)).hexdigest() + '  ' + name
                            for name in members if name != 'SHA256SUMS']
                self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(), expected)
                for name in members:
                    (extracted / name).write_bytes(archive.read(name))
            report = json.loads((extracted / 'relatorio.json').read_bytes())
            self.assertEqual(report['references'], envelope['references'])
            self.assertEqual(report['comparison'], envelope['comparison'])
            page = extracted / 'relatorio.html'
            dom = self.open_page(page, root / 'original', 640)
            self.assertNotIn('script', dom.tags)
            self.assertEqual(dom.tags.count('tr'), 770)
            self.assertEqual(dom.text.count('Ausente no manifesto'), 512)
            self.assert_report_rows(dom, envelope)
            self.assertEqual(len(dom.regions), 4)
            self.assertIn('Metadados declarados, não verificados.', dom.text)
            source = page.read_text(encoding='utf-8')
            self.assertEqual(source.count('</body>'), 1)
            probe = root / 'prova.html'
            probe.write_text(source.replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')
            instrumented = self.open_page(probe, root / 'probe', 640)
            assert_navigation(self, instrumented, [
                'conteudo', 'referencias', 'comparacao', 'inventario', 'limites', 'conteudo',
            ])
            measurement = instrumented.measurement
            self.assertIsNotNone(measurement)
            self.assertLessEqual(abs(measurement['viewport'] - 640), 40)
            self.assertEqual(measurement['documentWidth'], measurement['viewport'])
            self.assertGreater(measurement['tableContent'], measurement['tableWidth'])
            self.assertIs(measurement['focused'], True)
            print(f'A2_MAX_BROWSER system={platform.system()} rows=768 '
                  f'bytes={len(generated.stdout)} {json.dumps(measurement, sort_keys=True)}',
                  flush=True)

    def test_hardware_comparison_opens_and_preserves_every_field(self):
        previous = demo_panel.fixture_inventory()
        current = demo_panel.fixture_inventory()
        current['memory'].update(status='partial', available_bytes=None)
        current['storage']['available_bytes'] = 0
        current['graphics'] = {'status': 'unavailable', 'devices': []}
        previous['host'] = 'private-fixture-host'
        envelope = {'schema_version': 1, 'previous': previous, 'current': current}
        payload = json.dumps(envelope).encode('utf-8')
        comparison = json.loads(hardware_compare.parse_comparison(payload))
        expected = [['Área', 'Campo', 'Anterior', 'Atual', 'Estado']]
        for section, title, labels in hardware_compare.TEXT_SECTIONS:
            for key, label in labels:
                entry = comparison['sections'][section][key]
                expected.append([
                    title, label,
                    hardware_compare.display_value(key, entry['previous']),
                    hardware_compare.display_value(key, entry['current']),
                    hardware_compare.CHANGE_LABELS[entry['state']],
                ])
        self.assertEqual(len(expected), 20)
        generated = subprocess.run(
            [sys.executable, '-m', 'scripts.hardware_compare', '--format', 'html'],
            cwd=ROOT, input=payload, capture_output=True, timeout=15,
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.assertEqual(generated.stderr, b'')
        self.assertNotIn(b'private-fixture-host', generated.stdout)
        with BrowserDirectory(prefix='biolab-hardware-') as directory:
            root = Path(directory)
            page = root / 'comparação.html'
            page.write_bytes(generated.stdout)
            dom = self.open_page(page, root / 'original', 1280)
            self.assertEqual(dom.tables, [expected])
            self.assertEqual(dom.row_header_labels, [
                row[1] + ' — ' + row[0] for row in expected[1:]
            ])
            self.assertEqual(len(set(dom.row_header_labels)), 19)
            self.assertNotIn('script', dom.tags)
            self.assertEqual({region['id'] for region in dom.regions},
                             {'comparacao', 'limites'})
            for region in dom.regions:
                self.assertIn(region['aria-labelledby'], dom.ids)
            self.assertIn('Observações declaradas, não verificadas.', dom.text)
            source = generated.stdout.decode('utf-8')
            self.assertEqual(source.count('</body>'), 1)
            probe = root / 'prova.html'
            probe.write_text(source.replace('</body>', LAYOUT_PROBE + '</body>'),
                             encoding='utf-8')
            for width in (640, 1280):
                with self.subTest(width=width):
                    rendered = self.open_page(probe, root / f'profile-{width}', width)
                    self.assertEqual(rendered.tables, [expected])
                    self.assertEqual(rendered.row_header_labels, dom.row_header_labels)
                    assert_navigation(self, rendered, [
                        'conteudo', 'comparacao', 'limites', 'conteudo',
                    ])
                    measured = rendered.measurement
                    self.assertIsNotNone(measured)
                    self.assertLessEqual(abs(measured['viewport'] - width), 40)
                    self.assertEqual(measured['documentWidth'], measured['viewport'])
                    self.assertIs(measured['focused'], True)
                    if width == 640:
                        self.assertGreater(measured['tableContent'], measured['tableWidth'])
                    else:
                        self.assertEqual(measured['tableContent'], measured['tableWidth'])
                    print(f'HARDWARE_COMPARISON_BROWSER system={platform.system()} rows=19 '
                          f'{json.dumps(measured, sort_keys=True)}', flush=True)


if __name__ == '__main__':
    unittest.main()
