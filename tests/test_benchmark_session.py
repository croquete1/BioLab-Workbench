"""Provas da captura integrada sem consultar hardware físico no CI."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import benchmark_evidence as evidence, benchmark_session as session
from scripts import benchmark_suite as suite, demo_panel, nvidia_inventory

REVISION = 'a' * 40


def report(revision=REVISION, samples=1, suite_id=suite.SUITE_V2):
    cases = []
    for name, _, _, fixed, sizes, operations, p95 in suite.plan_for(suite_id):
        metric = {'median_ns': 123, 'peak_traced_bytes': 456}
        if p95:
            metric['p95_ns'] = 123
        result = {**fixed, **dict.fromkeys(sizes, 123), 'samples': samples}
        if name == 'input':
            result.update(metric)
        else:
            result['operations'] = {key: dict(metric) for key in operations}
        cases.append({'benchmark': name, 'result': result})
    return {'schema_version': 1, 'suite': suite_id, 'revision_declared': revision,
            'samples': samples, 'environment': {'python': '3.15.3',
            'implementation': 'CPython', 'os': 'linux', 'machine': 'x86_64'},
            'cases': cases}


def observations():
    before = demo_panel.fixture_inventory()
    before['host'] = 'private-host'
    before['graphics']['devices'][0]['name'] = 'private-device'
    after = copy.deepcopy(before)
    after['memory']['available_bytes'] = 1024
    return before, after


class BenchmarkSessionTests(unittest.TestCase):
    def test_order_projection_and_optional_nvidia(self):
        for enabled in (False, True):
            with self.subTest(include_nvidia=enabled):
                events = []
                invs = iter(observations())
                gpus = iter((nvidia_inventory.parse_inventory(b'0000:01:00.0,8192,620.70'),
                             nvidia_inventory.result('unavailable')))

                def inventory():
                    events.append('inventory')
                    return next(invs)

                def nvidia():
                    events.append('nvidia')
                    return next(gpus)

                def measure(*args):
                    events.append('suite')
                    return report(*args)

                with (patch.object(session.hardware_inventory, 'inventory', side_effect=inventory),
                      patch.object(session.nvidia_inventory, 'inventory', side_effect=nvidia),
                      patch.object(suite, 'run_suite', side_effect=measure)):
                    result = session.run_session(REVISION, 1, suite.SUITE_V2,
                                                 include_nvidia=enabled)
                step = ['inventory', 'nvidia'] if enabled else ['inventory']
                self.assertEqual(events, step + ['suite'] + step)
                self.assertEqual(result['scope'], evidence.SCOPE)
                for flag in evidence.FLAGS:
                    self.assertIs(result[flag], False)
                self.assertEqual(len(result['benchmark']['cases']), 63)
                self.assertEqual(result['before']['inventory']['memory']['available_bytes'], 0)
                self.assertEqual(result['after']['inventory']['memory']['available_bytes'], 1024)
                if enabled:
                    self.assertEqual(result['before']['nvidia']['received_records'], 1)
                    self.assertIsNone(result['after']['nvidia']['received_records'])
                else:
                    self.assertIsNone(result['before']['nvidia'])
                    self.assertIsNone(result['after']['nvidia'])
                payload = evidence.encode(result)
                for value in (b'private-', b'620.70', b'00000000:01:00.0'):
                    self.assertNotIn(value, payload)
                self.assertEqual(evidence.validate_evidence(json.loads(payload)), result)

    def test_invalid_selection_before_any_capture(self):
        for revision, samples, suite_id, nvidia in (
                ('bad', 1, suite.SUITE, False), (REVISION, True, suite.SUITE, False),
                (REVISION, 0, suite.SUITE, False), (REVISION, 32, suite.SUITE, False),
                (REVISION, 1, 'unknown', False), (REVISION, 1, suite.SUITE, 1)):
            with (patch.object(session.hardware_inventory, 'inventory') as inv,
                  patch.object(session.nvidia_inventory, 'inventory') as nv,
                  patch.object(suite, 'run_suite') as run):
                with self.assertRaises(ValueError):
                    session.run_session(revision, samples, suite_id, include_nvidia=nvidia)
                inv.assert_not_called()
                nv.assert_not_called()
                run.assert_not_called()
        with patch.object(session.hardware_inventory, 'inventory') as inv:
            with self.assertRaises(ValueError):
                session.capture_observation(include_nvidia=1)
            inv.assert_not_called()
        with (patch.object(session.tracemalloc, 'is_tracing', return_value=True),
              patch.object(session.hardware_inventory, 'inventory') as inv):
            with self.assertRaises(RuntimeError):
                session.run_session(REVISION, 1, suite.SUITE)
            inv.assert_not_called()

    def test_failures_stop_without_partial_publication(self):
        argv = ['benchmark_session', '--revision', REVISION, '--samples', '1']
        for values, measured, code, calls in (
                ([{}], report(), 2, 1),
                (observations(), dict(report(), revision_declared='b' * 40), 2, 1),
                (observations(), RuntimeError('private-measurement'), 2, 1),
                ([observations()[0], OSError('private-observation')], report(), 1, 2),
                ([observations()[0], {}], report(), 2, 2)):
            with (patch.object(sys, 'argv', argv),
                  patch.object(session.hardware_inventory, 'inventory', side_effect=values) as inv,
                  patch.object(session.nvidia_inventory, 'inventory') as nv,
                  patch.object(suite, 'run_suite') as run,
                  patch.object(session, 'write_output') as writer,
                  patch.object(session, 'report_error', side_effect=lambda _, c: c)):
                if isinstance(measured, Exception):
                    run.side_effect = measured
                else:
                    run.return_value = measured
                self.assertEqual(session.main(), code)
                self.assertEqual(inv.call_count, calls)
                writer.assert_not_called()
                nv.assert_not_called()

    def test_cli_writes_complete_compatible_session(self):
        argv = ['benchmark_session', '--revision', REVISION, '--samples', '1',
                '--suite', suite.SUITE]
        for write_code in (0, 1):
            with (patch.object(sys, 'argv', argv),
                  patch.object(session.hardware_inventory, 'inventory', side_effect=observations()),
                  patch.object(suite, 'run_suite', side_effect=report),
                  patch.object(session, 'write_output', return_value=write_code) as writer):
                self.assertEqual(session.main(), write_code)
                writer.assert_called_once()
                result = json.loads(writer.call_args.args[0])
                self.assertEqual(result['benchmark']['suite'], suite.SUITE)
                self.assertEqual(len(result['benchmark']['cases']), 33)
                evidence.validate_evidence(result)

    def test_session_validates_matrix_once_before_second_observation(self):
        for suite_id in suite.SUITES:
            measured = report(suite_id=suite_id)
            with (patch.object(session.hardware_inventory, 'inventory', side_effect=observations()),
                  patch.object(suite, 'run_suite', return_value=measured),
                  patch.object(suite, 'validate_report', wraps=suite.validate_report) as matrix,
                  patch.object(evidence, 'validate_observation',
                               wraps=evidence.validate_observation) as observation,
                  patch.object(evidence, '_validate_context',
                               wraps=evidence._validate_context) as context):
                result = session.run_session(REVISION, 1, suite_id)
                matrix.assert_called_once_with(measured)
                self.assertEqual(observation.call_count, 2)
                self.assertEqual([call.args[0] for call in observation.call_args_list],
                                 [result['before'], result['after']])
                context.assert_not_called()
            self.assertEqual(evidence.validate_evidence(result), result)
        invalid = report()
        invalid['cases'].pop()
        with (patch.object(session.hardware_inventory, 'inventory', side_effect=observations()) as inv,
              patch.object(suite, 'run_suite', return_value=invalid)):
            with self.assertRaises(ValueError):
                session.run_session(REVISION, 1, suite.SUITE_V2)
            inv.assert_called_once()

        # Uma projeção divergente da opção não pode ser publicada nem
        # adiar a falha para depois das restantes aquisições.
        valid = session.nvidia_summary.project(nvidia_inventory.result('unavailable'))
        for phases, expected_calls in (([None], 0), ([valid, None], 1),
                                       ([{}], 0), ([valid, {}], 1)):
            with (self.subTest(phases=len(phases), invalid=phases[-1]),
                  patch.object(session.hardware_inventory, 'inventory', side_effect=observations()),
                  patch.object(session.nvidia_inventory, 'inventory', return_value=None),
                  patch.object(session.nvidia_summary, 'project', side_effect=phases),
                  patch.object(suite, 'run_suite', return_value=report()) as run,
                  patch.object(session.nvidia_telemetry, 'capture') as capture):
                with self.assertRaises(ValueError):
                    session.run_session(REVISION, 1, suite.SUITE_V2, include_nvidia=True)
                self.assertEqual(run.call_count, expected_calls)
                capture.assert_not_called()

    def test_real_v2_suite_with_fictitious_observations(self):
        # Exercitar todas as cargas de software existentes, sem probes físicos.
        with (patch.object(session.hardware_inventory, 'inventory', side_effect=observations()),
              patch.object(session.nvidia_inventory, 'inventory') as nv):
            result = session.run_session(REVISION, 1, suite.SUITE_V2)
        nv.assert_not_called()
        self.assertEqual(len(result['benchmark']['cases']), 63)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'session.json'
            path.write_bytes(evidence.encode(result))
            self.assertEqual(evidence.read_evidence(path), result)
            compared = evidence.compare_evidence(result, result)
            self.assertEqual(len(compared['measurements']['cases']), 63)
