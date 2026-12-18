"""Provas da comparação declarativa de duas filas sem republicar identidades."""
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import queue_compare as qc
from scripts import queue_summary as qs

ROOT = Path(__file__).resolve().parents[1]


def snapshot(jobs):
    counts = dict.fromkeys(qs.STATES, 0)
    for job in jobs:
        counts[job['state']] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
            'counts': counts, 'execution_authorized': False, 'review_verified': False}


def job(job_id, state='queued', attempts=1, key=None, adapter='private-adapter'):
    return {'id': job_id, 'key': key if key is not None else f'private-key-{job_id}',
            'adapter_id': adapter, 'state': state, 'attempts': attempts}


def encode(data):
    return json.dumps(data, separators=(',', ':')).encode('utf-8')


class QueueCompareTests(unittest.TestCase):
    def assert_conservation(self, report):
        pairs = report['state_pairs']
        for state in qs.STATES:
            self.assertEqual(report['previous']['counts'][state],
                             sum(pairs[state].values()) + report['only_previous'][state]
                             + report['conflicts_previous'][state])
            self.assertEqual(report['current']['counts'][state],
                             sum(row[state] for row in pairs.values())
                             + report['only_current'][state] + report['conflicts_current'][state])
        self.assertEqual(report['matched'], sum(sum(row.values()) for row in pairs.values()))
        self.assertEqual(report['identity_conflicts'], sum(report['conflicts_previous'].values()))
        self.assertEqual(report['identity_conflicts'], sum(report['conflicts_current'].values()))
        self.assertEqual(report['matched'], report['state_changed'] + report['state_unchanged'])
        self.assertEqual(report['matched'], report['attempts_increased']
                         + report['attempts_decreased'] + report['attempts_unchanged'])

    def test_equal_counts_hide_changes_and_conflicts(self):
        old = snapshot([job(1, 'queued', 0), job(2, 'running', 3), job(3, 'failed'),
                        job(5, 'cancelled'), job(6, 'interrupted', 4), job(8, 'succeeded')])
        new = snapshot([job(1, 'running', 1), job(2, 'queued', 2),
                        job(3, 'failed', key='different-key'), job(4, 'cancelled'),
                        job(6, 'interrupted', 4), job(8, 'succeeded', adapter='other-adapter')])
        report = qc.parse_comparison(encode(old), encode(new))
        self.assertEqual(old['counts'], new['counts'])
        self.assertEqual(report['matched'], 3)
        self.assertEqual(report['identity_conflicts'], 2)
        self.assertEqual(report['state_changed'], 2)
        self.assertEqual(report['state_unchanged'], 1)
        self.assertEqual(report['attempts_increased'], 1)
        self.assertEqual(report['attempts_decreased'], 1)
        self.assertEqual(report['attempts_unchanged'], 1)
        self.assertEqual(report['state_pairs']['queued']['running'], 1)
        self.assertEqual(report['state_pairs']['running']['queued'], 1)
        self.assertEqual(report['only_previous']['cancelled'], 1)
        self.assertEqual(report['only_current']['cancelled'], 1)
        self.assertEqual(report['conflicts_previous']['failed'], 1)
        self.assertEqual(report['conflicts_current']['succeeded'], 1)
        for flag in ('same_queue_verified', 'chronology_verified',
                     'execution_authorized', 'review_verified'):
            self.assertIs(report[flag], False)
        for token in (b'private-', b'different-key', b'other-adapter'):
            self.assertNotIn(token, encode(report))
        self.assert_conservation(report)

    def test_empty_tails_and_same_key_with_different_id(self):
        empty = snapshot([])
        old = snapshot([job(1, key='same-key'), job(4)])
        new = snapshot([job(2, key='same-key'), job(9)])
        for left, right, matched in ((empty, empty, 0), (empty, old, 0),
                                      (old, empty, 0), (old, new, 0), (old, old, 2)):
            with self.subTest(left=len(left['jobs']), right=len(right['jobs']), matched=matched):
                report = qc.compare_snapshots(left, right)
                self.assertEqual(report['matched'], matched)
                self.assertEqual(report['identity_conflicts'], 0)
                self.assertEqual(sum(report['only_previous'].values()), len(left['jobs']) - matched)
                self.assertEqual(sum(report['only_current'].values()), len(right['jobs']) - matched)
                self.assert_conservation(report)

    def test_every_state_pair_with_independent_oracle(self):
        # Inclui estados que não representam transições legais: a CLI não decide isso.
        for left in qs.STATES:
            for right in qs.STATES:
                report = qc.compare_snapshots(snapshot([job(1, left)]), snapshot([job(1, right)]))
                self.assertEqual(report['state_pairs'][left][right], 1)
                self.assertEqual(report['state_changed'], int(left != right))
                self.assert_conservation(report)

    def test_random_snapshots_against_dictionary_oracle(self):
        rng = random.Random(214)
        for _ in range(500):
            def side():
                return snapshot([job(i, rng.choice(qs.STATES), rng.randrange(1, 1001),
                                     key=f'private-{i}-{rng.randrange(2)}',
                                     adapter=f'private-adapter-{rng.randrange(2)}')
                                 for i in sorted(rng.sample(range(1, 51), rng.randrange(51)))])
            old, new = side(), side()
            left = {j['id']: j for j in old['jobs']}
            right = {j['id']: j for j in new['jobs']}
            shared = left.keys() & right.keys()
            matched = [i for i in shared if (left[i]['key'], left[i]['adapter_id'])
                       == (right[i]['key'], right[i]['adapter_id'])]
            report = qc.compare_snapshots(old, new)
            self.assertEqual(report['matched'], len(matched))
            self.assertEqual(report['identity_conflicts'], len(shared) - len(matched))
            self.assertEqual(sum(report['only_previous'].values()), len(left.keys() - right.keys()))
            self.assertEqual(sum(report['only_current'].values()), len(right.keys() - left.keys()))
            self.assertEqual(report['attempts_increased'],
                             sum(right[i]['attempts'] > left[i]['attempts'] for i in matched))
            self.assertEqual(report['attempts_decreased'],
                             sum(right[i]['attempts'] < left[i]['attempts'] for i in matched))
            self.assertEqual(report['state_changed'],
                             sum(left[i]['state'] != right[i]['state'] for i in matched))
            for source in qs.STATES:
                for target in qs.STATES:
                    self.assertEqual(report['state_pairs'][source][target],
                                     sum(left[i]['state'] == source and right[i]['state'] == target
                                         for i in matched))
            self.assert_conservation(report)

    def test_maximum_snapshots_and_size_limit(self):
        start = qs.MAX_JOB_ID - qs.MAX_JOBS + 1
        left = snapshot([job(i, 'queued', 1000, key=f'k-{i:062d}', adapter='a' * 64)
                         for i in range(start, qs.MAX_JOB_ID + 1)])
        right = snapshot([dict(j, state='interrupted') for j in left['jobs']])
        a, b = encode(left), encode(right)
        self.assertGreater(len(a), 1024 * 1024)
        self.assertLessEqual(len(b), qs.MAX_QUEUE_INPUT)
        report = qc.parse_comparison(a, b)
        self.assertEqual(report['matched'], qs.MAX_JOBS)
        self.assertEqual(report['state_pairs']['queued']['interrupted'], qs.MAX_JOBS)
        self.assert_conservation(report)
        empty = encode(snapshot([]))
        padded = empty + b' ' * (qs.MAX_QUEUE_INPUT - len(empty))
        self.assertEqual(qc.parse_comparison(padded, padded), qc.parse_comparison(empty, empty))
        for previous, current in ((padded + b' ', empty), (empty, padded + b' ')):
            with self.assertRaises(ValueError):
                qc.parse_comparison(previous, current)

    def test_read_comparison_validates_once_and_preserves_order(self):
        old = snapshot([job(1), job(2, 'running')])
        new = snapshot([job(1, 'failed'), job(3)])
        expected = qc.compare_snapshots(old, new)
        events = []
        summarize = qc.summarize_queue
        decode = qc.decode_snapshot

        def read(path, limit):
            self.assertEqual(limit, qs.MAX_QUEUE_INPUT)
            events.append(('read', path))
            return encode(old if path == 'old' else new)

        def validate(data):
            events.append(('validate', data))
            return summarize(data)

        with patch.object(qc, 'read_regular_file', side_effect=read):
            with patch.object(qc, 'summarize_queue', side_effect=validate):
                with patch.object(qc, 'decode_snapshot', wraps=decode) as decoded:
                    self.assertEqual(qc.read_comparison('old', 'new'), expected)
                    self.assertEqual(decoded.call_count, 2)
        self.assertEqual(events, [('read', 'old'), ('validate', old),
                                  ('read', 'new'), ('validate', new)])

    def test_invalid_previous_never_reads_or_decodes_current(self):
        bad = snapshot([job(1)])
        bad['counts']['queued'] = 0
        for invalid in (encode(bad), b'null', b'{"a":1,"a":2}', b'\xff'):
            with self.subTest(invalid=invalid):
                with patch.object(qc, 'read_regular_file', return_value=invalid) as read:
                    with self.assertRaises(ValueError):
                        qc.read_comparison('old', 'new')
                    read.assert_called_once_with('old', qs.MAX_QUEUE_INPUT)
                with patch.object(qc, 'decode_snapshot', wraps=qc.decode_snapshot) as decode:
                    with self.assertRaises(ValueError):
                        qc.parse_comparison(invalid, b'{}')
                    decode.assert_called_once_with(invalid)

    def test_real_maximum_files_match_public_comparison(self):
        left = snapshot([job(i, 'queued', 0) for i in range(1, qs.MAX_JOBS + 1)])
        right = snapshot([job(i, 'failed', 1) for i in range(1, qs.MAX_JOBS + 1)])
        with tempfile.TemporaryDirectory() as directory:
            old, new = (Path(directory) / name for name in ('old', 'new'))
            old.write_bytes(encode(left))
            new.write_bytes(encode(right))
            with patch.object(qc, 'summarize_queue', wraps=qc.summarize_queue) as validate:
                actual = qc.read_comparison(old, new)
                self.assertEqual(validate.call_count, 2)
            self.assertEqual(actual, qc.compare_snapshots(left, right))
            self.assert_conservation(actual)

    def test_invalid_contract_either_side_and_cli(self):
        valid = encode(snapshot([job(1)]))
        bad_counts = snapshot([job(1)])
        bad_counts['counts']['queued'] = 0
        for invalid in (b'null', b'{"a":1,"a":2}', b'\xff', encode(bad_counts)):
            for left, right in ((valid, invalid), (invalid, valid)):
                with self.assertRaises(ValueError):
                    qc.parse_comparison(left, right)
        with tempfile.TemporaryDirectory() as directory:
            old = Path(directory) / 'anterior privado.json'
            new = Path(directory) / 'atual privado.json'
            command = [sys.executable, '-m', 'scripts.queue_compare',
                       '--previous', str(old), '--current', str(new)]

            def invoke():
                return subprocess.run(command, cwd=ROOT, input=b'ignored',
                                      capture_output=True, timeout=15)

            old.write_bytes(valid)
            new.write_bytes(valid)
            result = invoke()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), qc.parse_comparison(valid, valid))
            self.assertEqual(result.stderr, b'')
            for left, right, code in ((valid, b'null', 2), (b'null', None, 2),
                                      (valid, None, 1), (None, valid, 1)):
                for path, data in ((old, left), (new, right)):
                    if data is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_bytes(data)
                result = invoke()
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, b'')
                self.assertNotIn(b'privado', result.stderr)


    def test_explicit_output_preserves_both_snapshots(self):
        left = encode(snapshot([job(1)]))
        right = encode(snapshot([job(1, 'running')]))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old, new, target = (root / name for name in ('old', 'new', 'comparison'))
            old.write_bytes(left)
            new.write_bytes(right)
            for prefix in ([str(ROOT / 'scripts' / 'queue_compare.py')],
                           ['-m', 'scripts.queue_compare']):
                command = [sys.executable, *prefix, '--previous', str(old), '--current', str(new)]
                def run(*extra):
                    return subprocess.run(command + list(extra), cwd=ROOT,
                                          capture_output=True, timeout=15)
                legacy = run()
                self.assertEqual(legacy.returncode, 0, legacy.stderr)
                result = run('--output', str(target))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                self.assertEqual(target.read_bytes(), legacy.stdout)
                for path, expected in ((old, left), (new, right), (target, legacy.stdout)):
                    self.assertEqual(run('--output', str(path)).returncode, 1)
                    self.assertEqual(path.read_bytes(), expected)
                target.unlink()
                new.write_bytes(b'null')
                self.assertEqual(run('--output', str(target)).returncode, 2)
                self.assertEqual(set(root.iterdir()), {old, new})
                new.write_bytes(right)


if __name__ == '__main__':
    unittest.main()
