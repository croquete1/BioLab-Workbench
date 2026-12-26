"""Conferir fotografias pré/pós-merge de uma PR integrada, sem autorizar merges."""
import argparse
from pathlib import Path

from . import check_ci_protection as ci
from .cli_exit import exit_cli, report_error, write_output


def check_pr(data, number, base, head, merged):
    ci.require(type(number) is int and number > 0, 'Número de PR inválido.')
    for revision in (base, head, merged):
        ci.check_identity(revision, 1, 1)
    ci.require(len({base, head, merged}) == 3, 'Revisões de merge não distintas.')
    ci.require(type(data) is dict and type(data.get('number')) is int
               and data['number'] == number and data.get('merged') is True
               and data.get('state') == 'closed' and data.get('merge_commit_sha') == merged,
               'PR integrada divergente da seleção.')
    for name, revision in (('base', base), ('head', head)):
        side = data.get(name)
        ci.require(type(side) is dict and side.get('sha') == revision
                   and type(side.get('repo')) is dict
                   and side['repo'].get('full_name') == ci.REPO,
                   'Repositório ou revisão da PR divergente.')
        ci.check_branch(side.get('ref'))
    ci.require(data['base']['ref'] == 'main' and data['head']['ref'] != 'main',
               'Branches da PR incompatíveis com integração na main.')
    return data['head']['ref']


def check_pr_association(execution, pr):
    """Conferir a associação REST quando a API a fornece."""
    associations = execution.get('pull_requests', [])
    ci.require(type(associations) is list, 'Associações da execução inválidas.')
    # A API pode omitir associações. A ausência não confirma a ligação;
    # continua obrigatória a prova de checkout e árvores declaradas.
    if not associations:
        return
    seen = set()
    selected = None
    for row in associations:
        ci.require(type(row) is dict and type(row.get('number')) is int
                   and row['number'] > 0 and row['number'] not in seen,
                   'Associação de PR inválida ou repetida.')
        seen.add(row['number'])
        if row['number'] == pr['number']:
            selected = row
    ci.require(selected is not None, 'Execução sem associação à PR selecionada.')
    for side in ('base', 'head'):
        actual = selected.get(side)
        expected = pr[side]
        ci.require(type(actual) is dict and actual.get('sha') == expected['sha']
                   and actual.get('ref') == expected['ref']
                   and type(actual.get('repo')) is dict,
                   'Revisão ou branch da associação divergente.')
        repo_id = expected['repo'].get('id')
        actual_id = actual['repo'].get('id')
        ci.require(type(repo_id) is int and repo_id > 0
                   and type(actual_id) is int and actual_id == repo_id,
                   'Repositório da associação de PR divergente.')


def check_checkout(data, pre_jobs, post_jobs, base, head, merged, *, f01=False):
    """Conferir observações de checkout e árvores declaradas (squash merge)."""
    ci.require(type(data) is dict and set(data) == {
        'pre_commit', 'post_commit', 'pre_jobs', 'post_jobs'},
        'Fotografia de checkout inválida.')
    pre, post = data['pre_commit'], data['post_commit']
    for commit in (pre, post):
        ci.require(type(commit) is dict and type(commit.get('tree')) is dict
                   and type(commit.get('parents')) is list,
                   'Fotografia de commit inválida.')
        ci.check_identity(commit.get('sha'), 1, 1)
        ci.check_identity(commit['tree'].get('sha'), 1, 1)
        for parent in commit['parents']:
            ci.require(type(parent) is dict, 'Pai de commit inválido.')
            ci.check_identity(parent.get('sha'), 1, 1)
    ci.require(pre['sha'] not in (base, head, merged)
               and post['sha'] == merged
               and [p['sha'] for p in pre['parents']] == [base, head]
               and [p['sha'] for p in post['parents']] == [base],
               'Pais declarados incompatíveis com merge de teste e squash.')
    ci.require(pre['tree']['sha'] == post['tree']['sha'],
               'Árvore do merge de teste divergente da árvore integrada.')
    for observations, jobs, revision in (
            (data['pre_jobs'], pre_jobs, pre['sha']),
            (data['post_jobs'], post_jobs, merged)):
        # A verificação da fotografia integral precede a associação aos oito checkouts.
        expected = {job['id'] for job in jobs['jobs'] if not f01 or job['name'] in ci.CHECKS}
        ci.require(len(expected) == len(ci.CHECKS), 'Observações de checkout incompletas.')
        ci.check_observations(observations, expected, revision)
    return pre['tree']['sha']


def check_pair(pr, pre, pre_jobs, post, post_jobs, checkout, *, number, base, head, merged,
               pre_run, pre_attempt, post_run, post_attempt, versions, f01=False):
    """Verificar a relação declarada e os dois percursos integrais de jobs."""
    branch = check_pr(pr, number, base, head, merged)
    ci.check_identity(head, pre_run, pre_attempt)
    ci.check_identity(merged, post_run, post_attempt)
    ci.require(pre_run != post_run, 'Execuções pré/pós-merge não distintas.')
    versions = ci.rust_matrix(versions)
    for execution, jobs, revision, run, attempt, event, ref in (
            (pre, pre_jobs, head, pre_run, pre_attempt, 'pull_request', branch),
            (post, post_jobs, merged, post_run, post_attempt, 'push', 'main')):
        ci.check_run(execution, revision, run, attempt,
                     expected_event=event, expected_branch=ref)
        ci.check_jobs(jobs, revision, run, attempt, expected_versions=versions,
                      expected_branch=ref, declared_branch=ref, require_runner_labels=True, f01=f01)
    ci.require({job['id'] for job in pre_jobs['jobs']}.isdisjoint(
        job['id'] for job in post_jobs['jobs']), 'Identidades de jobs reutilizadas.')
    check_pr_association(pre, pr)
    # A observação do checkout continua obrigatória, com ou sem associação.
    check_checkout(checkout, pre_jobs, post_jobs, base, head, merged, f01=f01)
    return versions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('ruleset', 'pr', 'pre_run_json', 'pre_jobs', 'post_run_json', 'post_jobs',
                 'checkout'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--number', type=int, required=True)
    parser.add_argument('--f01', action='store_true',
                        help='exigir provas sintéticas e upstream-smoke inativo antes e depois do merge')
    for name in ('base', 'head', 'merged'):
        parser.add_argument('--' + name, required=True)
    for name in ('pre-run', 'pre-attempt', 'post-run', 'post-attempt'):
        parser.add_argument('--' + name, type=int, required=True)
    parser.add_argument('--rust-versions', nargs=3, required=True,
                        metavar=('CURRENT', 'INTERMEDIATE', 'MINIMUM'))
    args = parser.parse_args(argv)
    try:
        # Seleção explícita e proteção completa antes de ler a evidência restante.
        ci.require(type(args.number) is int and args.number > 0, 'Número de PR inválido.')
        ci.check_identity(args.base, 1, 1)
        ci.check_identity(args.head, args.pre_run, args.pre_attempt)
        ci.check_identity(args.merged, args.post_run, args.post_attempt)
        ci.require(len({args.base, args.head, args.merged}) == 3,
                   'Revisões de merge não distintas.')
        ci.require(args.pre_run != args.post_run, 'Execuções pré/pós-merge não distintas.')
        versions = ci.rust_matrix(args.rust_versions)
        ci.check_ruleset(ci.read_snapshot(args.ruleset))
        check_pair(*(ci.read_snapshot(path) for path in
                     (args.pr, args.pre_run_json, args.pre_jobs, args.post_run_json, args.post_jobs,
                      args.checkout)),
                   number=args.number, base=args.base, head=args.head, merged=args.merged,
                   pre_run=args.pre_run, pre_attempt=args.pre_attempt, post_run=args.post_run,
                   post_attempt=args.post_attempt, versions=versions, f01=args.f01)
    except OSError:
        return report_error('CI merge: falha de leitura da fotografia.', 1)
    except ci.AuditContractError as error:
        return report_error(f'CI merge: {error}', 2)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('CI merge: fotografias incoerentes ou insuficientes.', 2)
    profile = ('F01.2 pré e pós-merge com provas sintéticas e upstream-smoke SKIPPED.\n'
               if args.f01 else '')
    return write_output(('CI merge: proteção e correspondência declarada da PR conferidas; '
                         '8/8 jobs pré-merge e 8/8 pós-merge, passos e matriz exata conferidos.\n'
                         f'{profile}'
                         'Checkout declarado dos 16 jobs, pais e igualdade de árvores conferidos.\n'
                         'Associação REST pré-merge conferida quando fornecida; ausência não prova ligação.\n'
                         'Autenticidade, atualidade, ancestralidade na main, árvore efetivamente '
                         'testada e revisão não verificadas. Não autoriza merge.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
