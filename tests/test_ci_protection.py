"""Provas sintéticas da auditoria offline; não consultar GitHub."""
from contextlib import redirect_stderr, redirect_stdout
import copy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from scripts import check_ci_protection as ci

HEAD = 'a' * 40
RUN = 123456


def ruleset():
    return {'id': ci.RULESET, 'source': ci.REPO, 'source_type': 'Repository',
            'target': 'branch', 'enforcement': 'active', 'bypass_actors': [],
            'conditions': {'ref_name': {'include': ['~DEFAULT_BRANCH'], 'exclude': []}},
            'rules': [
                {'type': 'deletion'}, {'type': 'non_fast_forward'},
                {'type': 'pull_request', 'parameters': {'required_review_thread_resolution': True}},
                {'type': 'required_status_checks', 'parameters': {
                    'strict_required_status_checks_policy': True,
                    'do_not_enforce_on_create': False,
                    'required_status_checks': [
                        {'context': name, 'integration_id': ci.ACTIONS}
                        for name in sorted(ci.CHECKS)]}}]}


def jobs():
    return {'total_count': 8, 'jobs': [
        {'name': name, 'head_sha': HEAD, 'run_id': RUN,
         'workflow_name': 'Document validation', 'status': 'completed', 'conclusion': 'success'}
        for name in sorted(ci.CHECKS)]}


class CIProtectionTests(unittest.TestCase):
    def test_exact_matrix_and_current_four_check_gap(self):
        self.assertEqual(ci.CHECKS, {
            'docs (ubuntu-latest)', 'docs (windows-latest)',
            'rust (ubuntu-latest)', 'rust (windows-latest)',
            'python-recent (ubuntu-latest, 3.14.11)', 'python-recent (windows-latest, 3.14.11)',
            'python-recent (ubuntu-latest, 3.15.3)', 'python-recent (windows-latest, 3.15.3)'})
        ci.check_ruleset(ruleset())
        data = ruleset()
        params = data['rules'][-1]['parameters']
        params['required_status_checks'] = [
            entry for entry in params['required_status_checks']
            if not entry['context'].startswith('python-recent')]
        with self.assertRaisesRegex(ValueError, 'Checks obrigatórios em falta'):
            ci.check_ruleset(data)

    def test_ruleset_protection_and_origin_mutations(self):
        for mutate in (
                lambda x: x.update(enforcement='evaluate'),
                lambda x: x.update(source='other/repo'),
                lambda x: x.update(target='tag'),
                lambda x: x.update(bypass_actors=[{'actor_id': 1}]),
                lambda x: x['conditions']['ref_name']['exclude'].append('refs/heads/main'),
                lambda x: x['rules'].pop(0),
                lambda x: x['rules'][2]['parameters'].update(required_review_thread_resolution=False),
                lambda x: x['rules'][-1]['parameters'].update(strict_required_status_checks_policy=False),
                lambda x: x['rules'][-1]['parameters'].update(do_not_enforce_on_create=True),
                lambda x: x['rules'][-1]['parameters']['required_status_checks'][0].update(integration_id=None),
                lambda x: x['rules'][-1]['parameters']['required_status_checks'].append(
                    x['rules'][-1]['parameters']['required_status_checks'][0])):
            data = ruleset()
            mutate(data)
            with self.assertRaises(ValueError):
                ci.check_ruleset(data)

    def test_jobs_must_be_complete_successful_and_match_run_and_head(self):
        data = jobs()
        frozen = copy.deepcopy(data)
        ci.check_jobs(data, HEAD, RUN)
        self.assertEqual(data, frozen)
        for mutate in (
                lambda x: x.update(total_count=9),
                lambda x: x['jobs'].pop(),
                lambda x: x['jobs'][0].update(name=x['jobs'][1]['name']),
                lambda x: x['jobs'][0].update(head_sha='b' * 40),
                lambda x: x['jobs'][0].update(run_id=RUN + 1),
                lambda x: x['jobs'][0].update(workflow_name='Other'),
                lambda x: x['jobs'][0].update(status='in_progress'),
                lambda x: x['jobs'][0].update(conclusion='skipped'),
                lambda x: x['jobs'][0].update(conclusion='failure')):
            invalid = jobs()
            mutate(invalid)
            with self.assertRaises(ValueError):
                ci.check_jobs(invalid, HEAD, RUN)
        with self.assertRaises(ValueError):
            ci.check_jobs(data, 'invalid', RUN)

    def test_cli_saved_snapshots_and_failure_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / 'private-rules'
            results = Path(directory) / 'private-jobs'
            args = [str(rules), str(results), '--head', HEAD, '--run', str(RUN)]
            results.write_text(json.dumps(jobs()), encoding='utf-8')
            for payload, code in ((None, 1), (b'{"a":1,"a":2}', 2),
                                  (b' ' * (ci.MAX_INPUT + 1), 2),
                                  (json.dumps(ruleset()).encode(), 0)):
                if payload is not None:
                    rules.write_bytes(payload)
                with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                    self.assertEqual(ci.main(args), code)
                self.assertNotIn('private-', out.getvalue() + err.getvalue())
                self.assertEqual(bool(out.getvalue()), code == 0)
            results.write_text('{"total_count":8,"jobs":[]}', encoding='utf-8')
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
                self.assertEqual(ci.main(args), 2)
            self.assertEqual(out.getvalue(), '')
