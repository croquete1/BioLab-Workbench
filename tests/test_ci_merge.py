"""Provas sintéticas de reconciliação de duas execuções, sem consultar GitHub."""
import copy
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import check_ci_merge as merge
from scripts import check_ci_protection as ci
from test_ci_protection import execution, jobs, ruleset, steps_for, with_f01

BASE, HEAD, MERGED = 'b' * 40, 'a' * 40, 'c' * 40
VERSIONS = ('1.100.1', '1.90.0', '1.89.0')
SELECTION = dict(number=390, base=BASE, head=HEAD, merged=MERGED, pre_run=100,
                 pre_attempt=2, post_run=101, post_attempt=1, versions=VERSIONS)


def fixtures():
    pr = {'number': 390, 'merged': True, 'state': 'closed', 'merge_commit_sha': MERGED,
          'base': {'sha': BASE, 'ref': 'main', 'repo': {'full_name': ci.REPO}},
          'head': {'sha': HEAD, 'ref': 'fix/fixture', 'repo': {'full_name': ci.REPO}}}
    result = [pr]
    for revision, run, attempt, branch, event, offset in (
            (HEAD, 100, 2, 'fix/fixture', 'pull_request', 0),
            (MERGED, 101, 1, 'main', 'push', 100)):
        result.append(dict(execution(), id=run, run_attempt=attempt, head_sha=revision,
                           event=event, head_branch=branch))
        data = jobs()
        for job in data['jobs']:
            job.update(id=job['id'] + offset, head_sha=revision, run_id=run,
                       run_attempt=attempt, head_branch=branch,
                       labels=['windows-latest' if ' (windows-latest' in job['name']
                               else 'ubuntu-latest'],
                       steps=steps_for(job['name'], VERSIONS))
        result.append(data)
    tested, tree = 'd' * 40, 'e' * 40
    result.append({'pre_commit': {'sha': tested, 'tree': {'sha': tree},
                                  'parents': [{'sha': BASE}, {'sha': HEAD}]},
                   'post_commit': {'sha': MERGED, 'tree': {'sha': tree},
                                   'parents': [{'sha': BASE}]},
                   'pre_jobs': [{'job_id': job['id'], 'sha': tested} for job in result[2]['jobs']],
                   'post_jobs': [{'job_id': job['id'], 'sha': MERGED} for job in result[4]['jobs']]})
    return result


def with_association(data):
    pr, pre = data[:2]
    for side in ('base', 'head'):
        pr[side]['repo']['id'] = 1487464566
    pre['pull_requests'] = [{
        'number': pr['number'],
        **{side: {'sha': pr[side]['sha'], 'ref': pr[side]['ref'],
                  'repo': {'id': pr[side]['repo']['id']}}
           for side in ('base', 'head')},
    }]
    return data


class CIMergeTests(unittest.TestCase):
    def test_f01_requires_both_inactive_jobs_and_only_the_sixteen_actual_checkouts(self):
        data = with_association(fixtures())
        for index in (2, 4):
            with_f01(data[index])
        original = copy.deepcopy(data)
        self.assertEqual(merge.check_pair(*data, **SELECTION, f01=True), VERSIONS)
        self.assertEqual(data, original)
        with self.assertRaises(ValueError):
            merge.check_pair(*data, **SELECTION)
        for i, stage in ((2, 'pre_jobs'), (4, 'post_jobs')):
            manual = data[i]['jobs'][-1]
            with patch.dict(manual, runner_id=9), self.assertRaises(ValueError):
                merge.check_pair(*data, **SELECTION, f01=True)
            with patch.dict(data[-1][stage][0], job_id=manual['id']), self.assertRaises(ValueError):
                merge.check_pair(*data, **SELECTION, f01=True)
        with patch.dict(data[4]['jobs'][-1], id=data[2]['jobs'][-1]['id']), self.assertRaises(ValueError):
            merge.check_pair(*data, **SELECTION, f01=True)

    def test_explicit_pr_association_and_legacy_absence(self):
        for data in (fixtures(), with_association(fixtures())):
            original = copy.deepcopy(data)
            self.assertEqual(merge.check_pair(*data, **SELECTION), VERSIONS)
            self.assertEqual(data, original)
        data = with_association(fixtures())
        data[1]['pull_requests'].append({'number': 391})
        self.assertEqual(merge.check_pair(*data, **SELECTION), VERSIONS)
        data[1]['pull_requests'] = []
        self.assertEqual(merge.check_pair(*data, **SELECTION), VERSIONS)

    def test_explicit_pr_association_rejects_contradictions(self):
        for mutate in (
                lambda d: d[1].update(pull_requests=None),
                lambda d: d[1].update(pull_requests={}),
                lambda d: d[1]['pull_requests'].append(None),
                lambda d: d[1]['pull_requests'].append({'number': True}),
                lambda d: d[1]['pull_requests'].append({'number': 390}),
                lambda d: d[1]['pull_requests'][0].update(number=391),
                lambda d: d[1]['pull_requests'][0].pop('base'),
                lambda d: d[1]['pull_requests'][0]['base'].update(sha=HEAD),
                lambda d: d[1]['pull_requests'][0]['head'].update(sha=BASE),
                lambda d: d[1]['pull_requests'][0]['base'].update(ref='other'),
                lambda d: d[1]['pull_requests'][0]['head'].update(ref='other'),
                lambda d: d[1]['pull_requests'][0]['head']['repo'].update(id=7),
                lambda d: d[1]['pull_requests'][0]['base']['repo'].update(id=True),
                lambda d: d[0]['base']['repo'].pop('id')):
            data = with_association(fixtures())
            mutate(data)
            with self.subTest(mutation=mutate):
                with self.assertRaises(ValueError):
                    merge.check_pair(*data, **SELECTION)

    def test_pair_exact_and_immutable(self):
        data = fixtures()
        original = copy.deepcopy(data)
        self.assertEqual(merge.check_pair(*data, **SELECTION), VERSIONS)
        self.assertEqual(data, original)

    def test_wrong_pr_base_head_merge_and_repository(self):
        for mutate in (
                lambda p: p.update(number=391), lambda p: p.update(merged=1),
                lambda p: p.update(state='open'), lambda p: p.update(merge_commit_sha=HEAD),
                lambda p: p['base'].update(sha=HEAD), lambda p: p['head'].update(sha=MERGED),
                lambda p: p['base'].update(ref='other'),
                lambda p: p['head']['repo'].update(full_name='private/repo')):
            data = fixtures()
            mutate(data[0])
            with self.assertRaises(ValueError):
                merge.check_pair(*data, **SELECTION)

    def test_mixed_runs_attempts_steps_labels_and_job_ids(self):
        for mutate in (
                lambda d: d[1].update(event='push'),
                lambda d: d[3].update(event='pull_request'),
                lambda d: d[3].update(head_sha=HEAD),
                lambda d: d[1].update(head_branch='other'),
                lambda d: d[4]['jobs'][0].update(run_attempt=2),
                lambda d: d[4]['jobs'][0].update(id=d[2]['jobs'][0]['id']),
                lambda d: d[4]['jobs'][0].update(labels=['private-runner']),
                lambda d: d[2]['jobs'][0]['steps'].pop(2),
                lambda d: d[4]['jobs'][0].update(conclusion='failure'),
                lambda d: d[4]['jobs'][0].pop('head_branch'),
                lambda d: d[4]['jobs'][0].pop('labels')):
            data = fixtures()
            mutate(data)
            with self.assertRaises(ValueError):
                merge.check_pair(*data, **SELECTION)
        for selection in (dict(SELECTION, post_run=100),
                          dict(SELECTION, merged=HEAD),
                          dict(SELECTION, versions=('1.100.1', '1.85.1', '1.85.0'))):
            with self.assertRaises(ValueError):
                merge.check_pair(*fixtures(), **selection)

    def test_checkout_observations_and_tree_mismatch(self):
        for mutate in (
                lambda d: d['pre_commit']['tree'].update(sha='f' * 40),
                lambda d: d['post_commit'].update(sha=HEAD),
                lambda d: d['pre_commit']['parents'].reverse(),
                lambda d: d['post_commit']['parents'].append({'sha': HEAD}),
                lambda d: d['pre_jobs'][0].update(sha=HEAD),
                lambda d: d['post_jobs'][0].update(sha=HEAD),
                lambda d: d['pre_jobs'][0].update(job_id=d['pre_jobs'][1]['job_id']),
                lambda d: d['pre_jobs'][0].update(job_id=True),
                lambda d: d['post_jobs'].pop(),
                lambda d: d.update(extra='private')):
            data = fixtures()
            mutate(data[-1])
            with self.assertRaises(ValueError):
                merge.check_pair(*data, **SELECTION)

    def test_cli_complete_pair_and_incomplete_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / f'fixture-{i}.json' for i in range(7)]
            for path, data in zip(paths, [ruleset(), *fixtures()]):
                path.write_text(json.dumps(data), encoding='utf-8')
            args = [str(path) for path in paths] + [
                '--number', '390', '--base', BASE, '--head', HEAD, '--merged', MERGED,
                '--pre-run', '100', '--pre-attempt', '2', '--post-run', '101',
                '--post-attempt', '1', '--rust-versions', *VERSIONS]

            def invoke():
                out = BytesIO()
                with redirect_stdout(SimpleNamespace(buffer=out)), redirect_stderr(StringIO()) as err:
                    code = merge.main(args)
                return code, out.getvalue(), err.getvalue()

            code, out, err = invoke()
            self.assertEqual((code, err), (0, ''))
            self.assertIn(b'8/8', out)
            self.assertIn(b'ancestralidade', out)
            self.assertIn(b'Checkout declarado dos 16 jobs', out)
            incomplete = ruleset()
            required = incomplete['rules'][-1]['parameters']['required_status_checks']
            required[:] = [row for row in required if not row['context'].startswith('python-recent')]
            paths[0].write_text(json.dumps(incomplete), encoding='utf-8')
            with patch.object(ci, 'read_snapshot', wraps=ci.read_snapshot) as read:
                code, out, err = invoke()
                self.assertEqual((code, out), (2, b''))
                self.assertIn('Checks obrigatórios em falta', err)
                self.assertEqual([call.args[0] for call in read.call_args_list], [paths[0]])
            paths[0].write_text(json.dumps(ruleset()), encoding='utf-8')
            linked = with_association(fixtures())
            for path, data in zip(paths[1:], linked):
                path.write_text(json.dumps(data), encoding='utf-8')
            self.assertEqual(invoke()[0], 0)
            linked[1]['pull_requests'][0]['number'] = 391
            paths[2].write_text(json.dumps(linked[1]), encoding='utf-8')
            self.assertEqual(invoke()[:2], (2, b''))
            linked[1]['pull_requests'][0]['number'] = 390
            paths[2].write_text(json.dumps(linked[1]), encoding='utf-8')
            paths[-1].write_bytes(b'null')
            self.assertEqual(invoke()[:2], (2, b''))
            paths[-1].unlink()
            self.assertEqual(invoke()[:2], (1, b''))


if __name__ == '__main__':
    unittest.main()
