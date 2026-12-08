"""Prova A1: ZIP do processo real, integridade e abertura local num browser."""
import hashlib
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


if __name__ == '__main__':
    unittest.main()
