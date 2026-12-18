"""Provas da descrição de fila v1 e da projeção sem identidades."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import queue_summary as qs

ROOT = Path(__file__).resolve().parents[1]


def snapshot(jobs):
    counts = dict.fromkeys(qs.STATES, 0)
    for job in jobs:
        counts[job['state']] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
            'counts': counts, 'execution_authorized': False, 'review_verified': False}


def job(job_id, state='queued', attempts=0):
    return {'id': job_id, 'key': f'private-fixture-{job_id}',
            'adapter_id': 'private-adapter', 'state': state, 'attempts': attempts}


def fixture():
    return snapshot([job(2, 'queued', 1000), job(5, 'running', 2),
                     job(7, 'succeeded', 1), job(9, 'failed', 3),
                     job(11, 'cancelled'), job(20, 'interrupted', 1000), job(25)])


def encode(value):
    return json.dumps(value, separators=(',', ':')).encode('utf-8')


class QueueSummaryTests(unittest.TestCase):
    def test_all_states_attempts_and_fifo_head(self):
        report = qs.parse_summary(encode(fixture()))
        self.assertEqual(report, {
            'schema_version': 1, 'job_count': 7,
            'counts': {'queued': 2, 'running': 1, 'succeeded': 1,
                       'failed': 1, 'cancelled': 1, 'interrupted': 1},
            'total_attempts': 2006, 'exhausted_queued': 1,
            'exhausted_interrupted': 1, 'fifo_head_exhausted': True,
            'snapshot_verified': False, 'execution_authorized': False,
            'review_verified': False,
        })
        self.assertNotIn(b'private-', encode(report))
        for jobs, expected in (([], None), ([job(2, 'failed', 1)], None),
                               ([job(2), job(4, 'queued', 1000)], False),
                               ([job(2, 'cancelled'), job(4, 'queued', 1000)], True)):
            with self.subTest(expected=expected, size=len(jobs)):
                self.assertIs(qs.summarize_queue(snapshot(jobs))['fifo_head_exhausted'], expected)

    def test_maximum_queue_and_id_limits(self):
        first = qs.MAX_JOB_ID - qs.MAX_JOBS + 1
        jobs = [job(first + i, 'queued', 1000) for i in range(qs.MAX_JOBS)]
        for i, row in enumerate(jobs):
            row['key'] = f'k-{i:062d}'
            row['adapter_id'] = 'a' * 64
        raw = encode(snapshot(jobs))
        self.assertGreater(len(raw), 1024 * 1024)
        self.assertLessEqual(len(raw), qs.MAX_QUEUE_INPUT)
        report = qs.parse_summary(raw)
        self.assertEqual(report['job_count'], qs.MAX_JOBS)
        self.assertEqual(report['total_attempts'], 10_000_000)
        self.assertEqual(report['exhausted_queued'], qs.MAX_JOBS)
        self.assertIs(report['fifo_head_exhausted'], True)
        jobs.append(job(qs.MAX_JOB_ID))
        with self.assertRaises(ValueError):
            qs.summarize_queue(snapshot(jobs))

    def test_closed_contract_and_inconsistent_counts(self):
        for field, value in (('schema_version', True), ('schema_version', 2),
                             ('format_valid', 1), ('execution_authorized', True),
                             ('review_verified', None), ('extra', 'private'),
                             ('jobs', {}), ('counts', None)):
            with self.subTest(field=field, value=value):
                data = fixture()
                data[field] = value
                with self.assertRaises(ValueError):
                    qs.summarize_queue(data)
        for field, value in (('queued', True), ('failed', 0), ('running', -1),
                             ('extra', 0)):
            data = fixture()
            data['counts'][field] = value
            with self.assertRaises(ValueError):
                qs.summarize_queue(data)
        data = fixture()
        del data['counts']['cancelled']
        with self.assertRaises(ValueError):
            qs.summarize_queue(data)

    def test_job_validation_includes_order_keys_attempts_and_types(self):
        for index, field, value in (
                (0, 'id', 0), (0, 'id', True), (0, 'id', 2.0),
                (1, 'id', 2), (1, 'id', 1), (6, 'id', qs.MAX_JOB_ID + 1),
                (1, 'key', 'private-fixture-2'), (0, 'key', 'A'),
                (0, 'adapter_id', '../fixture'), (0, 'adapter_id', None),
                (0, 'state', 'unknown'), (0, 'state', []),
                (0, 'attempts', True), (0, 'attempts', 1001),
                (0, 'attempts', -1), (0, 'attempts', 1.0),
                (1, 'attempts', 0), (2, 'attempts', 0),
                (3, 'attempts', 0), (5, 'attempts', 0),
                (0, 'extra', 'private')):
            with self.subTest(index=index, field=field, value=value):
                data = fixture()
                data['jobs'][index][field] = value
                with self.assertRaises(ValueError):
                    qs.summarize_queue(data)
        data = fixture()
        data['jobs'].reverse()
        with self.assertRaises(ValueError):
            qs.summarize_queue(data)
        for invalid in (None, {}, []):
            data = fixture()
            data['jobs'][0] = invalid
            with self.assertRaises(ValueError):
                qs.summarize_queue(data)

    def test_adapter_cache_reuses_only_validated_exact_strings(self):
        rows = [job(i) for i in range(1, 41)]
        for index, row in enumerate(rows):
            row['adapter_id'] = 'adapter-a' if index % 2 else 'adapter-b'
        data = snapshot(rows)
        expected = qs.summarize_queue(data)
        with patch.object(qs, 'identity', wraps=qs.identity) as validate:
            self.assertEqual(qs.summarize_queue(data), expected)
            self.assertEqual(validate.call_count, len(rows) + 2)
            # O próximo snapshot tem uma cache nova, não reutiliza resultados.
            self.assertEqual(qs.summarize_queue(data), expected)
            self.assertEqual(validate.call_count, 2 * (len(rows) + 2))

        class StringSubclass(str):
            pass

        for invalid in (StringSubclass('adapter-a'), [], {}, None, True, 1, '../adapter'):
            with self.subTest(invalid=invalid):
                altered = [dict(row) for row in rows]
                altered[-1]['adapter_id'] = invalid
                with self.assertRaises(ValueError):
                    qs.summarize_queue(snapshot(altered))

    def test_small_snapshots_use_direct_validation(self):
        for size in (0, 1, qs.MIN_CACHE_JOBS - 1):
            data = snapshot([job(i + 1) for i in range(size)])
            with self.subTest(size=size), patch.object(qs, 'identity', wraps=qs.identity) as validate:
                self.assertEqual(qs.summarize_queue(data)['job_count'], size)
                self.assertEqual(validate.call_count, 2 * size)

    def test_adapter_cache_bound_and_independent_key_validation(self):
        # Todos os adaptadores após o limite continuam a ser verificados.
        limit = qs.MAX_VALIDATED_ADAPTERS
        rows = [dict(job(i + 1), adapter_id=f'adapter-{i}')
                for i in range(limit + 1)]
        rows += [dict(job(limit + 2), adapter_id='adapter-0'),
                 dict(job(limit + 3), adapter_id=f'adapter-{limit}')]
        data = snapshot(rows)
        with patch.object(qs, 'identity', wraps=qs.identity) as validate:
            expected = qs.summarize_queue(data)
            self.assertEqual(expected['job_count'], len(rows))
            self.assertEqual(validate.call_count, 2 * len(rows))
        self.assertEqual(qs.summarize_queue(data), expected)
        for field, value in (('key', rows[0]['key']), ('adapter_id', 'INVALID')):
            altered = [dict(row) for row in rows]
            altered[-1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                qs.summarize_queue(snapshot(altered))

    def test_optimized_validation_matches_frozen_baseline(self):
        from scripts.benchmark_queue_validation import uncached_summary

        class IntSubclass(int):
            pass

        class DictSubclass(dict):
            pass

        class StrSubclass(str):
            pass

        rows = [job(i + 1, qs.STATES[i % len(qs.STATES)], i % 1000 + 1)
                for i in range(260)]
        for distinct in (1, 32, 129, len(rows)):
            for i, row in enumerate(rows):
                row['adapter_id'] = f'adapter-{i % distinct}'
            data = snapshot(rows)
            self.assertEqual(qs.summarize_queue(data), uncached_summary(data))
            for index in (0, 31, 128, 259):
                for field, invalid in (
                        ('id', IntSubclass(index + 1)), ('id', True), ('id', -1),
                        ('key', 'INVALID'), ('key', []), ('adapter_id', StrSubclass('adapter-0')),
                        ('adapter_id', {}), ('state', StrSubclass('queued')), ('state', []),
                        ('attempts', IntSubclass(1)), ('attempts', True), ('attempts', -1),
                        ('attempts', 1001)):
                    altered = [dict(row) for row in rows]
                    altered[index][field] = invalid
                    invalid_data = snapshot(rows)
                    invalid_data['jobs'] = altered
                    for validate in (uncached_summary, qs.summarize_queue):
                        with self.subTest(distinct=distinct, index=index, field=field,
                                          validator=validate.__name__), self.assertRaises(ValueError):
                            validate(invalid_data)
                invalid_data = snapshot(rows)
                invalid_data['jobs'] = [dict(row) for row in rows]
                invalid_data['jobs'][index] = DictSubclass(rows[index])
                for validate in (uncached_summary, qs.summarize_queue):
                    with self.assertRaises(ValueError):
                        validate(invalid_data)

    def test_payload_boundaries_and_duplicate_json(self):
        raw = encode(fixture())
        padded = raw + b' ' * (qs.MAX_QUEUE_INPUT - len(raw))
        self.assertEqual(qs.parse_summary(padded), qs.parse_summary(raw))
        for payload in (b'', b'null', b'\xff', b'{"a":1,"a":2}', b'{"jobs":NaN}',
                        b'[' * 2000 + b']' * 2000, padded + b' '):
            with self.subTest(length=len(payload)), self.assertRaises(ValueError):
                qs.parse_summary(payload)

    def test_cli_saved_file_and_stdin_and_failure_codes(self):
        raw = encode(fixture())
        command = [sys.executable, '-m', 'scripts.queue_summary']
        def invoke(extra, payload):
            return subprocess.run(command + extra, input=payload, cwd=ROOT,
                                  capture_output=True, timeout=15)
        result = invoke([], raw)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), qs.parse_summary(raw))
        self.assertEqual(result.stderr, b'')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fila privada.json'
            path.write_bytes(raw)
            saved = invoke(['--input', str(path)], b'ignored')
            self.assertEqual(saved.returncode, 0, saved.stderr)
            self.assertEqual(saved.stdout, result.stdout)
            self.assertEqual(saved.stderr, b'')
            for payload, code in ((b'null', 2), (b'{"private":"secret"}', 2),
                                  (b' ' * (qs.MAX_QUEUE_INPUT + 1), 2), (None, 1)):
                if payload is None:
                    path.unlink()
                else:
                    path.write_bytes(payload)
                failed = invoke(['--input', str(path)], raw)
                self.assertEqual(failed.returncode, code, failed.stderr)
                self.assertEqual(failed.stdout, b'')
                self.assertNotIn(b'secret', failed.stderr)
                self.assertNotIn(str(path).encode('utf-8'), failed.stderr)


    def test_explicit_output_preserves_snapshot_and_reports(self):
        raw = encode(fixture())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, target = root / 'fila.json', root / 'resumo.json'
            source.write_bytes(raw)
            for prefix in ([str(ROOT / 'scripts' / 'queue_summary.py')],
                           ['-m', 'scripts.queue_summary']):
                command = [sys.executable, *prefix, '--input', str(source)]
                def run(*extra):
                    return subprocess.run(command + list(extra), cwd=ROOT,
                                          capture_output=True, timeout=15)
                legacy = run()
                self.assertEqual(legacy.returncode, 0, legacy.stderr)
                result = run('--output', str(target))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                self.assertEqual(target.read_bytes(), legacy.stdout)
                self.assertEqual(run('--output', str(source)).returncode, 1)
                self.assertEqual(source.read_bytes(), raw)
                self.assertEqual(run('--output', str(target)).returncode, 1)
                self.assertEqual(target.read_bytes(), legacy.stdout)
                target.unlink()
                source.write_bytes(b'null')
                self.assertEqual(run('--output', str(target)).returncode, 2)
                self.assertEqual(list(root.iterdir()), [source])
                source.write_bytes(raw)


if __name__ == '__main__':
    unittest.main()
