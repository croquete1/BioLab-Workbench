"""Provas da associação declarativa de medições e observações guardadas."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import benchmark_evidence as evidence, benchmark_suite, demo_panel
from scripts import hardware_summary, nvidia_inventory, nvidia_summary

ROOT = Path(__file__).resolve().parents[1]
REVISION = 'a' * 40


def benchmark(samples=9, median=100):
    cases = []
    for name, _, _, fixed, sizes, operations, p95 in benchmark_suite.plan():
        metrics = {'median_ns': median, 'peak_traced_bytes': 400}
        if p95:
            metrics['p95_ns'] = median if samples == 1 else median + 10
        result = {**fixed, **dict.fromkeys(sizes, 123), 'samples': samples}
        if name == 'input':
            result.update(metrics)
        else:
            result['operations'] = {key: dict(metrics) for key in operations}
        cases.append({'benchmark': name, 'result': result})
    return {'schema_version': 1, 'suite': benchmark_suite.SUITE,
            'revision_declared': REVISION, 'samples': samples,
            'environment': {'python': '3.15.3', 'implementation': 'CPython',
                            'os': 'linux', 'machine': 'x86_64'}, 'cases': cases}


def inputs(root, *, summary=False, with_nvidia=True):
    before = demo_panel.fixture_inventory()
    before['host'] = 'private-host'
    before['graphics']['devices'][0]['name'] = 'private-device'
    after = copy.deepcopy(before)
    after['memory']['available_bytes'] = 1024
    after['cpu']['process_logical_count'] = 2
    for name, data in (('before', before), ('after', after)):
        if summary:
            data = hardware_summary.validate_inventory(data)
        (root / name).write_bytes(evidence.encode(data))
    (root / 'benchmark').write_bytes(evidence.encode(benchmark()))
    options = {'inventory_kind': 'summary' if summary else 'inventory'}
    if with_nvidia:
        (root / 'nv-before').write_bytes(evidence.encode(nvidia_inventory.parse_inventory(
            b'0000:01:00.0,8192,620.70')))
        (root / 'nv-after').write_bytes(evidence.encode(nvidia_inventory.result('unavailable')))
        options.update(nvidia_before=root / 'nv-before', nvidia_after=root / 'nv-after')
    return (root / 'benchmark', root / 'before', root / 'after'), options


class BenchmarkEvidenceTests(unittest.TestCase):
    def test_inventory_and_summary_produce_same_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outputs = []
            for summary in (False, True):
                args, options = inputs(root, summary=summary)
                events = []
                original_read = evidence.read_observation
                original_validate = evidence.validate_observation

                def read(path, kind, nvidia_path):
                    events.append(('read', path))
                    return original_read(path, kind, nvidia_path)

                def validate(observation):
                    events.append(('validate', observation['inventory']['memory']['available_bytes']))
                    return original_validate(observation)

                with (patch.object(evidence, 'read_observation', side_effect=read),
                      patch.object(evidence, 'validate_observation', side_effect=validate)):
                    outputs.append(evidence.assemble(*args, **options))
                self.assertEqual(events, [('read', args[1]), ('validate', 0),
                                          ('read', args[2]), ('validate', 1024)])
                # Se uma projeção não cumprir o contrato fechado, não abrir
                # sequer o ficheiro seguinte.
                invalid = dict(outputs[-1]['before'], unexpected=True)
                with patch.object(evidence, 'read_observation', return_value=invalid) as reader:
                    with self.assertRaises(ValueError):
                        evidence.assemble(*args, **options)
                    reader.assert_called_once_with(args[1], options['inventory_kind'],
                                                   options['nvidia_before'])
            raw = outputs[0]
            self.assertEqual(raw, outputs[1])
            encoded = evidence.encode(raw)
            for private in (b'private-host', b'private-device', b'620.70', b'00000000:01:00.0'):
                self.assertNotIn(private, encoded)
            self.assertEqual(raw['before']['inventory']['memory']['available_bytes'], 0)
            for flag in evidence.FLAGS:
                self.assertIs(raw[flag], False)

    def test_compare_sessions_and_unknowns(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args, options = inputs(root)
            old = evidence.assemble(*args, **options)
            new = copy.deepcopy(old)
            new['benchmark'] = benchmark(median=50)
            new['before']['inventory']['memory']['available_bytes'] = 2048
            result = evidence.compare_evidence(old, new)
            for case in result['measurements']['cases']:
                for measured in case['operations'].values():
                    self.assertEqual(measured['median_speedup'], 2)
            previous = result['previous_session']['inventory']['sections']
            self.assertEqual(previous['memory']['available_bytes'],
                             {'previous': 0, 'current': 1024, 'state': 'changed'})
            self.assertEqual(previous['cpu']['process_logical_count']['current'], 2)
            self.assertEqual(result['between_before']['inventory']['sections']['memory']['available_bytes']['current'],
                             2048)
            row = result['previous_session']['nvidia']['vram_distribution'][0]
            self.assertEqual(row, {'vram_total_bytes': 8192 * 1024**2, 'previous': 1,
                                   'current': None, 'state': 'unknown'})
            self.assertFalse(result['measurement_causality_verified'])
            args, options = inputs(root, with_nvidia=False)
            absent = evidence.assemble(*args, **options)
            self.assertEqual(evidence.compare_evidence(old, absent)['between_before']['nvidia']['presence'],
                             'removed')
            new['benchmark'] = benchmark(samples=3)
            with self.assertRaises(ValueError):
                evidence.compare_evidence(old, new)

    def test_invalid_evidence_and_pairs(self):
        with tempfile.TemporaryDirectory() as directory:
            args, options = inputs(Path(directory))
            data = evidence.assemble(*args, **options)
            for change in (
                    lambda x: x.update(schema_version=True),
                    lambda x: x.update(chronology_verified=True),
                    lambda x: x.update(scope='verified'),
                    lambda x: x['after'].update(nvidia=None),
                    lambda x: x['before']['inventory']['memory'].update(available_bytes=-1),
                    lambda x: x['before']['inventory'].update(host='private'),
                    lambda x: x['before']['nvidia'].update(received_records=True),
                    lambda x: x['benchmark']['cases'].pop(),
                    lambda x: x['benchmark']['cases'][0]['result'].update(median_ns=float('nan'))):
                altered = copy.deepcopy(data)
                change(altered)
                with self.assertRaises(ValueError):
                    evidence.validate_evidence(altered)
            options.pop('nvidia_after')
            with self.assertRaises(ValueError):
                evidence.assemble(*args, **options)

    def test_public_observation_comparisons_reject_invalid_contracts(self):
        with tempfile.TemporaryDirectory() as directory:
            args, options = inputs(Path(directory))
            data = evidence.assemble(*args, **options)
        observed = data['before']
        unavailable = data['after']
        for original in (observed, unavailable):
            for mutate in (
                    lambda x: x.update(private='unexpected'),
                    lambda x: x.pop('nvidia'),
                    lambda x: x['inventory']['memory'].update(available_bytes=-1),
                    lambda x: x['nvidia'].update(received_records=True),
                    lambda x: x['nvidia'].update(device_identity_verified=True),
                    lambda x: x['nvidia'].update(compute_capabilities_verified=True),
                    lambda x: x['nvidia'].update(status='unknown')):
                invalid = copy.deepcopy(original)
                mutate(invalid)
                for previous, current in ((invalid, observed), (observed, invalid)):
                    with self.assertRaises(ValueError):
                        evidence.compare_observations(previous, current)
        for mutate in (
                lambda x: x.update(received_records=True),
                lambda x: x.update(vram_known_records=0),
                lambda x: x['vram_distribution'].append(dict(x['vram_distribution'][0])),
                lambda x: x['vram_distribution'][0].update(records=2),
                lambda x: x.update(device_identity_verified=True)):
            invalid = copy.deepcopy(observed['nvidia'])
            mutate(invalid)
            for previous, current in ((invalid, None), (None, invalid)):
                with self.assertRaises(ValueError):
                    evidence.compare_nvidia(previous, current)

    def test_observation_comparison_preserves_projection_and_validation_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            args, options = inputs(Path(directory))
            data = evidence.assemble(*args, **options)
        before, after = data['before'], data['after']
        absent = dict(before, nvidia=None)
        for first, second in ((before, after), (before, absent),
                              (absent, before), (absent, absent)):
            frozen = copy.deepcopy((first, second))
            for distribution in (False, True):
                with patch.object(nvidia_summary, 'validate_summary',
                                  wraps=nvidia_summary.validate_summary) as verify:
                    actual = evidence.compare_observations(
                        first, second, include_vram_distribution=distribution)
                    self.assertEqual(verify.call_count,
                                     sum(x['nvidia'] is not None for x in (first, second)))
                self.assertEqual(actual, evidence._compare_validated_observations(
                    first, second, include_vram_distribution=distribution))
            self.assertEqual((first, second), frozen)
        with patch.object(nvidia_summary, 'validate_summary',
                          wraps=nvidia_summary.validate_summary) as verify:
            result = evidence.compare_evidence(data, data)
            self.assertEqual(verify.call_count, 4)
        self.assertEqual(result['previous_session']['nvidia']['presence'], 'present_both')
        self.assertEqual(result['previous_session']['nvidia']['vram_distribution'][0]['current'], None)

    def test_real_benchmark_suite_to_evidence_and_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args, options = inputs(root)
            # O produtor executa as 63 cargas sintéticas reais, sem consultar
            # hardware ou iniciar trabalho científico. Só o contexto é fixture.
            run = subprocess.run([sys.executable, '-m', 'scripts.benchmark_suite',
                                  'run', '--revision', REVISION, '--samples', '1',
                                  '--suite', benchmark_suite.SUITE_V2],
                                 cwd=ROOT, capture_output=True, timeout=180)
            self.assertEqual(run.returncode, 0, run.stderr)
            args[0].write_bytes(run.stdout)
            session = evidence.assemble(*args, **options)
            self.assertEqual(session['benchmark'], json.loads(run.stdout))
            path = root / 'session.json'
            path.write_bytes(evidence.encode(session))
            command = [sys.executable, '-m', 'scripts.benchmark_evidence']
            result = subprocess.run(command + ['describe', str(path)], cwd=ROOT,
                                    capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, evidence.render_session(session).encode())
            self.assertIn(b'63. ', result.stdout)
            self.assertIn(benchmark_suite.SUITE_V2.encode(), result.stdout)
            self.assertEqual(len(session['benchmark']['cases']), 63)
            self.assertIn('intervalos disjuntos'.encode(), result.stdout)
            self.assertIn('Conferência integral A2'.encode(), result.stdout)
            self.assertIn(b'8589934592 bytes', result.stdout)
            compared = subprocess.run(command + ['compare', str(path), str(path), '--format', 'text'],
                                      cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(compared.returncode, 0, compared.stderr)
            projection = evidence.compare_evidence(session, session)
            self.assertEqual(compared.stdout, evidence.render_comparison(projection).encode())
            self.assertEqual(compared.stdout.count(b'63. '), 1)
            self.assertEqual(projection['measurements']['suite'], benchmark_suite.SUITE_V2)
            legacy = copy.deepcopy(session)
            legacy['benchmark'] = benchmark(samples=1)
            with self.assertRaises(ValueError):
                evidence.compare_evidence(legacy, session)
            with self.assertRaises(ValueError):
                evidence.compare_evidence(session, legacy)
            for name in evidence.PHASE_LABELS.values():
                self.assertIn(name.encode(), compared.stdout)
            for private in (b'private-host', b'private-device', b'620.70', b'00000000:01:00.0'):
                self.assertNotIn(private, result.stdout)
                self.assertNotIn(private, compared.stdout)

    def test_text_unknown_ratios_and_missing_nvidia(self):
        with tempfile.TemporaryDirectory() as directory:
            args, options = inputs(Path(directory), with_nvidia=False)
            old = evidence.assemble(*args, **options)
            new = copy.deepcopy(old)
            new['benchmark']['cases'][0]['result']['median_ns'] = 0
            compared = evidence.compare_evidence(old, new)
            text = evidence.render_comparison(compared)
            self.assertIn('razão de medianas: desconhecida', text)
            self.assertIn('Consulta NVIDIA — ausente nos dois', text)
            self.assertIn('Registos recebidos: desconhecido / desconhecido', text)
            self.assertEqual(text, evidence.render_comparison(json.loads(
                evidence.encode(compared, evidence.MAX_COMPARISON))))

    def test_real_cli_roundtrip_and_error_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args, options = inputs(root)
            command = [sys.executable, '-m', 'scripts.benchmark_evidence']
            assemble = command + ['assemble', '--benchmark', str(args[0]), '--before', str(args[1]),
                                  '--after', str(args[2]), '--inventory-kind', 'inventory',
                                  '--nvidia-before', str(options['nvidia_before']),
                                  '--nvidia-after', str(options['nvidia_after'])]
            result = subprocess.run(assemble, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            previous, current = root / 'previous.json', root / 'current.json'
            previous.write_bytes(result.stdout)
            self.assertEqual(evidence.read_evidence(previous), json.loads(result.stdout))
            verify = subprocess.run(command + ['verify', str(previous)], cwd=ROOT,
                                    capture_output=True, timeout=15)
            self.assertEqual(verify.returncode, 0, verify.stderr)
            current.write_bytes(result.stdout)
            compare = command + ['compare', str(previous), str(current)]
            result = subprocess.run(compare, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)['measurements']['environment_labels_equal'])
            current.unlink()
            result = subprocess.run(compare, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 1)
            for payload in (b'null', b'{"a":1,"a":2}', b' ' * (evidence.MAX_EVIDENCE + 1)):
                previous.write_bytes(payload)
                result = subprocess.run(compare, cwd=ROOT, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')
            # Benchmark inválido é rejeitado antes de tentar ler hardware ausente.
            args[0].write_bytes(b'null')
            args[1].unlink()
            result = subprocess.run(assemble, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b'')
