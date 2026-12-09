"""Ligações relativas da documentação: destino e âncora existentes (F12.1).

Verifica apenas ficheiros versionados e títulos Markdown; ligações externas não
são consultadas (sem rede). Não é um renderizador Markdown completo.
"""
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'\]\(([^)\s]+)\)')
HEADING = re.compile(r'(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$')
FENCE = re.compile(r'(```|~~~)')
SCHEME = re.compile(r'[A-Za-z][A-Za-z0-9+.-]*:')


def slug(text):
    """Aproximação das âncoras do GitHub: minúsculas, sem pontuação, espaços em hífen."""
    text = re.sub(r'`([^`]*)`', r'\1', text).strip().lower()
    text = re.sub(r'[^\w\- ]', '', text)
    return text.replace(' ', '-')


def outside_fences(text):
    inside = False
    for line in text.splitlines():
        if FENCE.match(line.lstrip()):
            inside = not inside
            continue
        if not inside:
            yield line


def anchors(text):
    seen = {}
    result = set()
    for line in outside_fences(text):
        match = HEADING.match(line)
        if match is None:
            continue
        base = slug(match.group(2))
        count = seen.get(base, 0)
        seen[base] = count + 1
        result.add(base if count == 0 else f'{base}-{count}')
    return result


def broken_links(path, text, exists, anchors_of):
    """Devolve ligações relativas cujo ficheiro ou âncora não existe."""
    broken = []
    for line in outside_fences(text):
        for target in LINK.findall(line):
            if SCHEME.match(target):
                continue
            file_part, _, anchor = target.partition('#')
            destination = (path.parent / file_part).resolve() if file_part else path
            if not exists(destination):
                broken.append(target)
            elif anchor and destination.suffix == '.md' and anchor not in anchors_of(destination):
                broken.append(target)
    return broken


def tracked_markdown():
    output = subprocess.run(['git', 'ls-files', '-z', '*.md'], cwd=ROOT, check=True,
                            capture_output=True).stdout
    return [ROOT / name for name in output.decode('utf-8').split('\0') if name]


class DocumentationLinkTests(unittest.TestCase):
    def test_tracked_markdown_links_resolve(self):
        files = tracked_markdown()
        self.assertIn(ROOT / 'README.md', files)
        cache = {}

        def anchors_of(path):
            if path not in cache:
                cache[path] = anchors(path.read_text(encoding='utf-8'))
            return cache[path]

        failures = []
        for path in files:
            text = path.read_text(encoding='utf-8')
            for target in broken_links(path, text, Path.exists, anchors_of):
                failures.append(f'{path.relative_to(ROOT).as_posix()}: {target}')
        self.assertEqual(failures, [])

    def test_slug_matches_known_heading_forms(self):
        self.assertEqual(slug('Reporte de incidentes'), 'reporte-de-incidentes')
        self.assertEqual(slug('ADR-001 — Núcleo mínimo ou fork integral (proposta não aprovada)'),
                         'adr-001--núcleo-mínimo-ou-fork-integral-proposta-não-aprovada')
        self.assertEqual(slug('Contrato `v1`: limites'), 'contrato-v1-limites')

    def test_detects_missing_files_and_anchors_but_ignores_external_and_code(self):
        text = '\n'.join([
            '# Título', '## Título',
            '[ok](#título) [dup](#título-1) [externo](https://example.org/x)',
            '[falta](inexistente.md) [âncora](#nada)',
            '```', '[em código](inexistente-2.md)', '```',
        ])
        path = ROOT / 'docs' / 'exemplo.md'

        def exists(destination):
            return destination == path

        self.assertEqual(broken_links(path, text, exists, lambda _: anchors(text)),
                         ['inexistente.md', '#nada'])


if __name__ == '__main__':
    unittest.main()
