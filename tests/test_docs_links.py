"""Ligações relativas da documentação: destino versionado e âncora existentes (F12.1).

Verifica apenas ficheiros versionados (`git ls-files`) e títulos Markdown;
ligações externas não são consultadas (sem rede). Cobre só o subconjunto
suportado: ligações inline `[texto](destino)` sem espaços nem parênteses no
destino, e âncoras de títulos ATX (`#`) com até três espaços iniciais e um
slug aproximado ao do GitHub. Os sufixos são únicos no documento inteiro.
Não cobre ligações por referência, autolinks, HTML nem títulos Setext. Não é
um renderizador Markdown: reconhece cercas de código por marcador e
comprimento.
"""
from pathlib import Path
import posixpath
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r'\]\(([^)\s]+)\)')
HEADING = re.compile(r' {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*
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
    next_suffix = {}
    result = set()
    for line in outside_fences(text):
        match = HEADING.match(line)
        if match is None:
            continue
        base = slug(match.group(2))
        candidate = base
        count = next_suffix.get(base, 1)
        # Um título literal pode ocupar um sufixo que seria gerado para outro.
        # Reservar cada âncora no documento, não apenas por título original.
        while candidate in result:
            candidate = f'{base}-{count}'
            count += 1
        next_suffix[base] = count
        result.add(candidate)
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
    # A raiz é representada por '' no conjunto de diretórios versionados.
    return '' if joined == '.' else joined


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


def contained_text(root, relative):
    """Texto de um ficheiro regular dentro de `root`, ou None.

    Recusa links simbólicos no próprio ficheiro e em qualquer diretório
    intermédio, e confirma que a resolução física fica dentro da raiz: um
    Markdown versionado como link simbólico não pode levar a ler fora do checkout.
    """
    base = Path(root).resolve()
    path = base
    for part in Path(relative).parts:
        path = path / part
        if path.is_symlink():
            return None
    resolved = path.resolve()
    if resolved != base and base not in resolved.parents:
        return None
    if not resolved.is_file():
        return None
    return resolved.read_text(encoding='utf-8')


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
            # As âncoras vêm só de ficheiros regulares contidos na raiz.
            if relative not in cache:
                text = contained_text(ROOT, relative)
                cache[relative] = set() if text is None else anchors(text)
            return cache[relative]

        failures = []
        for relative in markdown:
            # A mesma restrição aplica-se aos documentos de origem (fail-closed).
            text = contained_text(ROOT, relative)
            if text is None:
                failures.append(f'{relative}: link simbólico ou fora da raiz')
                continue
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

    def test_anchor_suffixes_are_unique_across_distinct_headings(self):
        cases = (
            ('# Parte\n# Parte-1\n# Parte\n# Parte-1',
             {'parte', 'parte-1', 'parte-2', 'parte-1-1'}),
            ('# Parte\n# Parte\n# Parte-1\n# Parte',
             {'parte', 'parte-1', 'parte-1-1', 'parte-2'}),
            ('# Parte-2\n# Parte\n# Parte\n# Parte',
             {'parte', 'parte-1', 'parte-2', 'parte-3'}),
        )
        for headings, expected in cases:
            with self.subTest(headings=headings):
                self.assertEqual(anchors(headings), expected)
                links = ' '.join(f'[ok](#{anchor})' for anchor in sorted(expected))
                self.assertEqual(self.check(headings + '\n' + links + ' [falta](#parte-99)'),
                                 ['#parte-99'])

    def test_atx_indentation_is_bounded_and_fences_remain_excluded(self):
        text = '\n'.join([
            '# Zero', ' ## Um', '  ### Dois', '   #### Três',
            '    # Código', '\t# Tabulação', '  ```',
            '# Oculto', '  ```', '####### Sete',
        ])
        self.assertEqual(anchors(text), {'zero', 'um', 'dois', 'três'})
        self.assertEqual(self.check(text + '\n[ok](#três) [falta](#código)'),
                         ['#código'])

    def test_root_directory_links_are_valid_but_escapes_are_not(self):
        tracked = {'README.md', 'docs/exemplo.md', 'docs/sub/ficheiro.txt'}
        for source, target, escape in (
                ('README.md', './', '../'),
                ('docs/exemplo.md', '../', '../../')):
            with self.subTest(source=source):
                text = f'[raiz]({target}) [fora]({escape}) [absoluto](/)'
                self.assertEqual(broken_links(source, text, tracked, lambda _: set()),
                                 [escape, '/'])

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


class ContainedReadTests(unittest.TestCase):
    """Regressões com ficheiros temporários sintéticos; não leem Markdown real."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='biolab-links-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'raiz'
        self.outside = Path(self.temporary.name) / 'fora'
        (self.root / 'docs').mkdir(parents=True)
        self.outside.mkdir()
        (self.root / 'docs' / 'normal.md').write_text('# Dentro', encoding='utf-8')
        (self.outside / 'segredo.md').write_text('# Fora', encoding='utf-8')

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f'links simbólicos indisponíveis: {error}')

    def test_regular_file_inside_root_is_read(self):
        self.assertEqual(contained_text(self.root, 'docs/normal.md'), '# Dentro')
        self.assertIsNone(contained_text(self.root, 'docs/inexistente.md'))
        self.assertIsNone(contained_text(self.root, 'docs'))

    def test_file_symlink_outside_root_is_refused(self):
        self.symlink(self.root / 'docs' / 'ligado.md', self.outside / 'segredo.md')
        self.assertIsNone(contained_text(self.root, 'docs/ligado.md'))

    def test_file_symlink_inside_root_is_also_refused(self):
        self.symlink(self.root / 'docs' / 'interno.md', self.root / 'docs' / 'normal.md')
        self.assertIsNone(contained_text(self.root, 'docs/interno.md'))

    def test_intermediate_directory_symlink_is_refused(self):
        self.symlink(self.root / 'atalho', self.outside, directory=True)
        self.assertIsNone(contained_text(self.root, 'atalho/segredo.md'))

    def test_windows_junction_to_outside_is_refused(self):
        # Junctions não exigem privilégio no Windows e não são vistas como symlink
        # por is_symlink(): a contenção da resolução física tem de as recusar.
        try:
            import _winapi
        except ImportError:
            self.skipTest('junctions só existem no Windows')
        _winapi.CreateJunction(str(self.outside), str(self.root / 'junction'))
        self.assertIsNone(contained_text(self.root, 'junction/segredo.md'))

    def test_dot_dot_escape_is_refused(self):
        self.assertIsNone(contained_text(self.root, '../fora/segredo.md'))


if __name__ == '__main__':
    unittest.main()
)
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


def contained_text(root, relative):
    """Texto de um ficheiro regular dentro de `root`, ou None.

    Recusa links simbólicos no próprio ficheiro e em qualquer diretório
    intermédio, e confirma que a resolução física fica dentro da raiz: um
    Markdown versionado como link simbólico não pode levar a ler fora do checkout.
    """
    base = Path(root).resolve()
    path = base
    for part in Path(relative).parts:
        path = path / part
        if path.is_symlink():
            return None
    resolved = path.resolve()
    if resolved != base and base not in resolved.parents:
        return None
    if not resolved.is_file():
        return None
    return resolved.read_text(encoding='utf-8')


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
            # As âncoras vêm só de ficheiros regulares contidos na raiz.
            if relative not in cache:
                text = contained_text(ROOT, relative)
                cache[relative] = set() if text is None else anchors(text)
            return cache[relative]

        failures = []
        for relative in markdown:
            # A mesma restrição aplica-se aos documentos de origem (fail-closed).
            text = contained_text(ROOT, relative)
            if text is None:
                failures.append(f'{relative}: link simbólico ou fora da raiz')
                continue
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


class ContainedReadTests(unittest.TestCase):
    """Regressões com ficheiros temporários sintéticos; não leem Markdown real."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='biolab-links-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'raiz'
        self.outside = Path(self.temporary.name) / 'fora'
        (self.root / 'docs').mkdir(parents=True)
        self.outside.mkdir()
        (self.root / 'docs' / 'normal.md').write_text('# Dentro', encoding='utf-8')
        (self.outside / 'segredo.md').write_text('# Fora', encoding='utf-8')

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f'links simbólicos indisponíveis: {error}')

    def test_regular_file_inside_root_is_read(self):
        self.assertEqual(contained_text(self.root, 'docs/normal.md'), '# Dentro')
        self.assertIsNone(contained_text(self.root, 'docs/inexistente.md'))
        self.assertIsNone(contained_text(self.root, 'docs'))

    def test_file_symlink_outside_root_is_refused(self):
        self.symlink(self.root / 'docs' / 'ligado.md', self.outside / 'segredo.md')
        self.assertIsNone(contained_text(self.root, 'docs/ligado.md'))

    def test_file_symlink_inside_root_is_also_refused(self):
        self.symlink(self.root / 'docs' / 'interno.md', self.root / 'docs' / 'normal.md')
        self.assertIsNone(contained_text(self.root, 'docs/interno.md'))

    def test_intermediate_directory_symlink_is_refused(self):
        self.symlink(self.root / 'atalho', self.outside, directory=True)
        self.assertIsNone(contained_text(self.root, 'atalho/segredo.md'))

    def test_windows_junction_to_outside_is_refused(self):
        # Junctions não exigem privilégio no Windows e não são vistas como symlink
        # por is_symlink(): a contenção da resolução física tem de as recusar.
        try:
            import _winapi
        except ImportError:
            self.skipTest('junctions só existem no Windows')
        _winapi.CreateJunction(str(self.outside), str(self.root / 'junction'))
        self.assertIsNone(contained_text(self.root, 'junction/segredo.md'))

    def test_dot_dot_escape_is_refused(self):
        self.assertIsNone(contained_text(self.root, '../fora/segredo.md'))


if __name__ == '__main__':
    unittest.main()
