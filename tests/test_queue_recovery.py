"""Reabertura imediata, contagens preservadas e divergências invisíveis nos totais."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import BytesIO, StringIO, TextIOWrapper
import json
from pathlib import Path
import tempfile
import unittest

from scripts import queue_recovery as app, queue_summary as queue

FIXTURES = Path(__file__).parent / 'fixtures'
BEFORE = FIXTURES / 'queue-before-v1.json'
AFTER = FIXTURES / 'queue-reopened-v1.json'


def snapshot(jobs: list[dict]) -> dict:
    data = json.loads(BEFORE.read_bytes())
    data['jobs'] = jobs
    counts = dict.fromkeys(queue.STATES, 0)
    for job in jobs:
        counts[job['state']] += 1
    data['counts'] = counts
    return data


def swapped(after: dict) -> dict:
    jobs = deepcopy(after['jobs'])
    jobs[1]['state'], jobs[3]['state'] = jobs[3]['state'], jobs[1]['state']
    jobs[1]['attempts'], jobs[2]['attempts'] = jobs[2]['attempts'], jobs[1]['attempts']
    return snapshot(jobs)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.before = json.loads(BEFORE.read_bytes())
        self.after = json.loads(AFTER.read_bytes())

    def test_projection_matches_shared_rust_descriptions_and_is_repeatable(self):
        original = deepcopy(self.before)
        result = app.diagnose(self.before)
        self.assertEqual(result['outcome'], 'projection')
        self.assertIsNone(result['observed'])
        self.assertIsNone(result['differences'])
        self.assertEqual(result['expected'], queue.summarize_queue(self.after))
        self.assertIs(result['expected']['fifo_head_exhausted'], True)
        self.assertEqual(result['expected']['exhausted_interrupted'], 2)
        self.assertEqual(result['expected']['total_attempts'], 3007)
        self.assertEqual(result['expected']['counts']['interrupted'], 3)
        for previous in (self.before, self.after):
            compared = app.diagnose(previous, self.after)
            self.assertEqual(compared['outcome'], 'consistent')
            self.assertEqual(compared['expected'], compared['observed'])
            self.assertFalse(any(compared['differences'].values()))
        self.assertEqual(self.before, original)
        result['expected']['counts']['running'] = 1
        self.assertEqual(result['before']['counts']['running'], 2)

    def test_swaps_do_not_cancel_out(self):
        result = app.diagnose(self.before, swapped(self.after))
        self.assertEqual(result['expected'], result['observed'])
        self.assertEqual(result['outcome'], 'divergent')
        self.assertEqual(result['differences'], {
            'missing': 0, 'added': 0, 'identity_conflicts': 0,
            'attempts_increased': 1, 'attempts_decreased': 1, 'unexpected_states': 2,
            'unexpected_transitions': [
                dict(previous='running', expected='interrupted', observed='failed', count=1),
                dict(previous='failed', expected='failed', observed='interrupted', count=1),
            ],
        })

    def test_each_of_the_36_state_pairs(self):
        template = self.before['jobs'][1]
        for old in queue.STATES:
            for new in queue.STATES:
                with self.subTest(old=old, new=new):
                    left, right = (snapshot([dict(template, state=s)]) for s in (old, new))
                    result = app.diagnose(left, right)
                    correct = new == ('interrupted' if old == 'running' else old)
                    self.assertEqual(result['outcome'], 'consistent' if correct else 'divergent')
                    self.assertEqual(result['differences']['unexpected_states'], int(not correct))

    def test_missing_added_and_conflicting_jobs_are_disjoint(self):
        jobs = deepcopy(self.after['jobs'])
        jobs[0]['key'] = 'another-key'
        jobs[1].update(adapter_id='another-adapter', attempts=50, state='failed')
        jobs[2]['id'] = 8
        report = app.diagnose(self.before, snapshot(jobs))
        self.assertEqual(report['outcome'], 'divergent')
        differences = report['differences']
        self.assertEqual((differences['missing'], differences['added']), (1, 1))
        self.assertEqual(differences['identity_conflicts'], 2)
        self.assertEqual(differences['attempts_increased'], 0)
        self.assertEqual(differences['unexpected_states'], 0)

    def test_single_differences_are_sufficient(self):
        for edit in (dict(attempts=1), dict(attempts=3), dict(key='other-key'),
                     dict(adapter_id='other-adapter'), dict(state='running')):
            with self.subTest(edit=edit):
                after = deepcopy(self.after['jobs'])
                after[1].update(edit)
                self.assertEqual(app.diagnose(self.before, snapshot(after))['outcome'], 'divergent')
        empty = snapshot([])
        self.assertEqual(app.diagnose(empty, self.after)['differences']['added'], 9)
        self.assertEqual(app.diagnose(self.before, empty)['differences']['missing'], 9)
        self.assertEqual(app.diagnose(empty, empty)['outcome'], 'consistent')
        self.assertIsNone(app.diagnose(empty)['expected']['fifo_head_exhausted'])

    def test_rejects_invalid_descriptions_and_authority_on_either_side(self):
        for invalid in (dict(execution_authorized=True), dict(review_verified=1),
                        dict(schema_version=True), dict(unknown=0), dict(counts={}),
                        dict(jobs=self.before['jobs'][::-1])):
            broken = {**self.before, **invalid}
            for args in ((broken,), (broken, self.after), (self.before, broken)):
                with self.assertRaises(ValueError):
                    app.diagnose(*args)
        with self.assertRaises(ValueError):
            app.diagnose(self.before, synthetic=1)

    def test_privacy_authority_and_static_html_for_every_outcome(self):
        for other in (None, self.after, swapped(self.after)):
            result = app.diagnose(self.before, other, synthetic=True)
            for flag in ('snapshot_verified', 'recovery_verified', 'same_queue_verified',
                         'chronology_verified', 'review_verified', 'execution_authorized'):
                self.assertIs(result[flag], False)
            for kind in ('json', 'html'):
                payload = app.render(result, kind)
                for private in (b'sample-', b'fixture-adapter', b'other-adapter', b'9007199254740991'):
                    self.assertNotIn(private, payload)
                self.assertEqual(payload, app.render(result, kind))
            text = app.render(result, 'html').decode('utf-8')
            self.assertIn('Exemplo sintético', text)
            self.assertIn("default-src 'none'", text)
            style = text.split('<style>')[1].split('</style>')[0]
            pin = b64encode(sha256(style.encode('utf-8')).digest()).decode('ascii')
            self.assertIn("style-src 'sha256-" + pin + "'", text)
            for unsafe in ('<script', 'http://', 'https://', 'href=', 'src=', '<form'):
                self.assertNotIn(unsafe, text)
            self.assertEqual(text.count('scope="row"'), 7)
            self.assertEqual(text.count('scope="col"'), 3 if other is None else 4)

    def test_capacity_and_bounds(self):
        template = self.before['jobs'][1]
        jobs = [dict(template, id=i+1, key=f'job-{i}', attempts=queue.MAX_ATTEMPTS)
                for i in range(queue.MAX_JOBS)]
        left = snapshot(jobs)
        right = snapshot([dict(j, state='interrupted') for j in jobs])
        report = app.diagnose(left, right)
        self.assertEqual(report['outcome'], 'consistent')
        self.assertEqual(report['expected']['exhausted_interrupted'], queue.MAX_JOBS)
        self.assertLess(len(app.render(report, 'html')), app.MAX_REPORT_BYTES)
        with self.assertRaises(ValueError):
            app.diagnose(snapshot([*jobs, dict(template, id=queue.MAX_JOBS+1)]))
        with self.assertRaises(ValueError):
            app.render(report, 'text')

    def test_cli_writes_and_reproduces_without_masking_divergence(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            altered = root / 'altered.json'
            altered.write_text(json.dumps(swapped(self.after)), encoding='utf-8')
            for name, path, status in (('preview', None, 0), ('match', AFTER, 0),
                                       ('difference', altered, 3)):
                for kind in ('json', 'html'):
                    args = ['--before', str(BEFORE), '--format', kind, '--synthetic']
                    if path is not None:
                        args.extend(['--after', str(path)])
                    out = root / f'{name}.{kind}'
                    with self.subTest(name=name, kind=kind), redirect_stderr(StringIO()) as errors:
                        self.assertEqual(app.main([*args, '--output', str(out)]), status)
                        original = out.read_bytes()
                        self.assertEqual(app.main([*args, '--output', str(out)]), 1)
                        self.assertEqual(out.read_bytes(), original)
                        with TextIOWrapper(BytesIO(), encoding='utf-8') as target, redirect_stdout(target):
                            self.assertEqual(app.main([*args, '--verify', str(out)]), status)
                        out.write_bytes(original + b' ')
                        self.assertEqual(app.main([*args, '--verify', str(out)]), 2)
                        self.assertNotIn(str(root), errors.getvalue())
                        self.assertEqual(out.read_bytes(), original + b' ')

    def test_cli_invalid_earlier_input_stops_before_missing_second_file(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stderr(StringIO()):
            root = Path(folder)
            first, out = root / 'bad.json', root / 'missing'
            first.write_bytes(b'{}')
            args = ['--before', str(first), '--after', str(root / 'absent'), '--output', str(out)]
            self.assertEqual(app.main(args), 2)
            self.assertFalse(out.exists())
            args[1] = str(BEFORE)
            self.assertEqual(app.main(args), 1)
            self.assertFalse(out.exists())

    def test_cli_never_treats_invalid_after_as_projection(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stderr(StringIO()):
            root = Path(folder)
            second, out = root / 'after.json', root / 'out'
            args = ['--before', str(BEFORE), '--after', str(second), '--output', str(out)]
            duplicate = AFTER.read_bytes().replace(b'{"schema_version":1,', b'{"schema_version":1,"schema_version":1,')
            for raw in (b'null', b'[]', b'{}', b'NaN', b'\xff', duplicate,
                        b'['*2000 + b']'*2000, b' '*(queue.MAX_QUEUE_INPUT+1)):
                second.write_bytes(raw)
                self.assertEqual(app.main(args), 2)
                self.assertFalse(out.exists())
            report = root / 'report.html'
            report.write_bytes(b' '*(app.MAX_REPORT_BYTES+1))
            self.assertEqual(app.main(['--before', str(BEFORE), '--verify', str(report)]), 2)
