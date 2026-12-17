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


def check_pair(pr, pre, pre_jobs, post, post_jobs, *, number, base, head, merged,
               pre_run, pre_attempt, post_run, post_attempt, versions):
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
                      expected_branch=ref, declared_branch=ref, require_runner_labels=True)
    ci.require({job['id'] for job in pre_jobs['jobs']}.isdisjoint(
        job['id'] for job in post_jobs['jobs']), 'Identidades de jobs reutilizadas.')
    # A API pode devolver pull_requests vazio; não inventar uma ligação.
    # A associação confirmada aqui é apenas a coincidência de SHA/branch.
    return versions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('ruleset', 'pr', 'pre_run_json', 'pre_jobs', 'post_run_json', 'post_jobs'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--number', type=int, required=True)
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
                     (args.pr, args.pre_run_json, args.pre_jobs, args.post_run_json, args.post_jobs)),
                   number=args.number, base=args.base, head=args.head, merged=args.merged,
                   pre_run=args.pre_run, pre_attempt=args.pre_attempt, post_run=args.post_run,
                   post_attempt=args.post_attempt, versions=versions)
    except OSError:
        return report_error('CI merge: falha de leitura da fotografia.', 1)
    except ci.AuditContractError as error:
        return report_error(f'CI merge: {error}', 2)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('CI merge: fotografias incoerentes ou insuficientes.', 2)
    return write_output(('CI merge: proteção e correspondência declarada da PR conferidas; '
                         '8/8 jobs pré-merge e 8/8 pós-merge, passos e matriz exata conferidos.\n'
                         'Autenticidade, atualidade, ancestralidade, árvore efetivamente testada '
                         'e revisão não verificadas. Não autoriza merge.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
