"""Ligações relativas da documentação: destino versionado e âncora existentes (F12.1).

Verifica apenas ficheiros versionados (`git ls-files`) e títulos Markdown;
ligações externas não são consultadas (sem rede). Não é um renderizador
Markdown completo: reconhece cercas de código por marcador e comprimento.
"""
from pathlib import Path
import posixpath
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'\]\(([^)\s]+)\)')
HEADING = re.compile(r'(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$')
OPEN_FENCE = re.compile(r' {0,3}(`{3,}|~{3,})(.*)$')
SCHEME = re.compile(r'[A-Za-z][A-Za-z0-9+.-]*:')


def slug(text):
    """Aproximação das âncoras do GitHub: minúsculas, sem pontuação, espaços em hífen."""
    text = re.sub(r'`([^`]*)`', r'\1', text).strip().lower()
    text = re.sub(r'[^\w\- ]', '', text)
    return text.replace(' ', '-')


def outside_fences(text):
    """Linhas fora de blocos de código delimitados.

    A cerca fecha apenas com o mesmo carácter, comprimento igual ou superior e
    sem texto adicional; uma cerca sem fecho estende-se até ao fim do documento.
    """
    fence = None
    for line in text.splitlines():
        if fence is None:
            match = OPEN_FENCE.match(line)
            # Numa cerca de acentos graves, a informação não pode conter acentos graves.
            if match and not (match.group(1)[0] == '`' and '`' in match.group(2)):
                fence = match.group(1)
                continue
            yield line
        else:
            close = re.fullmatch(r' {0,3}(' + re.escape(fence[0]) + r'{3,})[ \t]*', line)
            if close and len(close.group(1)) >= len(fence):
                fence = None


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


def resolve_target(source, file_part):
    """Caminho relativo à raiz, sem seguir links simbólicos; None se sair da raiz."""
    if not file_part:
        return source
    if file_part.startswith('/'):
        return None
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(source), file_part))
    if joined == '..' or joined.startswith('../'):
        return None
    return joined


def broken_links(source, text, tracked, anchors_of):
    """Ligações cujo destino não está versionado ou cuja âncora não existe.

    `source` e `tracked` usam caminhos POSIX relativos à raiz. Um diretório é
    válido se contiver algum ficheiro versionado. As âncoras só são lidas de
    ficheiros Markdown versionados, por intermédio de `anchors_of`.
    """
    directories = {posixpath.dirname(path) for path in tracked}
    for path in list(directories):
        while path:
            path = posixpath.dirname(path)
            directories.add(path)
    broken = []
    for line in outside_fences(text):
        for target in LINK.findall(line):
            if SCHEME.match(target):
                continue
            file_part, _, anchor = target.partition('#')
            destination = resolve_target(source, file_part)
            if destination is None or (destination not in tracked
                                       and destination not in directories):
                broken.append(target)
            elif anchor and destination.endswith('.md') and (
                    destination not in tracked or anchor not in anchors_of(destination)):
                broken.append(target)
    return broken


def tracked_files():
    output = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, check=True,
                            capture_output=True).stdout
    return {name for name in output.decode('utf-8').split('\0') if name}


class DocumentationLinkTests(unittest.TestCase):
    def test_tracked_markdown_links_resolve(self):
        tracked = tracked_files()
        markdown = sorted(path for path in tracked if path.endswith('.md'))
        self.assertIn('README.md', markdown)
        cache = {}

        def anchors_of(relative):
            path = ROOT / relative
            # Não seguir links simbólicos: as âncoras vêm só de ficheiros regulares da raiz.
            if path.is_symlink() or not path.is_file():
                return set()
            if relative not in cache:
                cache[relative] = anchors(path.read_text(encoding='utf-8'))
            return cache[relative]

        failures = []
        for relative in markdown:
            text = (ROOT / relative).read_text(encoding='utf-8')
            for target in broken_links(relative, text, tracked, anchors_of):
                failures.append(f'{relative}: {target}')
        self.assertEqual(failures, [])

    def test_slug_matches_known_heading_forms(self):
        self.assertEqual(slug('Reporte de incidentes'), 'reporte-de-incidentes')
        self.assertEqual(slug('ADR-001 — Núcleo mínimo ou fork integral (proposta não aprovada)'),
                         'adr-001--núcleo-mínimo-ou-fork-integral-proposta-não-aprovada')
        self.assertEqual(slug('Contrato `v1`: limites'), 'contrato-v1-limites')

    def check(self, text, tracked=frozenset({'docs/exemplo.md', 'docs/outro.md'})):
        return broken_links('docs/exemplo.md', text, set(tracked), lambda _: anchors(text))

    def test_detects_missing_files_and_anchors_but_ignores_external_and_code(self):
        text = '\n'.join([
            '# Título', '## Título',
            '[ok](#título) [dup](#título-1) [externo](https://example.org/x) [outro](outro.md)',
            '[falta](inexistente.md) [âncora](#nada)',
            '```', '[em código](inexistente-2.md)', '```',
        ])
        self.assertEqual(self.check(text), ['inexistente.md', '#nada'])

    def test_fences_close_only_with_same_marker_and_length(self):
        # Quatro acentos graves: uma linha com três não fecha o bloco.
        inside = '\n'.join(['````', '```', '[oculta](falta-1.md)', '````', '[real](falta-2.md)'])
        self.assertEqual(self.check(inside), ['falta-2.md'])
        # Til dentro de acentos graves não fecha; a ligação seguinte ao fecho é verificada.
        mixed = '\n'.join(['```', '~~~', '[oculta](falta-1.md)', '```', '[real](falta-2.md)'])
        self.assertEqual(self.check(mixed), ['falta-2.md'])
        # Fecho com texto adicional não fecha; cerca mais longa fecha.
        trailing = '\n'.join(['~~~', '~~~ texto', '[oculta](falta-1.md)', '~~~~', '[real](f.md)'])
        self.assertEqual(self.check(trailing), ['f.md'])
        # Cerca sem fecho estende-se até ao fim; acentos graves na informação não abrem cerca.
        self.assertEqual(self.check('```\n[oculta](falta.md)'), [])
        self.assertEqual(self.check('``` a`b\n[real](falta.md)'), ['falta.md'])

    def test_destination_must_be_tracked_and_inside_root(self):
        tracked = {'docs/exemplo.md', 'docs/sub/ficheiro.txt'}
        text = '[local](nao-versionado.md) [fora](../../fora.md) [abs](/etc/x) [dir](sub) [ok](sub/ficheiro.txt)'
        # Um ficheiro presente no disco mas não versionado falharia num checkout limpo.
        self.assertTrue((ROOT / 'docs').is_dir())
        self.assertEqual(self.check(text, tracked),
                         ['nao-versionado.md', '../../fora.md', '/etc/x'])


if __name__ == '__main__':
    unittest.main()
