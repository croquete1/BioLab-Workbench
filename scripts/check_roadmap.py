"""Valida a estrutura do roadmap e a ancestralidade Git das evidências."""
import argparse
import os
from pathlib import Path
import re
import subprocess
from unicodedata import category

RAW_HTML = re.compile(r'<(?:/?[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|[!?])')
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


FIELD_MARKUP = frozenset('[]<>\x60\\*_~$|')
ENTITY_START = re.compile(r'&(?:#|[A-Za-z][A-Za-z0-9]*;)')
INVISIBLE_FIELD_CHARS = frozenset('\u115f\u1160\u2800\u3164\uffa0')


# Contrato editorial: endereços web/e-mail ficam nas notas, mesmo sem []().
# Não depende do algoritmo de autolinks de um renderizador em particular.
WEB_ADDRESS = re.compile(
    r'(?:\b(?:https?|ftp)://\S+|\bwww\.[\w.-]+|\bmailto:\S+)',
    re.IGNORECASE,
)
EMAIL_DOMAIN = re.compile(r'@[\w-]+(?:\.[\w-]+)+')
EMAIL_LOCAL_FIRST = re.compile(r'[\w.+-]')
EMAIL_LOCAL_EXTRA = frozenset('!#%&/?=^')


def contains_address(value):
    """Detetar os mesmos endereços sem reiniciar a procura do e-mail em cada letra."""
    if WEB_ADDRESS.search(value):
        return True
    # Cada domínio começa numa arroba distinta. Olhar para trás só até à
    # primeira letra/dígito/símbolo inicial admitido ou ao fim da parte local.
    # Os segmentos não se sobrepõem: a própria arroba não é um carácter local.
    # Se existe carácter inicial, o início da sua sequência de caracteres
    # iniciais satisfaz também a antiga condição de lookbehind negativo.
    for match in EMAIL_DOMAIN.finditer(value):
        index = match.start() - 1
        while index >= 0:
            char = value[index]
            if EMAIL_LOCAL_FIRST.fullmatch(char):
                return True
            if char not in EMAIL_LOCAL_EXTRA:
                break
            index -= 1
    return False


def require_plain_field(value, name):
    """Prosa canónica num único campo; não tenta interpretar Markdown."""
    if contains_address(value):
        raise ValueError(f'{name} contém um endereço; coloca-o nas notas fora da checklist.')
    has_word = False
    for index, char in enumerate(value):
        char_category = category(char)
        kind = char_category[0]
        if char in INVISIBLE_FIELD_CHARS:
            raise ValueError(f'{name} contém um carácter de preenchimento invisível.')
        if kind in ('L', 'N'):
            has_word = True
        elif kind == 'M' or char_category == 'Zs':
            continue
        elif kind in ('P', 'S') and char not in FIELD_MARKUP:
            continue
        elif (char == '_' and 0 < index < len(value) - 1
              and (value[index - 1].isalnum() or category(value[index - 1])[0] == 'M')
              and value[index + 1].isalnum()):
            # Um sublinhado entre caracteres de uma palavra é um identificador literal.
            continue
        elif (char == '*' and index > 0 and value[index - 1].isalnum()
              and (index + 1 == len(value) or value[index + 1] in ' .,;:!?)/')):
            # Sufixo literal em nomes de produto, como Mol*.
            continue
        else:
            raise ValueError(f'{name} deve ser texto simples; move a formatação para as notas.')
    if ENTITY_START.search(value):
        raise ValueError(f'{name} deve ser texto simples; escreve os caracteres diretamente.')
    if not has_word:
        raise ValueError(f'{name} deve conter pelo menos uma letra ou um número visível.')


def markdown_lines(text):
    """Aceita apenas quebras de linha Markdown convencionais."""
    # splitlines() também separa caracteres de controlo e separadores Unicode;
    # esses caracteres não podem criar uma fase ou checkbox fictícia.
    if re.search(r'[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]', text):
        raise ValueError('Roadmap contém separadores de linha não admitidos.')
    return text.replace('\r\n', '\n').replace('\r', '\n').split('\n')


def validate(text, verify_evidence=None, *, require_summary=False):
    lines = markdown_lines(text)
    # A checklist é uma estrutura Markdown restrita, não um documento arbitrário.
    # HTML bruto pode transformar linhas da checklist em texto literal (por exemplo, pre).
    # Rejeitar estas construções antes de verificar qualquer referência.
    if any(re.match(r'^[ \t]*(?:`{3,}|~{3,})', line)
           or RAW_HTML.search(line) or '-->' in line for line in lines):
        raise ValueError('Roadmap não admite blocos de código ou HTML bruto.')
    expected_phases = [f'F{i:02}' for i in range(14)]
    phases, criteria, evidence_shas = [], [], []
    phase = None
    for line in lines:
        if line.startswith('## '):
            match = PHASE.fullmatch(line)
            phase = match[1] if match else None
            if match:
                require_plain_field(match[2], 'Título da fase')
                phases.append(phase)
        match = CRITERION.fullmatch(line)
        if not match:
            if TASK_ROW.match(line) or MALFORMED_CRITERION.match(line):
                raise ValueError('Critério mal formatado.')
            continue
        state, identifier, description = match.groups()
        if identifier.split('.')[0] != phase:
            raise ValueError('Critério fora da sua fase.')
        markers = MARKER.findall(description)
        if state == 'x':
            evidence = EVIDENCE.search(description)
            if (evidence is None or len(markers) != 1
                    or not description[:evidence.start()].strip()):
                raise ValueError('Critério fechado requer uma referência de evidência final canónica.')
            require_plain_field(description[:evidence.start()], 'Descrição do critério')
            evidence_shas.append(evidence[1])
        elif markers:
            raise ValueError('Critério aberto não admite marcador de evidência de fecho.')
        else:
            require_plain_field(description, 'Descrição do critério')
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
