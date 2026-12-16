"""Auditar fotografias locais dos checks CI, sem alterar a proteção GitHub."""
import argparse
import json
from pathlib import Path
import re

from .cli_exit import exit_cli, report_error, write_output
from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file

REPO = 'croquete1/BioLab-Workbench'
RULESET = 29015986
ACTIONS = 15368
WORKFLOW_ID = 444567703
WORKFLOW_NAME = 'Document validation'
WORKFLOW_PATH = '.github/workflows/docs.yml'
EVENTS = ('pull_request', 'push')
# Referência declarada no workflow; alterações deliberadas exigem revisão.
ACTION_PINS = {
    'checkout': '3d3c42e5aac5ba805825da76410c181273ba90b1',
    'setup-python': '6d4fd22b20465ccc0f7354476588e8df7c9ca0e0',
}
MAX_INPUT = 1024 * 1024
CHECKS = frozenset(
    [f'{job} ({system}-latest)'
     for job in ('docs', 'rust') for system in ('ubuntu', 'windows')]
    + [f'python-recent ({system}-latest, {version})'
       for system in ('ubuntu', 'windows') for version in ('3.14.11', '3.15.3')]
)


class AuditContractError(ValueError):
    """Diagnóstico controlado pelo auditor, nunca texto do descodificador."""


def require(condition, message):
    if not condition:
        raise AuditContractError(message)


def read_snapshot(path):
    payload = read_regular_file(path, MAX_INPUT)
    require(len(payload) <= MAX_INPUT, 'Fotografia demasiado extensa.')
    return json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def check_ruleset(data):
    require(type(data) is dict, 'Ruleset inválido.')
    require(type(data.get('id')) is int and data['id'] == RULESET
            and data.get('source') == REPO
            and data.get('source_type') == 'Repository'
            and data.get('target') == 'branch'
            and data.get('enforcement') == 'active',
            'Ruleset de origem, alvo ou estado inesperado.')
    require(data.get('conditions') == {
        'ref_name': {'include': ['~DEFAULT_BRANCH'], 'exclude': []}},
        'Âmbito da branch por defeito não confirmado.')
    require(data.get('bypass_actors') == [], 'Ausência de bypass não confirmada.')
    rules = data.get('rules')
    require(type(rules) is list, 'Regras ausentes.')
    by_type = {}
    for rule in rules:
        require(type(rule) is dict and type(rule.get('type')) is str
                and rule['type'] not in by_type, 'Regra inválida ou repetida.')
        by_type[rule['type']] = rule
    require({'deletion', 'non_fast_forward', 'required_status_checks',
             'pull_request'} <= by_type.keys(), 'Proteções existentes ausentes.')
    pull = by_type['pull_request'].get('parameters')
    require(type(pull) is dict and pull.get('required_review_thread_resolution') is True,
            'Resolução obrigatória de conversas não confirmada.')
    params = by_type['required_status_checks'].get('parameters')
    require(type(params) is dict and params.get('strict_required_status_checks_policy') is True
            and params.get('do_not_enforce_on_create') is False,
            'Checks estritos não confirmados.')
    entries = params.get('required_status_checks')
    require(type(entries) is list, 'Checks obrigatórios ausentes.')
    contexts = {}
    for entry in entries:
        require(type(entry) is dict and type(entry.get('context')) is str
                and entry['context'] not in contexts, 'Contexto inválido ou repetido.')
        contexts[entry['context']] = entry.get('integration_id')
    missing = CHECKS - contexts.keys()
    require(not missing, 'Checks obrigatórios em falta: ' + ', '.join(sorted(missing)))
    require(all(type(contexts[name]) is int and contexts[name] == ACTIONS for name in CHECKS),
            'Origem GitHub Actions não confirmada em todos os checks.')


def check_identity(head, run, attempt):
    require(type(head) is str and re.fullmatch(r'[0-9a-f]{40}', head) is not None
            and type(run) is int and run > 0
            and type(attempt) is int and attempt > 0, 'Identificação da execução inválida.')


def check_run(data, head, run, attempt, *, expected_event=None):
    """Confirmar a conclusão e o workflow na fotografia da tentativa."""
    check_identity(head, run, attempt)
    require(expected_event is None or
            (type(expected_event) is str and expected_event in EVENTS),
            'Tipo de evidência solicitado inválido.')
    require(type(data) is dict, 'Fotografia da execução inválida.')
    require(type(data.get('id')) is int and data['id'] == run
            and type(data.get('run_attempt')) is int and data['run_attempt'] == attempt
            and data.get('head_sha') == head, 'Execução de outro SHA ou tentativa.')
    require(type(data.get('workflow_id')) is int and data['workflow_id'] == WORKFLOW_ID
            and data.get('name') == WORKFLOW_NAME and data.get('path') == WORKFLOW_PATH,
            'Workflow inesperado.')
    for field in ('repository', 'head_repository'):
        repository = data.get(field)
        require(type(repository) is dict and repository.get('full_name') == REPO,
                'Repositório da execução inesperado.')
    event, branch = data.get('event'), data.get('head_branch')
    require(type(event) is str and event in EVENTS,
            'Evento de execução incompatível com o workflow.')
    require(type(branch) is str and bool(branch.strip()),
            'Branch da execução ausente ou inválida.')
    require(event != 'push' or branch == 'main',
            'Push fora da main não constitui evidência pós-merge.')
    require(expected_event is None or event == expected_event,
            'Evento da execução divergente do tipo de evidência solicitado.')
    require(data.get('status') == 'completed' and data.get('conclusion') == 'success',
            'Execução sem sucesso confirmado.')
    return event


def rust_matrix(versions):
    """Conferir exatamente três versões estáveis, com ordem decrescente."""
    require(type(versions) in (tuple, list) and len(versions) == 3
            and all(type(version) is str and re.fullmatch(
                r'(0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})', version)
                for version in versions), 'Versões Rust inválidas.')
    numeric = [tuple(map(int, version.split('.'))) for version in versions]
    require(numeric[0] > numeric[1] > numeric[2], 'Versões Rust não decrescentes.')
    return tuple(versions)


def check_steps(job):
    """Conferir a sequência de passos publicada, não o conteúdo dos comandos."""
    steps = job.get('steps')
    require(type(steps) is list and steps, 'Passos do job ausentes.')
    names = []
    previous = 0
    for step in steps:
        require(type(step) is dict and type(step.get('number')) is int
                and step['number'] > previous and type(step.get('name')) is str,
                'Passo inválido, repetido ou fora de ordem.')
        previous = step['number']
        name = step['name']
        skipped = (job['name'] == 'rust (windows-latest)' and name == 'Dependências exatas')
        require(step.get('status') == 'completed'
                and step.get('conclusion') == ('skipped' if skipped else 'success'),
                'Passo obrigatório sem sucesso confirmado.')
        # Conferir a referência declarada, não o conteúdo executado pela ação.
        # Preservar a multiplicidade, incluindo as duas pós-ações de setup Rust.
        action = re.fullmatch(r'(Post Run|Run) actions/(checkout|setup-python)@([0-9a-f]{40})', name)
        if name.startswith(('Run actions/', 'Post Run actions/')):
            require(action is not None, 'Nome de ação sem referência SHA válida.')
            require(action[3] == ACTION_PINS[action[2]],
                    'Referência de ação divergente do workflow aprovado.')
        names.append(f'{action[1]} actions/{action[2]}' if action else name)

    start = ['Set up job', 'Run actions/checkout']
    python = ['Run actions/setup-python', 'Confirmar CPython exato']
    end = ['Post Run actions/setup-python', 'Post Run actions/checkout', 'Complete job']
    unit = ['Run python scripts/check_roadmap.py', 'Run python scripts/check_upstreams.py',
            'Run python -m scripts.run_ci_tests unit']
    if not job['name'].startswith('rust ('):
        extra = (['Run python -m scripts.run_ci_tests browser',
                  'Run python -m scripts.run_ci_tests keyboard']
                 if job['name'].startswith('docs (') else [])
        require(names == start + python + unit + extra + end,
                'Sequência de validação Python incompleta ou inesperada.')
        return None

    prefix = 'Run python -X utf8 -m scripts.check_ci_rust_versions '
    declarations = [name for name in names if name.startswith(prefix)]
    require(len(declarations) == 1, 'Declaração de versões Rust ausente ou repetida.')
    versions = rust_matrix(declarations[0][len(prefix):].split(' '))
    current, intermediate, minimum = versions
    cargo = f'Run cargo +{current}'
    rust_tests = 'Run python -X utf8 -m scripts.run_ci_rust --toolchain '
    metadata = ['Run python -m scripts.run_ci_tests metadata']
    expected = start + [
        f'Run rustup toolchain install {current} --profile minimal --component rustfmt --component clippy',
        f'Run rustup toolchain install {intermediate} --profile minimal',
        f'Run rustup toolchain install {minimum} --profile minimal',
    ] + python + declarations + [
        cargo + ' fetch --locked', 'Dependências exatas',
        cargo + ' fmt --all -- --check',
        cargo + ' clippy --locked --offline --all-targets -- -D warnings',
        cargo + ' build --locked --offline', rust_tests + current,
    ] + metadata + python + metadata
    for version in (intermediate, minimum):
        expected.extend([f'Run rustc +{version} --version',
                         f'Run cargo +{version} build --locked --offline',
                         rust_tests + version])
    require(names == expected + ['Post Run actions/setup-python'] + end,
            'Sequência de validação Rust incompleta ou inesperada.')
    return versions


def check_jobs(data, head, run, attempt, *, expected_versions=None):
    check_identity(head, run, attempt)
    expected = None if expected_versions is None else rust_matrix(expected_versions)
    require(type(data) is dict and type(data.get('total_count')) is int
            and type(data.get('jobs')) is list
            and data['total_count'] == len(data['jobs']) == len(CHECKS),
            'Fotografia de jobs incompleta ou matriz inesperada.')
    names = set()
    identifiers = set()
    rust_versions = set()
    for job in data['jobs']:
        require(type(job) is dict and type(job.get('name')) is str
                and job['name'] in CHECKS and job['name'] not in names,
                'Nome de job inesperado ou repetido.')
        names.add(job['name'])
        identifier = job.get('id')
        require(type(identifier) is int and identifier > 0 and identifier not in identifiers,
                'Identificador de job inválido ou repetido.')
        identifiers.add(identifier)
        require(job.get('head_sha') == head and type(job.get('run_id')) is int
                and job['run_id'] == run and job.get('workflow_name') == WORKFLOW_NAME
                and type(job.get('run_attempt')) is int and job['run_attempt'] == attempt,
                'Job de outro SHA, execução, tentativa ou workflow.')
        require(job.get('status') == 'completed' and job.get('conclusion') == 'success',
                'Job sem sucesso confirmado: ' + job['name'])
        versions = check_steps(job)
        if versions is not None:
            rust_versions.add(versions)
    require(names == CHECKS, 'Matriz de jobs incompleta.')
    require(len(rust_versions) == 1, 'Matrizes Rust diferentes entre sistemas.')
    versions = next(iter(rust_versions))
    require(expected is None or versions == expected,
            'Matriz Rust divergente da seleção esperada.')
    return versions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ruleset', type=Path)
    parser.add_argument('execution', type=Path)
    parser.add_argument('jobs', type=Path)
    parser.add_argument('--head', required=True)
    parser.add_argument('--run', required=True, type=int)
    parser.add_argument('--attempt', required=True, type=int)
    parser.add_argument('--event', choices=EVENTS,
                        help='exigir o tipo de evidência declarado (PR ou push main)')
    parser.add_argument('--rust-versions', nargs=3,
                        metavar=('CURRENT', 'INTERMEDIATE', 'MINIMUM'),
                        help='exigir a matriz Rust exata aprovada para o SHA auditado')
    args = parser.parse_args(argv)
    try:
        check_identity(args.head, args.run, args.attempt)
        expected = None if args.rust_versions is None else rust_matrix(args.rust_versions)
        check_ruleset(read_snapshot(args.ruleset))
        event = check_run(read_snapshot(args.execution), args.head, args.run, args.attempt,
                          expected_event=args.event)
        versions = check_jobs(read_snapshot(args.jobs), args.head, args.run, args.attempt,
                              expected_versions=expected)
    except OSError:
        return report_error('CI: falha de leitura da fotografia.', 1)
    except AuditContractError as error:
        # Só require() do auditor produz esta classe: mensagens fixas,
        # contextos do conjunto CHECKS ou nome de job já conferido.
        return report_error(f'CI: {error}', 2)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        # Não publicar conteúdo, caminhos ou mensagens do descodificador.
        return report_error('CI: fotografia incoerente ou checks insuficientes.', 2)
    selection = ('correspondência exata conferida' if expected is not None else
                 'sem seleção externa de versões')
    return write_output(('CI: oito checks obrigatórios e oito jobs PASS e passos '
                         'conferidos na tentativa declarada; autenticidade e '
                         'atualidade não verificadas.\n'
                         f'Evento declarado: {event}.\n'
                         f'Matriz Rust declarada: {", ".join(versions)}; {selection}.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
