"""Provas da reutilização de validações e projeções no mesmo percurso."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import benchmark_evidence as evidence, benchmark_evidence_compare as bench
from scripts import benchmark_suite, hardware_compare, hardware_summary, nvidia_summary


class EvidenceCompareOnceTests(unittest.TestCase):
    def test_equivalence_counts_and_no_mutation(self):
        for count in (1, 256):
            old, new = bench.fixture(count, 0), bench.fixture(count, 2)
            for distribution in (False, True):
                with self.subTest(count=count, distribution=distribution), tempfile.TemporaryDirectory() as directory:
                    previous, current = Path(directory) / 'old', Path(directory) / 'new'
                    previous.write_bytes(evidence.encode(old))
                    current.write_bytes(evidence.encode(new))
                    before = copy.deepcopy((old, new))
                    expected = bench.baseline(previous, current, include_vram_distribution=distribution)
                    with (patch.object(benchmark_suite, 'validate_report',
                                       wraps=benchmark_suite.validate_report) as measured,
                          patch.object(hardware_summary, 'validate_summary',
                                       wraps=hardware_summary.validate_summary) as inv,
                          patch.object(nvidia_summary, 'validate_summary',
                                       wraps=nvidia_summary.validate_summary) as gpu,
                          patch.object(hardware_compare, '_project_validated_inventory',
                                       wraps=hardware_compare._project_validated_inventory) as project):
                        actual = evidence.read_comparison(previous, current,
                                    include_vram_distribution=distribution)
                        self.assertEqual(measured.call_count, 2)
                        self.assertEqual(inv.call_count, 4)
                        self.assertEqual(gpu.call_count, 4)
                        self.assertEqual(project.call_count, 4)
                    self.assertEqual(actual, expected)
                    self.assertEqual(evidence.compare_evidence(old, new,
                                        include_vram_distribution=distribution), expected)
                    self.assertEqual((old, new), before)
                    self.assertEqual(evidence.render_comparison(actual),
                                     evidence.render_comparison(expected))
                    self.assertEqual(evidence.encode(actual, evidence.MAX_COMPARISON),
                                     evidence.encode(expected, evidence.MAX_COMPARISON))

    def test_absence_partial_and_invalid_inputs(self):
        old, new = bench.fixture(1, 0), bench.fixture(1, 2)
        new['before']['nvidia'] = None
        new['after']['nvidia'] = None
        old['after']['inventory']['graphics'] = {
            'status': 'unavailable', 'received_records': None, 'records': []}
        with tempfile.TemporaryDirectory() as directory:
            previous, current = Path(directory) / 'old', Path(directory) / 'new'
            previous.write_bytes(evidence.encode(old))
            current.write_bytes(evidence.encode(new))
            self.assertEqual(evidence.read_comparison(previous, current, include_vram_distribution=True),
                             bench.baseline(previous, current, include_vram_distribution=True))
        for mutate in (
                lambda x: x.update(chronology_verified=True),
                lambda x: x['benchmark']['cases'][-1]['result'].update(samples=2),
                lambda x: x['before']['inventory']['graphics'].update(received_records=2),
                lambda x: x['after']['inventory']['memory'].update(available_bytes=-1),
                lambda x: x['before'].update(nvidia={'bad': True})):
            changed = copy.deepcopy(old)
            mutate(changed)
            for left, right in ((changed, new), (new, changed)):
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    evidence.compare_evidence(left, right, include_vram_distribution=True)

    def test_previous_validated_before_second_read(self):
        with tempfile.TemporaryDirectory() as directory:
            previous, current = Path(directory) / 'old', Path(directory) / 'missing'
            previous.write_bytes(b'{}')
            with self.assertRaises((ValueError, KeyError, TypeError)):
                evidence.read_comparison(previous, current)
            previous.write_bytes(evidence.encode(bench.fixture(1, 0)))
            with self.assertRaises(OSError):
                evidence.read_comparison(previous, current)

    def test_prepare_before_second_read_and_no_raw_graphics_retained(self):
        old, new = bench.fixture(256, 0), bench.fixture(256, 2)
        events = []
        documents = iter((old, new))
        projection = hardware_compare._project_validated_inventory

        def read(path, limit):
            events.append(str(path))
            return next(documents)

        def project(data, **options):
            events.append('project')
            return projection(data, **options)

        with (patch.object(evidence, 'read_document', side_effect=read),
              patch.object(hardware_compare, '_project_validated_inventory',
                           side_effect=project)):
            actual = evidence.read_comparison(Path('first'), Path('second'),
                                              include_vram_distribution=True)
        self.assertEqual(events, ['first', 'project', 'project', 'second', 'project', 'project'])
        self.assertEqual(actual, evidence.compare_evidence(old, new, include_vram_distribution=True))
        measured, cases, observations = evidence._prepare_evidence(
            old, include_vram_distribution=True)
        self.assertIs(measured, old['benchmark'])
        self.assertEqual(len(cases), 63)
        for inventory, nvidia in observations:
            self.assertNotIn('records', inventory['graphics'])
            self.assertEqual(len(inventory['vram_distribution']), 256)
            self.assertEqual(len(nvidia['vram_distribution']), 256)
        with self.assertRaises(ValueError):
            evidence.compare_evidence(old, new, include_vram_distribution=1)

    def test_benchmark(self):
        for count in (1, 256):
            for distribution in (False, True):
                result = bench.benchmark_case(count, distribution, 31)
                self.assertEqual(set(result['operations']), {'repeated', 'reused'})
                for values in result['operations'].values():
                    self.assertGreaterEqual(values['p95_ns'], values['median_ns'])
                    self.assertGreaterEqual(values['peak_traced_bytes'], 0)
                print('EVIDENCE_COMPARE_BENCHMARK ' + json.dumps(result, sort_keys=True))
