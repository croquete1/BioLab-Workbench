"""Provas diferenciais dos limites necessários de agregados de filas."""
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from scripts import a2_verify, queue_aggregate_contract, queue_compare, queue_summary, queue_verify

ROOT = Path(__file__).resolve().parents[1]
M = queue_summary.MAX_ATTEMPTS


def job(index, state, attempts, key=None):
    return {'id': index, 'key': key or f'private-job-{index}',
            'adapter_id': 'private-adapter', 'state': state, 'attempts': attempts}


def snapshot(jobs):
    counts = dict.fromkeys(queue_summary.STATES, 0)
    for row in jobs:
        counts[row['state']] += 1
    return {'schema_version': 1, 'format_valid': True, 'jobs': jobs,
            'counts': counts, 'execution_authorized': False, 'review_verified': False}


def compare(old, new):
    return queue_compare.compare_snapshots(snapshot(old), snapshot(new))


def encode(data):
    return json.dumps(data, sort_keys=True).encode('utf-8')


class QueueVerifyTests(unittest.TestCase):
    def assert_valid(self, data, kind='comparison'):
        self.assertEqual(queue_verify.verify(encode(data), kind), data)

    def test_all_single_record_state_attempt_boundary_pairs(self):
        cases = [(state, attempts) for state in queue_summary.STATES
                 for attempts in (0, 1, 2, M - 1, M)
                 if attempts or state not in queue_summary.NEEDS_ATTEMPT]
        for (old_state, old_attempts), (new_state, new_attempts) in itertools.product(cases, repeat=2):
            projection = compare([job(1, old_state, old_attempts)],
                                 [job(1, new_state, new_attempts)])
            self.assert_valid(projection)
            # Confrontar as três declarações possíveis com a diferença exata.
            actual = ('attempts_increased' if new_attempts > old_attempts else
                      'attempts_decreased' if new_attempts < old_attempts else 'attempts_unchanged')
            for declared in ('attempts_increased', 'attempts_decreased', 'attempts_unchanged'):
                if declared == actual:
                    continue
                changed = dict(projection, **dict.fromkeys(
                    ('attempts_increased', 'attempts_decreased', 'attempts_unchanged'), 0))
                changed[declared] = 1
                queue_aggregate_contract.validate_comparison_structure(changed)
                with self.assertRaises(ValueError):
                    queue_verify.verify(encode(changed), 'comparison')

    def test_unmatched_and_exhaustion_contradictions(self):
        # O lado não correspondente tem de conter o esgotado: não explica
        # um aumento nas tentativas do único registo correspondente.
        old = [job(1, 'queued', 0), job(2, 'queued', M)]
        new = [job(1, 'queued', 0), job(3, 'queued', M)]
        projection = compare(old, new)
        self.assert_valid(projection)
        # Com a cabeça FIFO não esgotada, existe ambiguidade na identidade
        # dos esgotados; usar estados distintos para fixar a sua contribuição.
        old = [job(1, 'failed', 1), job(2, 'queued', M)]
        new = [job(1, 'failed', 1), job(3, 'queued', M)]
        projection = compare(old, new)
        self.assert_valid(projection)
        changed = dict(projection, attempts_increased=1, attempts_unchanged=0)
        queue_aggregate_contract.validate_comparison_structure(changed)
        with self.assertRaises(ValueError):
            queue_verify.verify(encode(changed), 'comparison')

    def test_exhaustion_cannot_disappear_without_a_decrease(self):
        old = [job(1, 'queued', M), job(2, 'queued', 0)]
        new = [job(1, 'queued', M // 2), job(2, 'queued', M // 2)]
        # Os totais coincidem, mas uma tentativa esgotada desaparece.
        # Inclui os dois sentidos, mudança de estado e uma tarefa não correspondente.
        cases = [
            (old, new), (new, old),
            (old, [job(1, 'interrupted', M // 2), job(2, 'queued', M // 2)]),
            (old + [job(3, 'queued', M)], new),
            (new, old + [job(3, 'queued', M)]),
            (old + [job(3, 'queued', M)], new + [job(3, 'queued', M, 'other-key')]),
        ]
        for left, right in cases:
            valid = compare(left, right)
            self.assert_valid(valid)
            bad = dict(valid, attempts_increased=0, attempts_decreased=0,
                       attempts_unchanged=valid['matched'])
            queue_aggregate_contract.validate_comparison_structure(bad)
            with self.subTest(left=left, right=right):
                with self.assertRaises(ValueError):
                    queue_verify.verify(encode(bad), 'comparison')
                with self.assertRaises(ValueError):
                    a2_verify.validate_queue_comparison(bad)
        # A mudança de estado pode ocultar a exaustão; não recusar sem prova.
        self.assert_valid(compare(old, [job(1, 'failed', M), job(2, 'cancelled', 0)]))
        self.assert_valid(compare(old, [job(2, 'queued', 0)]))
        self.assert_valid(compare([job(2, 'queued', 0)], old))
        self.assert_valid(compare(old, [job(1, 'queued', M, 'other-key'), job(2, 'queued', 0)]))

    def test_fifo_head_exhaustion_requires_a_change_if_membership_is_fixed(self):
        old = [job(1, 'queued', M), job(2, 'queued', 0)]
        new = [job(1, 'queued', 0), job(2, 'queued', M)]
        for left, right in ((old, new), (new, old)):
            valid = compare(left, right)
            self.assert_valid(valid)
            bad = dict(valid, attempts_increased=0, attempts_decreased=0, attempts_unchanged=2)
            queue_aggregate_contract.validate_comparison_structure(bad)
            with self.subTest(left=left), self.assertRaises(ValueError):
                queue_verify.verify(encode(bad), 'comparison')
        # A cabeça pode mudar mesmo sem variar tentativas, se a pertença mudar.
        self.assert_valid(compare(old, [job(1, 'failed', M), job(2, 'queued', 0)]))
        self.assert_valid(compare(old, [job(2, 'queued', 0)]))
        self.assert_valid(compare(old, [job(1, 'queued', 0, 'different-key'), job(2, 'queued', 0)]))

    def test_exhaustion_limits_direction_counts(self):
        for before, after, inc, dec in (
                ([M, 0], [M, 2], 2, 0),
                ([0, M], [M, 2], 1, 0),
                ([0, M, M, 1], [M, 2, M - 1, 1], 1, 1)):
            for a, b, up, down in ((before, after, inc, dec), (after, before, dec, inc)):
                def rows(values):
                    return [job(i, 'queued' if i <= 2 else 'interrupted', value)
                            for i, value in enumerate(values, 1)]
                with self.subTest(a=a, b=b):
                    valid = compare(rows(a), rows(b))
                    self.assert_valid(valid)
                    bad = dict(valid, attempts_increased=up, attempts_decreased=down,
                               attempts_unchanged=len(a) - up - down)
                    queue_aggregate_contract.validate_comparison_structure(bad)
                    with self.assertRaises(ValueError):
                        queue_verify.verify(encode(bad), 'comparison')

    def test_exhaustion_cannot_be_preserved_in_an_unreachable_state(self):
        def rows(values):
            return [job(index, state, attempts)
                    for index, (state, attempts) in enumerate(values, 1)]
        old = rows([('queued', 0), ('queued', M), ('failed', 1)])
        new = rows([('interrupted', M - 2), ('interrupted', M - 2), ('cancelled', 2)])
        # Os estados de destino dos dois queued não permitem conservar MAX.
        # Um esgotado potencial noutro estado não pode compensar a perda.
        union_old = rows([('interrupted', M), ('cancelled', M - 1), ('interrupted', 2),
                          ('queued', 1), ('queued', M), ('failed', 2), ('cancelled', 1)])
        union_new = rows([('interrupted', M - 1), ('cancelled', M), ('interrupted', M - 2),
                          ('queued', 0), ('interrupted', 1), ('queued', M - 2), ('failed', M)])
        cases = (
            (old, new, dict(attempts_increased=2, attempts_decreased=0, attempts_unchanged=1)),
            (new, old, dict(attempts_increased=0, attempts_decreased=2, attempts_unchanged=1)),
            # Cada conjunto isolado obriga a uma diminuição; em conjunto
            # obrigam a duas, não se pode contar a mesma diminuição duas vezes.
            (union_old, union_new, dict(attempts_increased=4, attempts_decreased=1, attempts_unchanged=2)),
            (union_new, union_old, dict(attempts_increased=1, attempts_decreased=4, attempts_unchanged=2)),
        )
        for before, after, wrong_directions in cases:
            valid = compare(before, after)
            self.assert_valid(valid)
            bad = dict(valid, **wrong_directions)
            queue_aggregate_contract.validate_comparison_structure(bad)
            with self.subTest(before=before, after=after):
                with self.assertRaises(ValueError):
                    queue_verify.verify(encode(bad), 'comparison')
                with self.assertRaises(ValueError):
                    a2_verify.validate_queue_comparison(bad)
        self.assert_valid(compare(old, rows([('interrupted', 1), ('failed', M), ('cancelled', 1)])))
        self.assert_valid(compare(old, rows([('queued', 0)])))

    def test_matched_exhaustion_bounds_contain_exact_synthetic_counts(self):
        rng = random.Random(2381)
        for _ in range(1200):
            def side():
                rows = []
                for index in sorted(rng.sample(range(1, 21), rng.randrange(21))):
                    state = rng.choice(queue_summary.STATES)
                    attempts = rng.choice((0, 1, 2, M - 1, M))
                    if state in queue_summary.NEEDS_ATTEMPT:
                        attempts = max(1, attempts)
                    rows.append(job(index, state, attempts, f'fixture-{index}-{rng.randrange(2)}'))
                return rows
            old, new = side(), side()
            projection = compare(old, new)
            left, right = ({r['id']: r for r in rows} for rows in (old, new))
            shared = [i for i in left.keys() & right.keys() if left[i]['key'] == right[i]['key']]
            for name, rows in (('previous', left), ('current', right)):
                exact = sum(rows[i]['attempts'] == M for i in shared)
                lower, upper = queue_aggregate_contract._matched_exhaustion_bounds(projection, name)
                self.assertLessEqual(lower, exact)
                self.assertLessEqual(exact, upper)
                # O limite por estados de destino nunca ultrapassa a perda
                # (ou ganho na orientação inversa) efetivamente observada.
                direction = 'attempts_decreased' if name == 'previous' else 'attempts_increased'
                self.assertLessEqual(queue_aggregate_contract._reachable_exhaustion_loss(projection, name),
                                     projection[direction])
            self.assert_valid(projection)

    def test_magnitude_and_conflict_bounds(self):
        # Dois aumentos exigem uma diferença de pelo menos duas tentativas.
        projection = compare([job(1, 'failed', 1), job(2, 'failed', 1)],
                             [job(1, 'failed', 2), job(2, 'failed', 1)])
        changed = dict(projection, attempts_increased=2, attempts_unchanged=0)
        queue_aggregate_contract.validate_comparison_structure(changed)
        with self.assertRaises(ValueError):
            queue_verify.verify(encode(changed), 'comparison')
        # Um conflito não é um par correspondente e pode mudar os totais.
        projection = compare([job(1, 'failed', 1), job(2, 'interrupted', M)],
                             [job(1, 'failed', 1), job(2, 'queued', 0, 'different-key')])
        self.assert_valid(projection)
        changed = dict(projection, attempts_decreased=1, attempts_unchanged=0)
        queue_aggregate_contract.validate_comparison_structure(changed)
        with self.assertRaises(ValueError):
            queue_verify.verify(encode(changed), 'comparison')

    def test_random_and_maximum_valid_projections(self):
        rng = random.Random(243)
        for _ in range(500):
            def side():
                jobs = []
                for index in sorted(rng.sample(range(1, 81), rng.randrange(81))):
                    state = rng.choice(queue_summary.STATES)
                    attempts = rng.choice((0, 1, 2, M - 1, M))
                    if state in queue_summary.NEEDS_ATTEMPT:
                        attempts = max(1, attempts)
                    jobs.append(job(index, state, attempts, f'fixture-{index}-{rng.randrange(2)}'))
                return jobs
            self.assert_valid(compare(side(), side()))
        self.assert_valid(compare([], []))
        self.assert_valid(compare([], [job(1, 'queued', M)]))
        old = [job(i, 'failed', 1) for i in range(1, queue_summary.MAX_JOBS + 1)]
        new = [job(i, 'succeeded', M) for i in range(1, queue_summary.MAX_JOBS + 1)]
        self.assert_valid(compare(old, new))
        self.assert_valid(queue_summary.summarize_queue(snapshot(new)), 'summary')

    def test_direction_bounds_reject_impossible_state_floors(self):
        low = [job(1, 'failed', 1), job(2, 'succeeded', 1)]
        high = [job(1, 'failed', M), job(2, 'succeeded', 2)]
        cases = (
            (compare(low, low), {'attempts_increased': 1, 'attempts_decreased': 1,
                                 'attempts_unchanged': 0}),
            (compare(low, high), {'attempts_increased': 1, 'attempts_unchanged': 1}),
            (compare(high, low), {'attempts_decreased': 1, 'attempts_unchanged': 1}),
            (compare([job(1, 'queued', 0), job(2, 'failed', 1)],
                     [job(1, 'failed', 1), job(2, 'cancelled', 0)]),
             {'attempts_increased': 0, 'attempts_decreased': 0, 'attempts_unchanged': 2}),
        )
        for valid, changes in cases:
            self.assert_valid(valid)
            bad = dict(valid, **changes)
            queue_aggregate_contract.validate_comparison_structure(bad)
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    queue_verify.verify(encode(bad), 'comparison')
                with self.assertRaises(ValueError):
                    a2_verify.validate_queue_comparison(bad)
        # Estados com mínimo zero permitem de facto uma diferença de 1000.
        self.assert_valid(compare([job(1, 'cancelled', 0)], [job(1, 'failed', M)]))
        self.assert_valid(compare([job(1, 'failed', M)], [job(1, 'cancelled', 0)]))

    def test_direction_bounds_accept_exhaustive_two_pair_boundaries(self):
        cases = [(state, attempts) for state in ('queued', 'failed')
                 for attempts in (0, 1, 2, M - 1, M)
                 if attempts or state not in queue_summary.NEEDS_ATTEMPT]
        for first, second, third, fourth in itertools.product(cases, repeat=4):
            value = compare([job(1, *first), job(2, *second)],
                            [job(1, *third), job(2, *fourth)])
            queue_aggregate_contract.validate_queue_comparison(value)

    def test_direction_capacity_rejects_forced_and_overlapping_pairs(self):
        fixed = [job(1, 'queued', M), job(2, 'failed', 1)]
        flexible = [job(1, 'queued', M), job(2, 'queued', M),
                    job(3, 'failed', 10), job(4, 'failed', 10)]
        cases = (
            (compare(fixed, fixed), dict(attempts_increased=1, attempts_decreased=1,
                                         attempts_unchanged=0)),
            (compare(fixed, [job(1, 'queued', M - 1), job(2, 'failed', 2)]),
             dict(attempts_increased=0, attempts_decreased=0, attempts_unchanged=2)),
            # Cada sentido cabe isoladamente nos dois pares flexíveis,
            # mas três alterações não cabem na sua união.
            (compare(flexible, flexible), dict(attempts_increased=2, attempts_decreased=1,
                                               attempts_unchanged=1)),
        )
        for valid, changes in cases:
            self.assert_valid(valid)
            bad = dict(valid, **changes)
            queue_aggregate_contract.validate_comparison_structure(bad)
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    queue_verify.verify(encode(bad), 'comparison')
                with self.assertRaises(ValueError):
                    a2_verify.validate_queue_comparison(bad)

    def test_direction_capacity_accepts_mixed_exhaustion_and_unmatched(self):
        cases = [('queued', 0), ('queued', M - 1), ('queued', M),
                 ('interrupted', 1), ('interrupted', M), ('failed', 2)]
        for first, second, third, fourth in itertools.product(cases, repeat=4):
            old = [job(1, *first), job(2, *second), job(3, 'queued', M)]
            new = [job(1, *third), job(2, *fourth), job(4, 'interrupted', 1)]
            queue_aggregate_contract.validate_queue_comparison(compare(old, new))

    def test_shared_contract(self):
        self.assertIs(a2_verify.validate_queue_summary,
                      queue_aggregate_contract.validate_queue_summary)
        self.assertIs(a2_verify.validate_queue_comparison,
                      queue_aggregate_contract.validate_queue_comparison)
        data = compare([job(1, 'failed', 1)], [job(1, 'failed', 1)])
        data.update(attempts_increased=1, attempts_unchanged=0)
        queue_aggregate_contract.validate_comparison_structure(data)
        with self.assertRaises(ValueError):
            a2_verify.validate_queue_comparison(data)

    def test_cli_and_invalid_documents(self):
        data = compare([job(1, 'queued', 0)], [job(1, 'failed', 1)])
        corrupt = dict(data, attempts_increased=0, attempts_unchanged=1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-input'
            command = [sys.executable, '-m', 'scripts.queue_verify']
            for kind, raw, code in (
                    ('comparison', encode(data), 0),
                    ('summary', encode(data['current']), 0),
                    ('comparison', encode(corrupt), 2),
                    ('summary', encode(data), 2),
                    ('comparison', b'null', 2),
                    ('comparison', b'{"a":1,"a":2}', 2),
                    ('comparison', b'{"a":NaN}', 2),
                    ('comparison', b' ' * (queue_verify.MAX_INPUT + 1), 2),
                    ('comparison', None, 1)):
                if raw is None:
                    path.unlink()
                else:
                    path.write_bytes(raw)
                result = subprocess.run(command + [kind, str(path)], cwd=ROOT,
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertEqual(result.stdout, b'')
                else:
                    self.assertTrue(result.stdout)
                    self.assertEqual(result.stderr, b'')
                self.assertNotIn(b'private-', result.stdout + result.stderr)
