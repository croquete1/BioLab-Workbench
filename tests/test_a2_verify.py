"""Provas da consistência declarativa A2 sem revalidar observações originais."""
import copy
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from scripts import (a2_verify, demo_panel, metadata_package, metadata_report,
                     package_verify, queue_compare, queue_summary)
from scripts.package_format import build_stored_package, MAX_PACKAGE_BYTES

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def snapshot(jobs):
    counts = dict.fromkeys(queue_summary.STATES, 0)
    for job in jobs:
        counts[job['state']] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
            'counts': counts, 'execution_authorized': False, 'review_verified': False}


def job(i, state, attempts, key=None):
    return {'id': i, 'key': key or f'private-{i}', 'adapter_id': 'private-adapter',
            'state': state, 'attempts': attempts}


def inputs():
    envelope = {'schema_version': 1,
                'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
                'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
                'inventory': demo_panel.fixture_inventory()}
    previous = snapshot([job(1, 'queued', 0), job(2, 'running', 1),
                         job(3, 'interrupted', 1000), job(4, 'failed', 1)])
    current = snapshot([job(1, 'queued', 1000), job(2, 'succeeded', 1),
                        job(3, 'interrupted', 999, 'changed'), job(5, 'cancelled', 0)])
    exchange = {'schema_version': 1, 'format_valid': True, 'pair_count': 2,
                'ok': 1, 'rejected': 1, 'request_payload_bytes': 9, 'response_payload_bytes': 4,
                'transport_verified': False, 'artifact_verified': False,
                'execution_authorized': False, 'review_verified': False}
    return encode(envelope), {
        'queue_payload': encode(current), 'previous_queue_payload': encode(previous),
        'adapter_payload': (FIXTURES / 'adapter-describe-v1.json').read_bytes(),
        'exchange_payload': encode(exchange)}


class A2VerifyTests(unittest.TestCase):
    def test_real_producer_optional_combinations(self):
        envelope, options = inputs()
        for selected in ({}, {'queue_payload': options['queue_payload']}, options,
                         {'exchange_payload': options['exchange_payload']}):
            with self.subTest(options=tuple(selected)):
                raw = metadata_report.parse_report(envelope, **selected)
                model = a2_verify.verify_json(raw)
                self.assertEqual(model, json.loads(raw))
                package = metadata_report.parse_report(envelope, output_format='zip', **selected)
                a2_verify.verify_zip(package)
                self.assertNotIn(b'private-adapter', raw)

    def test_recalculated_hashes_do_not_prove_consistency(self):
        from unittest.mock import patch

        envelope, options = inputs()
        raw = metadata_report.parse_report(envelope, **options)
        html = metadata_report.parse_report(envelope, output_format='html', **options)
        for contents in (
                {'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
                 'relatorio.json': raw, 'relatorio.html': html + b'<!-- altered -->'},
                {'LEIA-ME.txt': b'altered', 'relatorio.json': raw, 'relatorio.html': html},
                {'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
                 'relatorio.json': raw + b' ', 'relatorio.html': html}):
            package = build_stored_package('metadata', contents)
            package_verify.verify_package(package, 'metadata')
            with self.assertRaises(ValueError):
                a2_verify.verify_zip(package)
        # Nem sequer renderizar HTML se falhar a verificação estrutural.
        with patch.object(a2_verify, 'render_report') as render:
            with self.assertRaises(ValueError):
                a2_verify.verify_zip(b'not a package')
            render.assert_not_called()

    def test_rejects_nested_inconsistencies(self):
        envelope, options = inputs()
        model = json.loads(metadata_report.parse_report(envelope, **options))
        changes = (
            (('review_verified',), True),
            (('schema_version',), True),
            (('inventory_summary',), None),
            (('references', 'references', 0, 'sha256'), 'c' * 64),
            (('adapter', 'execution_authorized'), True),
            (('exchange_summary', 'request_payload_bytes'), 3),
            (('queue_summary', 'job_count'), 5),
            (('queue_summary', 'total_attempts'), 0),
            (('queue_summary', 'fifo_head_exhausted'), False),
            (('queue_summary', 'exhausted_interrupted'), 2),
            (('queue_comparison', 'matched'), 1),
            (('queue_comparison', 'state_changed'), 2),
            (('queue_comparison', 'attempts_unchanged'), 0),
            (('queue_comparison', 'state_pairs', 'queued', 'queued'), 0),
            (('queue_comparison', 'only_current', 'cancelled'), 0),
            (('queue_comparison', 'conflicts_previous', 'interrupted'), 0),
            (('queue_comparison', 'current', 'total_attempts'), 1999),
        )
        for path, value in changes:
            altered = copy.deepcopy(model)
            target = altered
            for key in path[:-1]:
                target = target[key]
            # bool e int podem ser iguais em Python, mas não no contrato JSON.
            self.assertNotEqual(encode(target[path[-1]]), encode(value))
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                a2_verify.verify_json(encode(altered))
        for key in ('queue_summary', 'inventory_summary'):
            altered = dict(model)
            del altered[key]
            with self.assertRaises(ValueError):
                a2_verify.verify_json(encode(altered))
        altered = dict(model, private_extra='private-token')
        with self.assertRaises(ValueError):
            a2_verify.verify_json(encode(altered))

    def test_invalid_aggregate_with_matching_html_and_recalculated_hashes(self):
        envelope, options = inputs()
        model = json.loads(metadata_report.parse_report(envelope, **options))
        model['queue_comparison']['matched'] += 1
        package = build_stored_package('metadata', {
            'LEIA-ME.txt': metadata_package.INSTRUCTIONS.encode('utf-8'),
            'relatorio.json': encode(model),
            'relatorio.html': a2_verify.render_report(model).encode('utf-8'),
        })
        package_verify.verify_package(package, 'metadata')
        with self.assertRaises(ValueError):
            a2_verify.verify_zip(package)

    def test_attempt_contradiction_rejected_in_json_zip_and_comparison(self):
        from scripts import a2_compare, queue_aggregate_contract

        envelope, _ = inputs()
        options = {
            'previous_queue_payload': encode(snapshot([job(1, 'failed', 1)])),
            'queue_payload': encode(snapshot([job(1, 'failed', 1)])),
            'structured_inventory': True,
        }
        original = metadata_report.parse_report(envelope, **options)
        valid = a2_verify.verify_json(original)
        model = copy.deepcopy(valid)
        comparison = model['queue_comparison']
        comparison.update(attempts_increased=1, attempts_unchanged=0)
        # A estrutura e todos os totais individuais continuam coerentes.
        queue_aggregate_contract.validate_comparison_structure(comparison)
        with self.assertRaises(ValueError):
            a2_verify.verify_json(encode(model))
        package = metadata_package.build_package(
            encode(model), a2_verify.render_report(model).encode('utf-8'))
        package_verify.verify_package(package, 'metadata')
        with self.assertRaises(ValueError):
            a2_verify.verify_zip(package)
        with tempfile.TemporaryDirectory() as directory:
            previous = Path(directory) / 'previous.json'
            current = Path(directory) / 'current.zip'
            previous.write_bytes(original)
            current.write_bytes(package)
            with self.assertRaises(ValueError):
                a2_compare.compare_files(previous, current, previous_kind='json',
                                         current_kind='zip')

    def test_random_projections_from_queue_producer(self):
        rng = random.Random(229)
        states = queue_summary.STATES
        for _ in range(500):
            def side():
                ids = sorted(rng.sample(range(1, 81), rng.randrange(81)))
                jobs = []
                for i in ids:
                    state = rng.choice(states)
                    attempts = rng.choice((0, 1, 2, 999, 1000))
                    if state in queue_summary.NEEDS_ATTEMPT:
                        attempts = max(1, attempts)
                    jobs.append(job(i, state, attempts, f'fixture-{i}-{rng.randrange(2)}'))
                return snapshot(jobs)
            previous, current = side(), side()
            projection = queue_compare.compare_snapshots(previous, current)
            a2_verify.validate_queue_comparison(projection)
            # Alterar uma contagem sem alterar os restantes agregados.
            corrupt = copy.deepcopy(projection)
            corrupt['matched'] += 1
            with self.assertRaises(ValueError):
                a2_verify.validate_queue_comparison(corrupt)

    def test_queue_summary_boundaries(self):
        cases = ([], [job(1, 'queued', 0)], [job(1, 'queued', 1000)],
                 [job(1, 'queued', 0), job(2, 'queued', 1000)],
                 [job(1, 'interrupted', 1)], [job(1, 'interrupted', 999)],
                 [job(1, 'interrupted', 1000)],
                 [job(i, 'failed', 1000) for i in range(1, queue_summary.MAX_JOBS + 1)])
        for jobs in cases:
            summary = queue_summary.summarize_queue(snapshot(jobs))
            a2_verify.validate_queue_summary(summary)
        for payload in (b'null', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff',
                        b' ' * (MAX_PACKAGE_BYTES + 1)):
            with self.assertRaises(ValueError):
                a2_verify.verify_json(payload)

    def test_cli_codes_and_no_disclosure(self):
        envelope, options = inputs()
        raw = metadata_report.parse_report(envelope, **options)
        package = metadata_report.parse_report(envelope, output_format='zip', **options)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-path'
            for kind, content, code in (('json', raw, 0), ('zip', package, 0),
                                        ('json', b'{"private-token":true}', 2),
                                        ('zip', b'bad', 2), ('json', None, 1)):
                if content is None:
                    path.unlink()
                else:
                    path.write_bytes(content)
                result = subprocess.run([sys.executable, '-m', 'scripts.a2_verify',
                                         kind, str(path)], cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertEqual(result.stdout, b'')
                else:
                    self.assertTrue(result.stdout)
                    self.assertEqual(result.stderr, b'')
                self.assertNotIn(b'private-', result.stdout + result.stderr)
