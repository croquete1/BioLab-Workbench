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
import tempfile
import unittest
from zipfile import ZipFile

from scripts import demo_panel

ROOT = Path(__file__).resolve().parents[1]
MEMBERS = ['LEIA-ME.txt', 'LICENSE.txt', 'SHA256SUMS', 'painel.html']


def browser_path():
    for name in ('google-chrome', 'google-chrome-stable', 'chrome', 'chromium'):
        found = shutil.which(name)
        if found:
            return found
    if sys.platform == 'win32':
        for variable in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            root = os.environ.get(variable)
            if root:
                candidate = Path(root) / 'Google/Chrome/Application/chrome.exe'
                if candidate.is_file():
                    return str(candidate)
    raise RuntimeError('Chrome/Chromium preexistente indisponível.')


class PanelDom(HTMLParser):
    def __init__(self):
        super().__init__()
        self.regions = []
        self.ids = set()
        self.text = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            self.ids.add(attributes['id'])
        if tag == 'section':
            self.regions.append(attributes)

    def handle_data(self, data):
        self.text.append(data)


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
        with tempfile.TemporaryDirectory(prefix='biolab-demo-') as directory:
            root = Path(directory)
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
            text = ' '.join(dom.text)
            self.assertIn('BioLab Workbench', text)
            self.assertIn('Demonstração', text)
            self.assertIn('fictícios', text)
            self.assertIn('F06.3 permanece aberta', text)
            print(f'A1_BROWSER system={platform.system()} file_uri=PASS regions=5', flush=True)


# Instrumentação exclusiva de uma cópia de teste. O HTML original permanece
# sem scripts; as medições não alteram a página entregue ao operador.
LAYOUT_PROBE = """<script>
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

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        self.tags.append(tag)
        if tag == 'pre' and dict(attrs).get('id') == 'test-layout-measurements':
            self.in_measurement = True

    def handle_endtag(self, tag):
        if tag == 'pre':
            self.in_measurement = False

    def handle_data(self, data):
        super().handle_data(data)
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
        with tempfile.TemporaryDirectory(prefix='biolab-report-') as directory:
            root = Path(directory)
            page = root / 'relatório.html'
            page.write_bytes(generated.stdout)
            dom = self.open_page(page, root / 'original', 1280)
            self.assertNotIn('script', dom.tags)
            self.assertEqual(dom.tags.count('table'), 2)
            self.assertEqual(dom.tags.count('tr'), 9)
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
                    measured = self.open_page(probe, root / f'profile-{width}', width).measurement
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


if __name__ == '__main__':
    unittest.main()
