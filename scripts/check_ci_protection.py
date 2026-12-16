"""Auditar fotografias locais dos checks CI, sem alterar a proteção GitHub."""
import argparse
import json
from pathlib import Path
import re
import sys

from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file

REPO = 'croquete1/BioLab-Workbench'
RULESET = 29015986
ACTIONS = 15368
MAX_INPUT = 1024 * 1024
CHECKS = frozenset(
    [f'{job} ({system}-latest)'
     for job in ('docs', 'rust') for system in ('ubuntu', 'windows')]
    + [f'python-recent ({system}-latest, {version})'
       for system in ('ubuntu', 'windows') for version in ('3.14.11', '3.15.3')]
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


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


def check_jobs(data, head, run):
    require(type(head) is str and re.fullmatch(r'[0-9a-f]{40}', head) is not None
            and type(run) is int and run > 0, 'Identificação da execução inválida.')
    require(type(data) is dict and type(data.get('total_count')) is int
            and type(data.get('jobs')) is list
            and data['total_count'] == len(data['jobs']) == len(CHECKS),
            'Fotografia de jobs incompleta ou matriz inesperada.')
    names = set()
    for job in data['jobs']:
        require(type(job) is dict and type(job.get('name')) is str
                and job['name'] in CHECKS and job['name'] not in names,
                'Nome de job inesperado ou repetido.')
        names.add(job['name'])
        require(job.get('head_sha') == head and type(job.get('run_id')) is int
                and job['run_id'] == run and job.get('workflow_name') == 'Document validation',
                'Job de outro SHA, execução ou workflow.')
        require(job.get('status') == 'completed' and job.get('conclusion') == 'success',
                'Job sem sucesso confirmado: ' + job['name'])
    require(names == CHECKS, 'Matriz de jobs incompleta.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ruleset', type=Path)
    parser.add_argument('jobs', type=Path)
    parser.add_argument('--head', required=True)
    parser.add_argument('--run', required=True, type=int)
    args = parser.parse_args(argv)
    try:
        check_ruleset(read_snapshot(args.ruleset))
        check_jobs(read_snapshot(args.jobs), args.head, args.run)
    except OSError:
        print('CI: falha de leitura da fotografia.', file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        # Não publicar conteúdo, caminhos ou mensagens do descodificador.
        # Os diagnósticos de contrato abaixo são produzidos por valores fixos.
        print('CI: fotografia incoerente ou checks insuficientes.', file=sys.stderr)
        return 2
    print('CI: oito checks obrigatórios e oito jobs PASS na fotografia; origem e atualidade não verificadas.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
