"""Ligações relativas da documentação: destino versionado e âncora existentes (F12.1).

Verifica apenas ficheiros versionados (`git ls-files`) e títulos Markdown;
ligações externas não são consultadas (sem rede). Cobre só o subconjunto
suportado: ligações inline numa linha (parênteses equilibrados, espaços entre ângulos
e título opcional), e âncoras de títulos ATX (`#`) com até três espaços iniciais e um
slug aproximado ao do GitHub. Os sufixos são únicos no documento inteiro.
Não cobre ligações por referência, autolinks, HTML nem títulos Setext. Não é
um renderizador Markdown: reconhece cercas de código por marcador e
comprimento e ignora exemplos em codigo inline na mesma linha.
"""
from pathlib import Path
import posixpath
import re
import subprocess
from string import punctuation
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SPACE = re.compile(r'[ \t]*')
HEADING = re.compile(r' {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$')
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


def inline_code_spans(line):
    # Cada abertura procura o primeiro fecho com o mesmo comprimento.
    runs = list(re.finditer(r'`+', line))
    next_by_width = {}
    closes = [None] * len(runs)
    for index in range(len(runs) - 1, -1, -1):
        width = len(runs[index].group())
        closes[index] = next_by_width.get(width)
        next_by_width[width] = index

    index = 0
    while index < len(runs):
        close = closes[index]
        start = runs[index].start()
        preceding = start - 1
        while preceding >= 0 and line[preceding] == chr(92):
            preceding -= 1
        escaped = (start - 1 - preceding) % 2
        if close is None or escaped:
            index += 1
        else:
            yield start, runs[close].end()
            index = close + 1


def inline_destination(line, opening):
    """Lê destino inline e devolve o ponto onde a ligação acaba."""
    if line[opening:opening + 1] != '(':
        return None
    size = len(line)
    pos = SPACE.match(line, opening + 1).end()
    angle = line[pos:pos + 1] == '<'
    if angle:
        pos += 1
    chars, depth = [], 0
    while pos < size:
        char = line[pos]
        if char == '\\' and pos + 1 < size and line[pos + 1] in punctuation:
            chars.append(line[pos + 1])
            pos += 2
            continue
        if angle:
            if char == '<':
                return None
            if char == '>':
                pos += 1
                break
        else:
            if char.isspace():
                if depth:
                    return None
                break
            if char == '(':
                depth += 1
            elif char == ')':
                if not depth:
                    return ''.join(chars), pos + 1
                depth -= 1
        chars.append(char)
        pos += 1
    else:
        return None

    after = SPACE.match(line, pos).end()
    if line[after:after + 1] == ')':
        return ''.join(chars), after + 1
    if after == pos or after >= size or line[after] not in ('"', "'", '('):
        return None
    opener = line[after]
    closer = ')' if opener == '(' else opener
    pos = after + 1
    while pos < size:
        if line[pos] == '\\' and pos + 1 < size and line[pos + 1] in punctuation:
            pos += 2
            continue
        if line[pos] == closer:
            end = SPACE.match(line, pos + 1).end()
            return (''.join(chars), end + 1) if line[end:end + 1] == ')' else None
        if opener == '(' and line[pos] == '(':
            return None
        pos += 1
    return None


def inline_link_targets(line):
    """Reconhece o destino só quando existe um rótulo fora de código."""
    # O leitor exige o marcador `](` contíguo para um destino inline.
    # Sem ele, não há destino suportado nem spans de código a analisar.
    if '](' not in line:
        return
    spans = iter(inline_code_spans(line))
    span = next(spans, None)
    labels = []
    generation = 0
    image_marker = -1
    index = 0
    while index < len(line):
        while span is not None and span[1] <= index:
            span = next(spans, None)
        if span is not None and span[0] <= index:
            index = span[1]
            continue
        char = line[index]
        if char == '\\':
            # Uma barra escapa o próximo delimitador; pares de barras cancelam-se.
            index += 2
            continue
        if char == '!':
            image_marker = index
        elif char == '[':
            labels.append((generation, image_marker == index - 1 and index > 0))
        elif char == ']' and labels:
            opened, image = labels.pop()
            active = image or opened == generation
            link = inline_destination(line, index + 1) if active else None
            if link is not None:
                target, end = link
                yield target
                # Um link interno invalida todos os rótulos não-imagem já abertos.
                # A geração mantém essa regra sem percorrer a pilha a cada link;
                # imagens continuam elegíveis e novos rótulos nascem na geração atual.
                if not image:
                    generation += 1
                index = end
                continue
        index += 1


def is_external_target(target):
    if SCHEME.match(target):
        return True
    if not target.startswith('//'):
        return False
    try:
        # Uma referência //host/path herda o protocolo. Não é um destino Git.
        authority = urlsplit(target)
        return bool(authority.hostname) and not any(char.isspace() for char in authority.netloc)
    except ValueError:
        # Uma autoridade malformada não deve suprimir o diagnóstico do destino.
        return False


def tracked_directories(tracked):
    """Índice dos diretórios implícitos no conjunto de caminhos versionados."""
    directories = set()
    for path in tracked:
        directory = posixpath.dirname(path)
        while directory not in directories:
            directories.add(directory)
            if not directory:
                break
            directory = posixpath.dirname(directory)
    return directories


def broken_links(source, text, tracked, anchors_of, *, directories=None):
    """Ligações cujo destino não está versionado ou cuja âncora não existe.

    `source` e `tracked` usam caminhos POSIX relativos à raiz. Um diretório é
    válido se contiver algum ficheiro versionado. As âncoras só são lidas de
    ficheiros Markdown versionados, por intermédio de `anchors_of`.
    O índice opcional provém do mesmo conjunto `tracked` para toda a passagem;
    é apenas lexical e não guarda leituras, resolução física nem âncoras.
    """
    if directories is None:
        directories = tracked_directories(tracked)
    broken = []
    for line in outside_fences(text):
        for target in inline_link_targets(line):
            if is_external_target(target):
                continue
            file_part, _, anchor = target.partition('#')
            # Separar os delimitadores antes de descodificar: %23 e %3F podem
            # fazer parte do nome. Normalizar só depois de descodificar o caminho.
            file_part, _, _query = file_part.partition('?')
            anchor = unquote(anchor)
            file_part = unquote(file_part)
            destination = resolve_target(source, file_part)
            # O separador final só é válido quando o destino é uma pasta.
            directory_required = bool(file_part) and file_part.rsplit('/', 1)[-1] in ('', '.', '..')
            if (destination is None or
                    (destination not in directories and
                     (directory_required or destination not in tracked))):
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
        directories = tracked_directories(tracked)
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
            for target in broken_links(relative, text, tracked, anchors_of, directories=directories):
                failures.append(f'{relative}: {target}')
        self.assertEqual(failures, [])

    def test_reuses_directory_index_for_the_whole_gate(self):
        markdown = {'README.md', *(f'docs/guia-{i}.md' for i in range(20))}
        tracked = markdown | {f'docs/assets/file-{i}.txt' for i in range(200)}
        texts = {name: '# Título\n[raiz](../) [pasta](assets/)\n'
                 for name in markdown - {'README.md'}}
        texts['README.md'] = '# Título\n[pasta](docs/)\n'
        # A passagem mantém as verificações de origem e destino e o mesmo
        # conjunto versionado; o índice não tem de ser reconstruído por página.
        with (patch(__name__ + '.tracked_files', return_value=tracked),
              patch(__name__ + '.contained_text', side_effect=lambda _, name: texts[name]) as read,
              patch.object(posixpath, 'dirname', wraps=posixpath.dirname) as dirname):
            self.test_tracked_markdown_links_resolve()
        self.assertEqual(read.call_count, len(markdown))
        self.assertLess(dirname.call_count, len(tracked) + 3 * len(markdown) + 20)

    def test_directory_index_is_lexical_and_rebuilt_on_new_pass(self):
        tracked = {'README.md', 'docs/Árvore/Sub/guia.md'}
        self.assertEqual(tracked_directories(tracked),
                         {'', 'docs', 'docs/Árvore', 'docs/Árvore/Sub'})
        # A grafia dos caminhos versionados continua sensível a maiúsculas,
        # mesmo em Windows. A segunda passagem tem um conjunto diferente.
        text = '[ok](docs/%C3%81rvore/) [case](docs/árvore/) [raiz](./)'
        self.assertEqual(broken_links('README.md', text, tracked, lambda _: set(),
                                      directories=tracked_directories(tracked)),
                         ['docs/árvore/'])
        smaller = {'README.md'}
        self.assertEqual(broken_links('README.md', text, smaller, lambda _: set(),
                                      directories=tracked_directories(smaller)),
                         ['docs/%C3%81rvore/', 'docs/árvore/'])
        self.assertEqual(tracked_directories(set()), set())

    def test_lines_without_inline_destination_skip_inline_code_scan(self):
        cases = (
            ('[referência][r] `código`', []),
            ('[sem ligação] ou [texto] (exemplo)', []),
            ('exemplo com [ sem fecho', []),
            ('`[código](ignorar.md)` [real](outro.md#título)', ['outro.md#título']),
            (r'[rótulo \]](Guia(a).md)', ['Guia(a).md']),
        )
        with patch(__name__ + '.inline_code_spans', wraps=inline_code_spans) as scans:
            for line, expected in cases:
                with self.subTest(line=line):
                    self.assertEqual(list(inline_link_targets(line)), expected)
            self.assertEqual(scans.call_count, 2)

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

    def test_local_links_decode_paths_and_keep_query_out_of_lookup(self):
        text = (
            '# Título\n'
            '[espaço](Guia%20R%C3%A1pido.md?plain=1#t%C3%ADtulo) '
            '[mesma página](?plain=1#título) '
            '[hash no nome](nota%231.md) [interrogação no nome](nota%3F1.md) '
            '[sem segunda descodificação](nota%25231.md) '
            '[âncora em falta](Guia%20R%C3%A1pido.md?plain=1#inexistente) '
            '[caminho absoluto](%2Fdocs/nota%231.md) '
            '[fora da raiz](%2e%2e/%2E%2E/fora.md)'
        )
        tracked = {'docs/exemplo.md', 'docs/Guia Rápido.md', 'docs/nota#1.md',
                   'docs/nota?1.md'}
        self.assertEqual(self.check(text, tracked), [
            'nota%25231.md', 'Guia%20R%C3%A1pido.md?plain=1#inexistente',
            '%2Fdocs/nota%231.md', '%2e%2e/%2E%2E/fora.md',
        ])

    def test_percent_encoded_fragments_use_utf8_and_preserve_plus(self):
        text = '# Parte \u00d4\n[local](#parte-%C3%B4) [outro](outro.md#parte-%c3%b4) '
        text += '[falta](#parte-%C3%B5) [literal](#parte+%C3%B4)'
        self.assertEqual(self.check(text), ['#parte-%C3%B5', '#parte+%C3%B4'])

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

    def test_nested_links_invalidate_only_older_non_image_labels(self):
        cases = (
            ('[outer [inner](inner.md)](outer.md)', ['inner.md']),
            ('[![img [inner](inner.md)](image.png)](outer.md)', ['inner.md', 'image.png']),
            ('[outer ![img](image.png)](outer.md)', ['image.png', 'outer.md']),
            ('[[[link](one.md)](ignored.md) [second](two.md)](ignored2.md)', ['one.md', 'two.md']),
            ('![outer ![inner](i.png)](o.png)', ['i.png', 'o.png']),
            ('[inactive [first](one.md) ![img](a.png) [second](two.md)](no.md)',
             ['one.md', 'a.png', 'two.md']),
        )
        for line, expected in cases:
            with self.subTest(line=line):
                self.assertEqual(list(inline_link_targets(line)), expected)

    def test_long_nested_line_preserves_each_internal_link(self):
        # Os rótulos exteriores não passam a ser ligações; cada destino interno
        # permanece no resultado, incluindo repetições, após invalidar os anteriores.
        count = 3000
        line = '[' * count + '[link](outro.md)' * count + ']' * count
        self.assertEqual(list(inline_link_targets(line)), ['outro.md'] * count)

    def test_literal_closing_brackets_are_not_links(self):
        text = '\n'.join((
            'Sem rótulo ](ignorar-1.md)',
            r'\[Rótulo literal](ignorar-2.md)',
            r'[Rótulo\](ignorar-3.md)',
            '[Rótulo fechado] e texto ](ignorar-4.md)',
            '`[` Exemplo ](ignorar-5.md)',
            '[`opção`](em-falta-1.md)',
            r'[Rótulo \] com texto](em-falta-2.md)',
            r'\\[Rótulo](em-falta-3.md)',
            '[Guia](outro.md)',
            '[![Imagem](em-falta-4.png)](em-falta-5.md)',
        ))
        self.assertEqual(self.check(text), [
            'em-falta-1.md', 'em-falta-2.md', 'em-falta-3.md',
            'em-falta-4.png', 'em-falta-5.md',
        ])

    def test_inline_destinations_preserve_spaces_parentheses_and_titles(self):
        text = '\n'.join((
            '# Título',
            '[ângulo](<Guia Rápido.md?plain=1#t%C3%ADtulo> "Título (de leitura)")',
            '[parênteses](Guia(a(b)).md#título)',
            r'[escape](Guia\(A\).md)',
            '[em falta](<Guia que falta.md> "texto )")',
            '[com âncora em falta](Guia(a(b)).md#outra)',
            '[malformado](Guia(a(b).md)',
            '[vazio](<> "rótulo")',
            '[externo](https://example.com/a(b) "Título")',
        ))
        tracked = {'docs/exemplo.md', 'docs/Guia Rápido.md', 'docs/Guia(a(b)).md',
                   'docs/Guia(A).md'}
        self.assertEqual(self.check(text, tracked), ['Guia que falta.md', 'Guia(a(b)).md#outra'])

    def test_external_authorities_do_not_turn_into_local_paths(self):
        text = '\n'.join((
            '[externo](//example.com/docs)',
            '[externo com porta](//example.com:8443/docs?x=1#secao)',
            '[externo explícito](https://example.com/docs)',
            '[sem autoridade](///docs/outro.md)',
            '[autoridade inválida](//[exemplo/docs)',
            '[absoluto local](/docs/outro.md)',
            '[separadores codificados](%2F%2Fexample.com/docs)',
        ))
        self.assertEqual(self.check(text), [
            '///docs/outro.md', '//[exemplo/docs', '/docs/outro.md',
            '%2F%2Fexample.com/docs',
        ])

    def test_trailing_directory_marker_requires_a_tracked_directory(self):
        text = '\n'.join((
            '[ficheiro](outro.md)',
            '[pasta](guias/)',
            '[raiz](../)',
            '[pasta codificada](guias%2F)',
            '[ficheiro como pasta](outro.md/)',
            '[ficheiro com marcador de pasta](outro.md/.)',
            '[ficheiro com barra codificada](outro.md%2F)',
        ))
        tracked = {'docs/exemplo.md', 'docs/outro.md', 'docs/guias/intro.md'}
        self.assertEqual(self.check(text, tracked), [
            'outro.md/', 'outro.md/.', 'outro.md%2F',
        ])

    def test_examples_inside_inline_code_are_not_links(self):
        text = (
            'Exemplo: `[código](inexistente.md)` [real](falta.md)\n'
            'Dois: ``exemplo ` [código](inexistente-2.md)``\n'
            'Sem fecho: ` [real](falta-2.md)\n'
            '[usar `v1`](outro.md) [real](falta-3.md)'
        )
        self.assertEqual(self.check(text), ['falta.md', 'falta-2.md', 'falta-3.md'])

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

    def assert_symlink_refused(self, relative, symlink_path):
        original_is_symlink = Path.is_symlink
        resolved_symlink_path = symlink_path.resolve()

        def is_symlink(path):
            return (path.resolve() == resolved_symlink_path
                    or original_is_symlink(path))

        with patch.object(Path, 'is_symlink', is_symlink):
            self.assertIsNone(contained_text(self.root, relative))

    def test_regular_file_inside_root_is_read(self):
        self.assertEqual(contained_text(self.root, 'docs/normal.md'), '# Dentro')
        self.assertIsNone(contained_text(self.root, 'docs/inexistente.md'))
        self.assertIsNone(contained_text(self.root, 'docs'))

    def test_file_symlink_outside_root_is_refused(self):
        link = self.root / 'docs' / 'ligado.md'
        link.write_text('# destino externo', encoding='utf-8')
        self.assert_symlink_refused('docs/ligado.md', link)

    def test_file_symlink_inside_root_is_also_refused(self):
        link = self.root / 'docs' / 'interno.md'
        link.write_text('# destino interno', encoding='utf-8')
        self.assert_symlink_refused('docs/interno.md', link)

    def test_intermediate_directory_symlink_is_refused(self):
        link = self.root / 'atalho'
        link.mkdir()
        (link / 'segredo.md').write_text('# destino externo', encoding='utf-8')
        self.assert_symlink_refused('atalho/segredo.md', link)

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
