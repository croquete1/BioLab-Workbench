"""Provas sintéticas da auditoria offline; não consultar GitHub."""
from contextlib import redirect_stderr, redirect_stdout
import copy
from io import BytesIO, StringIO
import json
import re
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import check_ci_protection as ci

HEAD = 'a' * 40
RUN = 123456
ATTEMPT = 2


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


def execution():
    return {'id': RUN, 'head_sha': HEAD, 'run_attempt': ATTEMPT,
            'workflow_id': ci.WORKFLOW_ID, 'name': ci.WORKFLOW_NAME,
            'path': ci.WORKFLOW_PATH, 'repository': {'full_name': ci.REPO},
            'head_repository': {'full_name': ci.REPO},
            'event': 'pull_request', 'head_branch': 'fix/fixture',
            'status': 'completed', 'conclusion': 'success'}


def steps_for(name, versions=('1.100.1', '1.85.1', '1.85.0')):
    # Nomes e ordem observados na execução 49819405313; números
    # de pós-ação podem ter intervalos atribuídos pelo runner.
    checkout = 'actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1'
    setup = 'actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0'
    names = ['Set up job', 'Run ' + checkout]
    current, intermediate, minimum = versions
    if name.startswith('rust ('):
        names += [
            f'Run rustup toolchain install {current} --profile minimal --component rustfmt --component clippy',
            f'Run rustup toolchain install {intermediate} --profile minimal',
            f'Run rustup toolchain install {minimum} --profile minimal',
            'Run ' + setup, 'Confirmar CPython exato',
            'Run python -X utf8 -m scripts.check_ci_rust_versions ' + ' '.join(versions),
            f'Run cargo +{current} fetch --locked', 'Dependências exatas',
            f'Run cargo +{current} fmt --all -- --check',
            f'Run cargo +{current} clippy --locked --offline --all-targets -- -D warnings',
            f'Run cargo +{current} build --locked --offline',
            f'Run python -X utf8 -m scripts.run_ci_rust --toolchain {current}',
            'Run python -m scripts.run_ci_tests metadata',
            'Run ' + setup, 'Confirmar CPython exato',
            'Run python -m scripts.run_ci_tests metadata',
            f'Run rustc +{intermediate} --version',
            f'Run cargo +{intermediate} build --locked --offline',
            f'Run python -X utf8 -m scripts.run_ci_rust --toolchain {intermediate}',
            f'Run rustc +{minimum} --version',
            f'Run cargo +{minimum} build --locked --offline',
            f'Run python -X utf8 -m scripts.run_ci_rust --toolchain {minimum}',
            'Post Run ' + setup,
        ]
    else:
        names += ['Run ' + setup, 'Confirmar CPython exato',
                  'Run python scripts/check_roadmap.py',
                  'Run python scripts/check_upstreams.py',
                  'Run python -m scripts.run_ci_tests unit']
        if name.startswith('docs ('):
            names += ['Run python -m scripts.run_ci_tests browser',
                      'Run python -m scripts.run_ci_tests keyboard']
    names += ['Post Run ' + setup, 'Post Run ' + checkout, 'Complete job']
    return [{'name': step, 'number': index * 2 + 1, 'status': 'completed',
             'conclusion': 'skipped' if name == 'rust (windows-latest)'
             and step == 'Dependências exatas' else 'success'}
            for index, step in enumerate(names)]


def jobs():
    return {'total_count': 8, 'jobs': [
        {'id': index + 1, 'name': name, 'head_sha': HEAD, 'run_id': RUN,
         'run_attempt': ATTEMPT, 'workflow_name': ci.WORKFLOW_NAME,
         'steps': steps_for(name), 'status': 'completed', 'conclusion': 'success'}
        for index, name in enumerate(sorted(ci.CHECKS))]}


def with_f01(data):
    """Reproduzir os dois passos e o job inativo da fotografia completa de Document validation."""
    for row in data['jobs']:
        windows = ' (windows-latest' in row['name']
        row.setdefault('head_branch', 'fix/fixture')
        row.setdefault('labels', ['windows-latest' if windows else 'ubuntu-latest'])
        if row['name'].startswith('docs ('):
            steps = row['steps']
            steps[7:7] = [
                {'name': 'Obter imagem Linux fixada da prova F01.2', 'status': 'completed',
                 'conclusion': 'skipped' if windows else 'success'},
                {'name': 'Provar limites sintéticos F01.2', 'status': 'completed', 'conclusion': 'success'}]
            for number, step in enumerate(steps, 1):
                step['number'] = number
    data['jobs'].append(dict(row, id=row['id'] + 1, name='upstream-smoke', conclusion='skipped',
                             labels=[], steps=[], runner_id=None, runner_name=None,
                             runner_group_id=None, runner_group_name=None))
    data['total_count'] += 1
    return data


class CIProtectionTests(unittest.TestCase):
    def test_explicit_f01_schema_preserves_all_eight_checks(self):
        data = with_f01(jobs())
        original = copy.deepcopy(data)
        options = dict(f01=True, declared_branch='fix/fixture')
        self.assertEqual(ci.check_jobs(data, HEAD, RUN, ATTEMPT, **options), ('1.100.1', '1.85.1', '1.85.0'))
        self.assertEqual(data, original)
        with self.assertRaises(ValueError):
            ci.check_jobs(data, HEAD, RUN, ATTEMPT)
        with self.assertRaises(ValueError):
            ci.check_jobs(jobs(), HEAD, RUN, ATTEMPT, **options)
        for i in range(8):
            for change in ({'conclusion': 'skipped'}, {'labels': []}, {'head_branch': 'other'}):
                with patch.dict(data['jobs'][i], change), self.assertRaises(ValueError):
                    ci.check_jobs(data, HEAD, RUN, ATTEMPT, **options)
        for row in data['jobs'][:2]:
            self.assertTrue(row['name'].startswith('docs ('))
            for i in (7, 8):
                step = row['steps'][i]
                opposite = 'success' if step['conclusion'] == 'skipped' else 'skipped'
                for change in ({'name': 'other'}, {'conclusion': opposite}, {'status': 'in_progress'}):
                    with patch.dict(step, change), self.assertRaises(ValueError):
                        ci.check_jobs(data, HEAD, RUN, ATTEMPT, **options)

    def test_f01_manual_smoke_must_be_inactive_in_this_run(self):
        data = with_f01(jobs())
        manual = data['jobs'][-1]
        for change in ({'id': 1}, {'name': 'other'}, {'head_sha': 'f'*40}, {'head_branch': 'main'},
                       {'run_attempt': 1}, {'run_id': 1}, {'workflow_name': 'other'},
                       {'conclusion': 'success'}, {'conclusion': 'failure'}, {'status': 'queued'},
                       {'steps': [{}]}, {'labels': ['ubuntu-latest']}, {'runner_name': 'host'},
                       {'runner_id': 1}, {'runner_group_name': 'group'}, {'runner_group_id': 2}):
            with self.subTest(change=change), patch.dict(manual, change), self.assertRaises(ValueError):
                ci.check_jobs(data, HEAD, RUN, ATTEMPT, f01=True, expected_branch='fix/fixture')
        for missing in ('steps', 'runner_id', 'runner_group_name', 'labels'):
            other = copy.deepcopy(data)
            other['jobs'][-1].pop(missing)
            with self.assertRaises(ValueError):
                ci.check_jobs(other, HEAD, RUN, ATTEMPT, f01=True, expected_branch='fix/fixture')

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
        ci.check_jobs(data, HEAD, RUN, ATTEMPT)
        self.assertEqual(data, frozen)
        for mutate in (
                lambda x: x.update(total_count=9),
                lambda x: x['jobs'].pop(),
                lambda x: x['jobs'][0].update(name=x['jobs'][1]['name']),
                lambda x: x['jobs'][0].update(head_sha='b' * 40),
                lambda x: x['jobs'][0].update(run_id=RUN + 1),
                lambda x: x['jobs'][0].update(run_attempt=ATTEMPT - 1),
                lambda x: x['jobs'][0].update(run_attempt=True),
                lambda x: x['jobs'][0].update(id=x['jobs'][1]['id']),
                lambda x: x['jobs'][0].update(id=0),
                lambda x: x['jobs'][0].pop('id'),
                lambda x: x['jobs'][0].update(workflow_name='Other'),
                lambda x: x['jobs'][0].update(status='in_progress'),
                lambda x: x['jobs'][0].update(conclusion='skipped'),
                lambda x: x['jobs'][0].update(conclusion='failure')):
            invalid = jobs()
            mutate(invalid)
            with self.assertRaises(ValueError):
                ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)
        with self.assertRaises(ValueError):
            ci.check_jobs(data, 'invalid', RUN, ATTEMPT)

    def test_steps_required_in_every_job(self):
        # Comparação textual dirigida às declarações uses do workflow atual.
        # Não é um parser YAML nem uma auditoria da semântica dos comandos.
        workflow = (Path(__file__).resolve().parents[1] / ci.WORKFLOW_PATH).read_text(
            encoding='utf-8')
        declarations = re.findall(r'^\s*-\s*uses:\s*actions/([^@\s]+)@([^\s#]+)',
                                  workflow, flags=re.MULTILINE)
        self.assertEqual(len(declarations), 9)
        synthetic = (Path(__file__).resolve().parents[1] / '.github/workflows/f01-environments.yml').read_text(
            encoding='utf-8')
        self.assertIn("os: [ubuntu-24.04, windows-2025]", synthetic)
        self.assertIn("python-version: '3.15.3'", synthetic)
        self.assertIn('persist-credentials: false', synthetic)
        self.assertIn('python -m scripts.f01_sandbox ', synthetic)
        for forbidden in ('workflow_dispatch', 'pull_request_target', 'secrets.', 'f01_artifact_smoke', 'write'):
            self.assertNotIn(forbidden, synthetic)
        self.assertEqual(dict(re.findall(r'uses: actions/([^@\s]+)@([^\s]+)', synthetic)), ci.ACTION_PINS)
        self.assertEqual(set(declarations), set(ci.ACTION_PINS.items()))
        self.assertIn("approval_comment_id_linux", workflow)
        self.assertIn("approval_comment_id_windows", workflow)
        self.assertIn("inputs.approval_comment_id_windows", workflow)
        self.assertIn("inputs.approval_comment_id_linux", workflow)
        self.assertIn("os: [ubuntu-24.04, windows-2025]", workflow)
        self.assertIn("github.event_name != 'workflow_dispatch'", workflow)
        smoke_job = workflow.split("  upstream-smoke:", 1)[1].split(
            "  python-recent:", 1,
        )[0]
        job_environment = smoke_job.split("    steps:", 1)[0]
        self.assertNotIn("runner.", job_environment)
        self.assertIn("matrix.os == 'windows-2025'", job_environment)
        self.assertIn("F01_RUNNER_ENVIRONMENT: ${{ runner.environment }}", smoke_job)
        self.assertIn("GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}", smoke_job)
        reference = jobs()
        ci.check_jobs(reference, HEAD, RUN, ATTEMPT)
        for index, job in enumerate(reference['jobs']):
            for position, step in enumerate(job['steps']):
                if ' actions/' not in step['name']:
                    continue
                with self.subTest(job=job['name'], step=position):
                    invalid = copy.deepcopy(reference)
                    target = invalid['jobs'][index]['steps'][position]
                    target['name'] = target['name'].split('@')[0] + '@' + 'f' * 40
                    with self.assertRaisesRegex(ValueError, 'Referência de ação divergente'):
                        ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)
        for index in range(8):
            for mutation in ('missing', 'skip', 'failure', 'duplicate', 'number', 'order', 'status'):
                with self.subTest(job=index, mutation=mutation):
                    invalid = jobs()
                    steps = invalid['jobs'][index]['steps']
                    if mutation == 'missing':
                        steps.pop(-4)
                    elif mutation == 'skip':
                        steps[3]['conclusion'] = 'skipped'
                    elif mutation == 'failure':
                        steps[3]['conclusion'] = 'failure'
                    elif mutation == 'duplicate':
                        steps.insert(3, dict(steps[3]))
                    elif mutation == 'number':
                        steps[3]['number'] = True
                    elif mutation == 'order':
                        steps[3]['name'], steps[4]['name'] = steps[4]['name'], steps[3]['name']
                    else:
                        steps[3]['status'] = 'in_progress'
                    with self.assertRaises(ValueError):
                        ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)
        for name in ('Run actions/checkout', 'Run actions/checkout@main',
                     'Run actions/checkout@' + 'a' * 39,
                     'Run actions/checkout@' + 'g' * 40):
            invalid = jobs()
            invalid['jobs'][0]['steps'][1]['name'] = name
            with self.assertRaises(ValueError):
                ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)
        invalid = jobs()
        invalid['jobs'][0].pop('steps')
        with self.assertRaises(ValueError):
            ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)

    def test_rust_steps_preserve_matrix_and_windows_exception(self):
        data = jobs()
        rust = [job for job in data['jobs'] if job['name'].startswith('rust (')]
        for job in rust:
            job['steps'] = steps_for(job['name'], ('1.100.1', '1.90.0', '1.89.0'))
        ci.check_jobs(data, HEAD, RUN, ATTEMPT)
        for version in ('1x100x1', '1.0100.1', '1.100.1-beta', '1.100',
                        '1.1000000.1', '1.100.1\n'):
            invalid = jobs()
            for job in invalid['jobs']:
                if job['name'].startswith('rust ('):
                    job['steps'] = steps_for(job['name'], (version, '1.90.0', '1.89.0'))
            with self.subTest(version=version), self.assertRaises(ValueError):
                ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)
        rust[0]['steps'] = steps_for(rust[0]['name'])
        with self.assertRaisesRegex(ValueError, 'Matrizes Rust diferentes'):
            ci.check_jobs(data, HEAD, RUN, ATTEMPT)
        rust[0]['steps'] = steps_for(rust[0]['name'], ('1.100.1', '1.90.0', '1.89.0'))
        for job in rust:
            step = next(step for step in job['steps'] if step['name'] == 'Dependências exatas')
            original = step['conclusion']
            step['conclusion'] = 'success' if original == 'skipped' else 'skipped'
            with self.assertRaises(ValueError):
                ci.check_jobs(data, HEAD, RUN, ATTEMPT)
            step['conclusion'] = original
        step = next(step for step in rust[0]['steps'] if 'run_ci_rust --toolchain' in step['name'])
        step['name'] = step['name'].replace('1.100.1', '1.90.0')
        with self.assertRaises(ValueError):
            ci.check_jobs(data, HEAD, RUN, ATTEMPT)

    def test_expected_rust_matrix_matches_both_systems(self):
        previous = ('1.100.1', '1.85.1', '1.85.0')
        migrated = ('1.100.1', '1.90.0', '1.89.0')
        for versions, other in ((previous, migrated), (migrated, previous)):
            data = jobs()
            for job in data['jobs']:
                if job['name'].startswith('rust ('):
                    job['steps'] = steps_for(job['name'], versions)
            frozen = copy.deepcopy(data)
            self.assertEqual(ci.check_jobs(data, HEAD, RUN, ATTEMPT), versions)
            self.assertEqual(ci.check_jobs(data, HEAD, RUN, ATTEMPT,
                                           expected_versions=list(versions)), versions)
            with self.assertRaisesRegex(ValueError, 'Matriz Rust divergente'):
                ci.check_jobs(data, HEAD, RUN, ATTEMPT, expected_versions=other)
            self.assertEqual(data, frozen)
        for selection in (True, '1.100.1', (), previous[:2], (*previous, '1.0.0'),
                          (1, *previous[1:]), ('01.100.1', *previous[1:]),
                          ('1.1000000.1', *previous[1:]), ('1.100.1\n', *previous[1:]),
                          (previous[0], previous[1], previous[1]), tuple(reversed(previous))):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                ci.check_jobs(jobs(), HEAD, RUN, ATTEMPT, expected_versions=selection)

    def test_job_context_branch_and_runner_labels(self):
        branch = 'fix/fixture'
        data = jobs()
        for job in data['jobs']:
            job['head_branch'] = branch
            job['labels'] = ['windows-latest' if ' (windows-latest' in job['name']
                             else 'ubuntu-latest']
        frozen = copy.deepcopy(data)
        ci.check_jobs(data, HEAD, RUN, ATTEMPT, expected_branch=branch,
                      declared_branch=branch, require_runner_labels=True)
        self.assertEqual(data, frozen)
        self.assertEqual(ci.check_run(execution(), HEAD, RUN, ATTEMPT,
                                      expected_branch=branch), 'pull_request')
        with self.assertRaises(ValueError):
            ci.check_run(execution(), HEAD, RUN, ATTEMPT, expected_branch='other')
        for index in range(8):
            for field, value in (('head_branch', 'other'), ('head_branch', None),
                                 ('labels', []), ('labels', ['self-hosted']),
                                 ('labels', ['ubuntu-latest', 'windows-latest']),
                                 ('labels', None), ('labels', True)):
                invalid = copy.deepcopy(data)
                invalid['jobs'][index][field] = value
                with self.subTest(index=index, field=field, value=value), self.assertRaises(ValueError):
                    ci.check_jobs(invalid, HEAD, RUN, ATTEMPT, declared_branch=branch)
            for field in ('head_branch', 'labels'):
                invalid = copy.deepcopy(data)
                invalid['jobs'][index].pop(field)
                with self.assertRaises(ValueError):
                    ci.check_jobs(invalid, HEAD, RUN, ATTEMPT, expected_branch=branch,
                                  require_runner_labels=True)
            invalid = copy.deepcopy(data)
            label = invalid['jobs'][index]['labels'][0]
            invalid['jobs'][index]['labels'] = [
                'ubuntu-latest' if label == 'windows-latest' else 'windows-latest']
            with self.assertRaises(ValueError):
                ci.check_jobs(invalid, HEAD, RUN, ATTEMPT)
        for invalid in ('', ' ', 'a..b', 'a//b', '.hidden', 'a/.b', 'a.lock',
                        'a.', '-b', 'HEAD', 'a\\b', 'a\n', 'x' * 256, True):
            with self.subTest(branch=invalid), self.assertRaises(ValueError):
                ci.check_branch(invalid)
        for valid in ('main', 'fix/foo-1.2', 'claude/topic_name'):
            self.assertEqual(ci.check_branch(valid), valid)
        ci.check_jobs(jobs(), HEAD, RUN, ATTEMPT, declared_branch=branch)
        with self.assertRaises(ValueError):
            ci.check_jobs(jobs(), HEAD, RUN, ATTEMPT, expected_branch=branch)
        with self.assertRaises(ValueError):
            ci.check_jobs(jobs(), HEAD, RUN, ATTEMPT, require_runner_labels=True)

    def test_execution_must_match_workflow_repository_and_completed_attempt(self):
        data = execution()
        frozen = copy.deepcopy(data)
        self.assertEqual(ci.check_run(data, HEAD, RUN, ATTEMPT), 'pull_request')
        self.assertEqual(ci.check_run(data, HEAD, RUN, ATTEMPT,
                                      expected_event='pull_request'), 'pull_request')
        pushed = dict(data, event='push', head_branch='main')
        self.assertEqual(ci.check_run(pushed, HEAD, RUN, ATTEMPT,
                                      expected_event='push'), 'push')
        self.assertEqual(data, frozen)
        for snapshot, selection in ((data, 'push'), (pushed, 'pull_request'),
                                    (data, 'workflow_dispatch'), (data, True), (data, [])):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                ci.check_run(snapshot, HEAD, RUN, ATTEMPT, expected_event=selection)
        for mutate in (
                lambda x: x.update(id=RUN + 1),
                lambda x: x.update(head_sha='b' * 40),
                lambda x: x.update(run_attempt=ATTEMPT - 1),
                lambda x: x.update(run_attempt=True),
                lambda x: x.update(workflow_id=0),
                lambda x: x.update(path='.github/workflows/other.yml'),
                lambda x: x.update(name='Other'),
                lambda x: x['repository'].update(full_name='other/repo'),
                lambda x: x['head_repository'].update(full_name='other/repo'),
                lambda x: x.update(status='in_progress'),
                lambda x: x.update(conclusion='failure'),
                lambda x: x.pop('event'),
                lambda x: x.update(event='workflow_dispatch'),
                lambda x: x.update(event='schedule'),
                lambda x: x.update(event=[]),
                lambda x: x.pop('head_branch'),
                lambda x: x.update(head_branch=' '),
                lambda x: x.update(head_branch=True),
                lambda x: x.update(event='push', head_branch='fix/fixture'),
                lambda x: x.pop('run_attempt')):
            invalid = execution()
            mutate(invalid)
            with self.assertRaises(ValueError):
                ci.check_run(invalid, HEAD, RUN, ATTEMPT)
        for invalid in (0, True, -1):
            with self.assertRaises(ValueError):
                ci.check_run(data, HEAD, RUN, invalid)

    def test_cli_saved_snapshots_and_failure_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / 'private-rules'
            results = Path(directory) / 'private-jobs'
            run = Path(directory) / 'private-run'
            run.write_text(json.dumps(execution()), encoding='utf-8')
            args = [str(rules), str(run), str(results), '--head', HEAD,
                    '--run', str(RUN), '--attempt', str(ATTEMPT)]
            results.write_text(json.dumps(jobs()), encoding='utf-8')
            def invoke(extra=(), argv=None):
                out, err = BytesIO(), StringIO()
                with redirect_stdout(SimpleNamespace(buffer=out)), redirect_stderr(err):
                    code = ci.main([*(args if argv is None else argv), *extra])
                return code, out.getvalue().decode('utf-8'), err.getvalue()

            for payload, expected, diagnostic in (
                    (None, 1, 'falha de leitura'),
                    (b'{"private-field":1,"private-field":2}', 2, 'fotografia incoerente'),
                    (b' ' * (ci.MAX_INPUT + 1), 2, 'Fotografia demasiado extensa'),
                    (json.dumps(ruleset()).encode(), 0, '')):
                if payload is not None:
                    rules.write_bytes(payload)
                code, out, err = invoke()
                self.assertEqual(code, expected)
                self.assertNotIn('private-', out + err)
                self.assertEqual(bool(out), code == 0)
                if expected:
                    self.assertIn(diagnostic, err)
                else:
                    self.assertEqual(err, '')
                    self.assertTrue(out.endswith('\n'))
                    self.assertIn('autenticidade e atualidade não verificadas', out)

            # A identificação inválida deve falhar antes de qualquer I/O.
            with patch.object(ci, 'read_snapshot') as read:
                for option, value in (('--head', 'private-sha'), ('--run', '0'),
                                      ('--attempt', '-1')):
                    invalid_args = list(args)
                    invalid_args[invalid_args.index(option) + 1] = value
                    code, out, err = invoke(argv=invalid_args)
                    self.assertEqual((code, out), (2, ''))
                    self.assertIn('Identificação da execução inválida', err)
                    self.assertNotIn('private-', err)
                read.assert_not_called()

            old_matrix = ('1.100.1', '1.85.1', '1.85.0')
            new_matrix = ('1.100.1', '1.90.0', '1.89.0')
            code, out, err = invoke()
            self.assertEqual((code, err), (0, ''))
            self.assertIn('Matriz Rust declarada: 1.100.1, 1.85.1, 1.85.0; sem seleção externa de versões.', out)
            code, out, err = invoke(('--rust-versions', *old_matrix))
            self.assertEqual((code, err), (0, ''))
            self.assertIn('correspondência exata conferida', out)
            code, out, err = invoke(('--rust-versions', *new_matrix))
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Matriz Rust divergente', err)
            with patch.object(ci, 'read_snapshot') as read:
                for selection in (('private-version', *old_matrix[1:]), tuple(reversed(old_matrix))):
                    code, out, err = invoke(('--rust-versions', *selection))
                    self.assertEqual((code, out), (2, ''))
                    self.assertNotIn('private-version', err)
                read.assert_not_called()
            code, out, err = invoke(('--event', 'pull_request'))
            self.assertEqual((code, err), (0, ''))
            self.assertIn('Evento declarado: pull_request.', out)
            code, out, err = invoke(('--event', 'push'))
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Evento da execução divergente', err)
            run.write_text(json.dumps(dict(execution(), event='push', head_branch='main')),
                           encoding='utf-8')
            code, out, err = invoke(('--event', 'push'))
            self.assertEqual((code, err), (0, ''))
            self.assertIn('Evento declarado: push.', out)
            run.write_text(json.dumps(dict(execution(), event='push', head_branch='private-branch')),
                           encoding='utf-8')
            with patch.object(ci, 'read_snapshot', wraps=ci.read_snapshot) as read:
                code, out, err = invoke(('--event', 'push'))
                self.assertEqual((code, out), (2, ''))
                self.assertIn('Push fora da main', err)
                self.assertNotIn('private-branch', err)
                self.assertEqual([call.args[0] for call in read.call_args_list], [rules, run])
            run.write_text(json.dumps(execution()), encoding='utf-8')

            code, out, err = invoke()
            self.assertEqual((code, err), (0, ''))
            self.assertIn('Branch declarada: 0/8 jobs conferidos', out)
            self.assertIn('Rótulos declarados dos runners: 0/8', out)
            data = jobs()
            for job in data['jobs']:
                job['head_branch'] = 'fix/fixture'
                job['labels'] = ['windows-latest' if ' (windows-latest' in job['name']
                                 else 'ubuntu-latest']
            results.write_text(json.dumps(data), encoding='utf-8')
            code, out, err = invoke(('--branch', 'fix/fixture', '--require-runner-labels'))
            self.assertEqual((code, err), (0, ''))
            self.assertIn('Branch declarada: 8/8 jobs conferidos; seleção externa conferida', out)
            self.assertIn('Rótulos declarados dos runners: 8/8', out)
            self.assertNotIn('fix/fixture', out)
            code, out, err = invoke(('--branch', 'private-other'))
            self.assertEqual((code, out), (2, ''))
            self.assertNotIn('private-other', err)
            with patch.object(ci, 'read_snapshot') as read:
                for selection in (('--branch', 'private branch'),
                                  ('--branch', 'private-other', '--event', 'push')):
                    code, out, err = invoke(selection)
                    self.assertEqual((code, out), (2, ''))
                    self.assertNotIn('private', err)
                read.assert_not_called()
            results.write_text(json.dumps(jobs()), encoding='utf-8')
            code, out, err = invoke(('--require-runner-labels',))
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Rótulos do runner divergentes', err)

            missing = ruleset()
            required = missing['rules'][-1]['parameters']['required_status_checks']
            required[:] = [entry for entry in required
                           if not entry['context'].startswith('python-recent')]
            required.append({'context': 'private-context', 'integration_id': ci.ACTIONS})
            rules.write_text(json.dumps(missing), encoding='utf-8')
            code, out, err = invoke()
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Checks obrigatórios em falta:', err)
            for name in ci.CHECKS:
                if name.startswith('python-recent'):
                    self.assertIn(name, err)
            self.assertNotIn('private-context', err)

            rules.write_text(json.dumps(ruleset()), encoding='utf-8')
            run.write_text(json.dumps(dict(execution(), run_attempt=ATTEMPT - 1)), encoding='utf-8')
            code, out, err = invoke()
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Execução de outro SHA ou tentativa', err)
            run.write_text(json.dumps(execution()), encoding='utf-8')
            results.write_text('{"total_count":8,"jobs":[]}', encoding='utf-8')
            code, out, err = invoke()
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Fotografia de jobs incompleta', err)

            invalid = jobs()
            invalid['jobs'][0]['name'] = 'private-job'
            results.write_text(json.dumps(invalid), encoding='utf-8')
            code, out, err = invoke()
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Nome de job inesperado', err)
            self.assertNotIn('private-job', err)
            invalid = jobs()
            name = invalid['jobs'][0]['name']
            invalid['jobs'][0]['conclusion'] = 'failure'
            results.write_text(json.dumps(invalid), encoding='utf-8')
            code, out, err = invoke()
            self.assertEqual((code, out), (2, ''))
            self.assertIn('Job sem sucesso confirmado: ' + name, err)

            # A publicação falhada nunca devolve PASS, nem tenta repetir
            # o payload. Exercitar a fronteira real partilhada de escrita.
            results.write_text(json.dumps(jobs()), encoding='utf-8')
            for failure in ('short', 'flush', 'missing'):
                with self.subTest(failure=failure), redirect_stderr(StringIO()) as err:
                    sink = BytesIO()
                    with (patch.object(sink, 'write', wraps=sink.write) as write,
                          patch.object(sink, 'flush', wraps=sink.flush) as flush):
                        if failure == 'short':
                            write.side_effect = lambda payload: len(payload) - 1
                        elif failure == 'flush':
                            flush.side_effect = OSError('private-flush')
                        output = None if failure == 'missing' else SimpleNamespace(buffer=sink)
                        with redirect_stdout(output):
                            self.assertEqual(ci.main(args), 1)
                        self.assertEqual(write.call_count, int(failure != 'missing'))
                        self.assertEqual(flush.call_count, int(failure == 'flush'))
                    self.assertIn('Falha de escrita.', err.getvalue())
                    self.assertNotIn('private-', err.getvalue())

            # A falha de transporte do diagnóstico prevalece sobre código 2.
            rules.write_bytes(b'null')
            with redirect_stdout(SimpleNamespace(buffer=BytesIO())), redirect_stderr(None):
                self.assertEqual(ci.main(args), 1)
