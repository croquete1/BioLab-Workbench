"""Valida a estrutura do roadmap e a ancestralidade Git das evidências."""
import argparse
from html import unescape
from html.entities import html5
import os
from pathlib import Path
import re
import subprocess
from string import punctuation
from unicodedata import category

RAW_HTML = re.compile(r'<(?:/?[A-Za-z][A-Za-z0-9-]*(?=[ \t>]|/>|$)|[!?])')
MARKER = re.compile(r'\bEvidência\s*:')
PHASE = re.compile(r'^## (F\d{2}) — (.*)$')
CRITERION = re.compile(r'^- \[([ x])\] (F\d{2}\.\d+) (.*)$')
# Detetar também variantes que o Markdown pode apresentar como tarefas,
# mas que não pertencem à representação canónica da checklist.
TASK_ROW = re.compile(r'^[ \t]*(?:>[ \t]*)*(?:[-+*]|[0-9]{1,9}[.)])[ \t]+\[[^]\r\n]*\](?=[ \t]|$)')
# Preservar a deteção de critérios explicitamente identificados, mesmo quando
# a sintaxe do checkbox não corresponde a uma tarefa Markdown válida.
MALFORMED_CRITERION = re.compile(r'^- \[.*?\]\s+F\d')
# A referência de fecho termina a linha canónica; texto e marcação posteriores
# não fazem parte do contrato. Não é um renderizador Markdown completo.
EVIDENCE = re.compile(r' Evidência: https://github\.com/croquete1/BioLab-Workbench/commit/([0-9a-f]{40})[ \t]*\Z')


ENTITY = re.compile(r'&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]+);')
# Preenchimentos e marcas sem glifo próprio não abrangidos por Cc/Cf.
BLANK_MARKS = frozenset('\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0')


LITERAL_INLINE = re.compile(
    r'\\[' + re.escape(punctuation) + r']|(?<!`)(?P<ticks>`+)(?!`)'
    r'(?P<code>.*?)(?<!`)(?P=ticks)(?!`)')
DECORATION = str.maketrans('', '', '*_~')


def has_glyph(value):
    for char in value:
        point = ord(char)
        if (not char.isspace() and category(char) not in ('Cc', 'Cf')
                and char not in BLANK_MARKS
                and not (0x180B <= point <= 0x180D or point == 0x180F
                         or 0xFE00 <= point <= 0xFE0F or 0xE0100 <= point <= 0xE01EF)):
            return True
    return False


SPACE = re.compile(r'[ \t]*')


def escaped_at(value, index):
    return (value[index] == '\\' and index + 1 < len(value)
            and value[index + 1] in punctuation)


def inline_link_end(value, opening):
    """Lê destino e título separadamente; devolve o índice após o link."""
    if value[opening:opening + 1] != '(':
        return None
    index = SPACE.match(value, opening + 1).end()
    size = len(value)
    angle = None
    if value[index:index + 1] == '<':
        start = index
        index += 1
        while index < size and value[index] not in '<>':
            index += 2 if escaped_at(value, index) else 1
        if value[index:index + 1] != '>':
            return None
        index += 1
        angle = (start, index)
    else:
        depth = 0
        while index < size:
            char = value[index]
            if escaped_at(value, index):
                index += 2
                continue
            if char in ' \t':
                if depth:
                    return None
                break
            if char == '(':
                depth += 1
            elif char == ')':
                if not depth:
                    return index + 1, angle
                depth -= 1
            index += 1

    after_space = SPACE.match(value, index).end()
    if value[after_space:after_space + 1] == ')':
        return after_space + 1, angle
    if after_space == index or after_space >= size:
        return None
    opener = value[after_space]
    if opener not in ('"', "'", '('):
        return None
    closer = ')' if opener == '(' else opener
    index = after_space + 1
    while index < size:
        if escaped_at(value, index):
            index += 2
            continue
        if value[index] == closer:
            end = SPACE.match(value, index + 1).end()
            return (end + 1, angle) if value[end:end + 1] == ')' else None
        if opener == '(' and value[index] == '(':
            return None
        index += 1
    return None


REFERENCE_LABEL = re.compile(r'\[((?:\\.|[^\[\]\\])*)\]')
REFERENCE_DEFINITION = re.compile(r' {0,3}(\[(?:\\.|[^\[\]\\])+\]):[ \t]*(.+)')


def reference_key(label):
    return ' '.join(label.split()).casefold()


def reference_definition(line):
    match = REFERENCE_DEFINITION.fullmatch(line)
    if match is None:
        return None
    label = reference_key(match[1][1:-1])
    target = '(' + match[2] + ')'
    parsed = inline_link_end(target, 0)
    if not label or parsed is None or parsed[0] != len(target):
        return None
    angle = parsed[1]
    if angle is not None:
        angle = tuple(offset + match.start(2) - 1 for offset in angle)
    return label, angle


def inline_label_text(value, references, angles=None):
    """Retém rótulos; exclui destinos e títulos de links reconhecidos."""
    result, labels = [], []
    index = 0
    while index < len(value):
        literal = LITERAL_INLINE.match(value, index)
        if literal is not None:
            code = literal['code']
            # No código, entidades são literais; não as passar à descodificação.
            result.append('x' if code is None or has_glyph(code) else '\u200b')
            index = literal.end()
            continue
        char = value[index]
        if char == '[':
            image = bool(index and value[index - 1] == '!' and result and result[-1] == '!')
            labels.append((len(result), index + 1, image, True))
        elif char == ']' and labels:
            start, label_start, image, active = labels.pop()
            if active:
                parsed = inline_link_end(value, index + 1)
                if parsed is None:
                    trailing = REFERENCE_LABEL.match(value, index + 1)
                    label = trailing[1] if trailing and trailing[1] else value[label_start:index]
                    if reference_key(label) in references:
                        parsed = (trailing.end() if trailing else index + 1, None)
                if parsed is not None:
                    end, angle = parsed
                    if angles is not None and angle is not None:
                        angles.append(angle)
                    if image:
                        del result[start - 1:start + 1]
                    else:
                        del result[start]
                        # Outro link não pode envolver este; imagens podem.
                        labels = [(offset, label_start, is_image, is_image)
                                  for offset, label_start, is_image, _ in labels]
                    index = end
                    continue
        result.append(char)
        index += 1
    return ''.join(result)


def raw_html_outside_links(line, references, definition):
    angles = []
    if definition is not None and definition[1] is not None:
        angles.append(definition[1])
    inline_label_text(line, references, angles)
    # Só excluir o destino angular de links reconhecidos, nunca o rótulo,
    # o título ou o restante texto, onde a proibição de HTML continua ativa.
    return any(not any(start <= match.start() < end for start, end in angles)
               for match in RAW_HTML.finditer(line))

def has_text(value, references):
    """Validação lexical restrita: código, links inline e marcas de ênfase."""
    def decode(match):
        token = match[0]
        if token.startswith('&#'):
            return unescape(token)
        return html5.get(token[1:], token)

    visible = inline_label_text(value, references)
    # Retirar a decoração antes das entidades, para preservar sinais codificados.
    return has_glyph(ENTITY.sub(decode, visible.translate(DECORATION)))


def markdown_lines(text):
    """Aceita apenas quebras de linha Markdown convencionais."""
    # splitlines() também separa caracteres de controlo e separadores Unicode;
    # esses caracteres não podem criar uma fase ou checkbox fictícia.
    if re.search(r'[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]', text):
        raise ValueError('Roadmap contém separadores de linha não admitidos.')
    return text.replace('\r\n', '\n').replace('\r', '\n').split('\n')


def validate(text, verify_evidence=None, *, require_summary=False):
    lines = markdown_lines(text)
    definitions = [reference_definition(line) for line in lines]
    references = {definition[0] for definition in definitions if definition is not None}
    # A checklist é uma estrutura Markdown restrita, não um documento arbitrário.
    # HTML bruto pode transformar linhas da checklist em texto literal (por exemplo, pre).
    # Rejeitar estas construções antes de verificar qualquer referência.
    if any(re.match(r'^[ \t]*(?:`{3,}|~{3,})', line)
           or raw_html_outside_links(line, references, definition) or '-->' in line
           for line, definition in zip(lines, definitions)):
        raise ValueError('Roadmap não admite blocos de código ou HTML bruto.')
    expected_phases = [f'F{i:02}' for i in range(14)]
    phases, criteria, evidence_shas = [], [], []
    phase = None
    for line in lines:
        if line.startswith('## '):
            match = PHASE.fullmatch(line)
            phase = match[1] if match else None
            if match:
                # O fecho ATX não acrescenta conteúdo ao título apresentado.
                title = re.sub(r'(?:^|[ \t])#+[ \t]*\Z', '', match[2])
                if not has_text(title, references):
                    raise ValueError('Fase requer um título não vazio.')
                phases.append(phase)
        match = CRITERION.fullmatch(line)
        if not match:
            if TASK_ROW.match(line) or MALFORMED_CRITERION.match(line):
                raise ValueError('Critério mal formatado.')
            continue
        state, identifier, description = match.groups()
        if not has_text(description, references):
            raise ValueError('Critério requer uma descrição não vazia.')
        if identifier.split('.')[0] != phase:
            raise ValueError('Critério fora da sua fase.')
        markers = MARKER.findall(description)
        if state == 'x':
            evidence = EVIDENCE.search(description)
            if (evidence is None or len(markers) != 1
                    or not has_text(description[:evidence.start()], references)):
                raise ValueError('Critério fechado requer uma referência de evidência final canónica.')
            evidence_shas.append(evidence[1])
        elif markers:
            raise ValueError('Critério aberto não admite marcador de evidência de fecho.')
        criteria.append((state, identifier))
    expected_ids = [f'{phase}.{i}' for phase in expected_phases
                    for i in range(1, 9 if phase == 'F13' else 4)]
    if phases != expected_phases or [item[1] for item in criteria] != expected_ids:
        raise ValueError('Fases ou critérios em falta, duplicados ou fora de ordem.')
    closed = sum(state == 'x' for state, _ in criteria)
    closed_phases = [
        phase for phase in expected_phases
        if all(state == 'x' for state, identifier in criteria
               if identifier.startswith(phase + '.'))
    ]
    # A CLI exige um resumo editorial único, antes da primeira fase.
    # A API estrutural mantém suporte a fixtures sem cabeçalho, mas
    # nunca aceita um resumo presente que contradiga a checklist.
    summaries = [(index, line) for index, line in enumerate(lines)
                 if re.match(r'^[ \t]*Estado desta checklist\b', line)]
    if require_summary or summaries:
        names = ', '.join(closed_phases) or 'nenhuma'
        expected = (f'Estado desta checklist: **{closed}/{len(criteria)} critérios encerrados; '
                    f'{len(closed_phases)}/{len(expected_phases)} fases encerradas ({names})**.')
        first_phase = next(index for index, line in enumerate(lines)
                           if PHASE.fullmatch(line))
        if (len(summaries) != 1 or summaries[0][0] >= first_phase
                or summaries[0][1] != expected):
            raise ValueError('Resumo de progresso divergente da checklist ou fora do cabeçalho.')
    # Só consultar evidências depois de validar a estrutura e todas as referências.
    # Um documento rejeitado pela sua sintaxe não precisa de consultas ao Git.
    if evidence_shas:
        if verify_evidence is None:
            raise ValueError('Verificação da evidência indisponível.')
        for sha in evidence_shas:
            verify_evidence(sha)
    return closed, len(criteria)


def git_evidence_verifier(root, main_ref='refs/remotes/origin/main'):
    # Não herdar variáveis que possam trocar o repositório, objetos, refs ou grafo.
    # GIT_NO_LAZY_FETCH só é reconhecida por Git >= 2.45. Impedir também
    # todos os transportes, inclusive em clones promisor com Git mais antigo.
    # Não consultar credenciais nem iniciar prompts. A configuração e os
    # ficheiros do checkout continuam a exigir confiança local.
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith('GIT_')
           and key.upper() not in ('SSH_ASKPASS', 'SSH_ASKPASS_REQUIRE')}
    env.update(GIT_GRAFT_FILE=os.devnull, GIT_NO_LAZY_FETCH='1',
               GIT_ALLOW_PROTOCOL='', GIT_TERMINAL_PROMPT='0', GIT_ASKPASS='')

    def git(*args):
        try:
            return subprocess.run(
                ['git', '--no-replace-objects', '-c', 'protocol.allow=never',
                 '-c', 'credential.helper=', '-c', 'core.askPass=', '-C', str(root), *args],
                capture_output=True, text=True, encoding='utf-8', timeout=15,
                check=False, env=env,
            )
        except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
            raise ValueError('Não foi possível verificar o histórico Git.') from exc

    # Impedir a descoberta acidental de um repositório pai.
    location = git('rev-parse', '--is-inside-work-tree', '--show-prefix')
    if location.returncode or location.stdout.splitlines() != ['true', '']:
        raise ValueError('A raiz indicada não corresponde à raiz de um checkout Git.')

    # Fixar o SHA da main uma vez; refs de substituição e grafts não influenciam o grafo.
    tip = git('rev-parse', '--verify', '--end-of-options', main_ref + '^{commit}')
    if tip.returncode or not re.fullmatch(r'[0-9a-f]{40}', tip.stdout.strip()):
        raise ValueError('Referência da main indisponível ou inválida.')
    main_sha = tip.stdout.strip()
    verified = set()

    def verify(sha):
        if not re.fullmatch(r'[0-9a-f]{40}', sha):
            raise ValueError('SHA de evidência inválido.')
        # Apenas êxitos nesta instância e com o mesmo tip fixado.
        if sha in verified:
            return
        kind = git('cat-file', '-t', sha)
        if kind.returncode or kind.stdout.strip() != 'commit':
            raise ValueError('Evidência não corresponde a um commit existente.')
        ancestry = git('merge-base', '--is-ancestor', sha, main_sha)
        if ancestry.returncode:
            raise ValueError('Não foi possível comprovar a evidência na main.')
        verified.add(sha)

    return verify


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--main-ref', default='refs/remotes/origin/main',
                        help='Referência Git da main já sincronizada; não faz fetch.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    roadmap = root / 'docs' / 'ROADMAP.md'
    closed, total = validate(
        roadmap.read_text(encoding='utf-8'),
        git_evidence_verifier(root, args.main_ref),
        require_summary=True,
    )
    print(f'Estrutura válida: {closed}/{total} critérios assinalados. '
          'Ancestralidade verificada; mérito da evidência requer revisão.')
