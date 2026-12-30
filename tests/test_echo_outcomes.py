"""Conferir a projeção do supervisor com inventários sintéticos e o descritor fixado."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import adapter_catalog as catalog, exchange_summary as exchange
from scripts import process_limits, process_limits_summary
from tests.test_catalog_local import CatalogInvocation
from tests.test_catalog_process_limits import FIXTURES, MIB, descriptors, encoded, sample, saved_graphics

SIZE = 65_536
TIMEOUT = 10_000_000_000


def bounded_catalog():
    table = descriptors()
    item = table['descriptors'][0]
    profile = (FIXTURES / 'adapter-bounded-v1.tsv').read_text(encoding='ascii')
    values = dict(line.split('\t') for line in profile.splitlines())
    item.update(backend='cpu', requirements=dict(cpu_threads=1, memory_mib=128, vram_mib=0,
                                                disk_mib=1, timeout_s=10),
                artifact_sha256=values['artifact_sha256'])
    return table


def success(job_id, attempt=1):
    return dict(job_id=job_id, attempt=attempt, request_id=(job_id - 1) * 1000 + attempt,
                state='succeeded', reply='ok', request_payload_bytes=SIZE, response_payload_bytes=SIZE,
                supervisor_exit=0, observation_ns=TIMEOUT - 1, captured_bytes=SIZE)


def delivery_data(descriptor, *, observed=True):
    rows = [success(3, 2), dict(success(2), state='failed', reply='rejected',
                               response_payload_bytes=0, captured_bytes=None, observation_ns=0)]
    if observed:
        rows.append(dict(success(1), state='cancelled', reply='not_expected', supervisor_exit=25,
                         observation_ns=500, response_payload_bytes=None, captured_bytes=None))
    else:
        for row in rows:
            row.update(supervisor_exit=None, observation_ns=None, captured_bytes=None)
    return dict(schema_version=1, scope='declared_echo_outcomes', shared=True,
                source='observed_delivery' if observed else 'saved_pairs',
                descriptor=deepcopy(descriptor), count=len(rows), outcomes=rows,
                **dict.fromkeys(exchange.ATTEMPT_FLAGS, False))


class DeliveryResourceTests(CatalogInvocation, unittest.TestCase):
    def setUp(self):
        self.table = bounded_catalog()
        self.item = self.table['descriptors'][0]
        self.data = delivery_data(self.item)

    def compare(self, observation=None, data=None, **options):
        return catalog.compare_deliveries(self.table, self.data if data is None else data,
                                          sample() if observation is None else observation,
                                          inventory_kind='process', **options)

    def rechecked(self):
        data = deepcopy(self.data)
        data['schema_version'] = 2
        for row in data['outcomes']:
            row['tree_recheck_ns'] = None
        data['outcomes'][0].update(state='interrupted', captured_bytes=None,
                                   observation_ns=810, tree_recheck_ns=TIMEOUT - 1)
        data['outcomes'][-1].update(tree_recheck_ns=500)
        return data

    def after_loss(self):
        data = self.rechecked()
        row = dict(data['outcomes'][0], tree_recheck_ns=None)
        return dict(data, source='observed_after_loss', count=1, outcomes=[row])

    def test_owner_loss_retains_timing_without_assuming_a_second_observation(self):
        data = self.after_loss()
        for when in (None, 810, TIMEOUT - 1):
            data['outcomes'][0]['tree_recheck_ns'] = when
            with self.subTest(when=when):
                report = self.compare(data=data)
                self.assertEqual(report['details']['states'],
                                 dict(interrupted=1, succeeded=0, failed=0, cancelled=0))
                delta = None if when is None else TIMEOUT - when
                self.assertEqual(report['details']['deadline_minus_tree_recheck_ns'],
                                 [dict(request_id=2002, difference=delta)])
                self.assertIn('Perda da abertura', catalog.render_text(report))
                self.assertIsNone(report['deliveries']['outcomes'][0]['captured_bytes'])
                for flag in (*exchange.ATTEMPT_FLAGS, *catalog.FLAGS):
                    self.assertIs(report[flag], False)

    def test_owner_loss_only_reports_the_single_witnessed_interruption(self):
        data = self.after_loss()
        row = data['outcomes'][0]
        other = dict(row, job_id=2, request_id=1002)
        for changes in (dict(shared=False), dict(source='saved_pairs'), dict(schema_version=1),
                        dict(source='observed_delivery'), dict(cleanup_authorized=True),
                        dict(count=2, outcomes=[row, other])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.compare(data=dict(data, **changes))

    def test_owner_loss_cannot_confirm_success_or_substitute_an_exit_before_a_local_read(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / 'catalog.json'
            table.write_bytes(encoded(self.table))
            self.base = ['--catalog', str(table)]
            args = ['--observe-local', '--deliveries', '-']
            data = self.after_loss()
            row = data['outcomes'][0]
            with patch.object(process_limits, 'collect', return_value=sample()) as probe:
                for changes in (
                        dict(state='succeeded', captured_bytes=SIZE), dict(captured_bytes=0),
                        dict(supervisor_exit=25), dict(response_payload_bytes=SIZE - 1),
                        dict(reply='invalid', response_payload_bytes=None, tree_recheck_ns=850),
                        dict(state='cancelled', reply='not_expected', supervisor_exit=25,
                             response_payload_bytes=None, tree_recheck_ns=850),
                        dict(reply='rejected', response_payload_bytes=0, tree_recheck_ns=850),
                        dict(tree_recheck_ns=809), dict(tree_recheck_ns=TIMEOUT)):
                    invalid = dict(data, outcomes=[dict(row, **changes)])
                    with self.subTest(changes=changes):
                        self.assertEqual(self.invoke(args, [encoded(invalid)]), 2)
                probe.assert_not_called()
                projected = self.invoke(args, [encoded(data)])
                self.assertEqual(projected['details']['states']['interrupted'], 1)
                probe.assert_called_once()

    def test_rechecking_a_tree_retains_both_margins_and_never_grants_capture_or_retry(self):
        data = self.rechecked()
        report = self.compare(data=data)
        self.assertEqual(report['schema_version'], 2)
        self.assertEqual(report['details']['states'], dict(interrupted=1, succeeded=0, failed=1, cancelled=1))
        self.assertEqual(report['details']['deadline_minus_tree_recheck_ns'], [
            dict(request_id=2002, difference=1), dict(request_id=1001, difference=None),
            dict(request_id=1, difference=TIMEOUT - 500),
        ])
        self.assertEqual(report['details']['deadline_minus_observation_ns'][0]['difference'], TIMEOUT - 810)
        self.assertIsNone(report['deliveries']['outcomes'][0]['captured_bytes'])
        for key in (*exchange.ATTEMPT_FLAGS, *catalog.FLAGS):
            self.assertIs(report[key], False)
        text = catalog.render_text(report)
        self.assertIn('Interrompidas 1', text)
        self.assertIn('3 | 2 | 2002 | interrompida | eco | 0 | 810 | — | 9999999999', text)
        self.assertIn('1 | 1 | 1 | cancelada | sem resposta prevista | 25 | 500 | — | 500', text)
        data['outcomes'][0]['tree_recheck_ns'] = 0
        self.assertEqual(report['deliveries']['outcomes'][0]['tree_recheck_ns'], TIMEOUT - 1)
        self.assertNotIn('deadline_minus_tree_recheck_ns', self.compare()['details'])

    def test_rechecked_outcomes_require_an_observed_shared_exit_and_canonical_version(self):
        data = self.rechecked()
        for changes in (dict(schema_version=1), dict(schema_version=3), dict(schema_version=2.0),
                        dict(source='saved_pairs'), dict(shared=False), dict(native_exit_verified=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.compare(data=dict(data, **changes))
        with self.assertRaises(ValueError):
            self.compare(data=dict(self.data, schema_version=2))
        old = deepcopy(self.data)
        for row in old['outcomes']:
            row['tree_recheck_ns'] = None
        for version in (1, 2):
            with self.subTest(version=version), self.assertRaises(ValueError):
                self.compare(data=dict(old, schema_version=version))
        del data['outcomes'][-1]['tree_recheck_ns']
        with self.assertRaises(ValueError):
            self.compare(data=data)

    def test_late_observation_cannot_restore_a_positive_outcome_or_change_the_native_decision(self):
        for index, changes in (
            (0, dict(tree_recheck_ns=809)), (0, dict(tree_recheck_ns=None)),
            (0, dict(tree_recheck_ns=TIMEOUT)), (0, dict(tree_recheck_ns=True)),
            (0, dict(tree_recheck_ns=-1)), (0, dict(captured_bytes=SIZE)),
            (0, dict(state='succeeded', captured_bytes=SIZE)), (0, dict(state='cancelled')),
            (0, dict(state='failed')), (0, dict(supervisor_exit=25)),
            (1, dict(tree_recheck_ns=0)), (1, dict(state='interrupted')),
            (2, dict(supervisor_exit=0)), (2, dict(response_payload_bytes=SIZE)),
            (2, dict(state='interrupted')), (2, dict(tree_recheck_ns=499)),
        ):
            data = self.rechecked()
            data['outcomes'][index].update(**changes)
            with self.subTest(index=index, changes=changes), self.assertRaises(ValueError):
                self.compare(data=data)
        for reply, count in (('invalid', None), ('rejected', 0)):
            data = self.rechecked()
            data['outcomes'][0].update(reply=reply, response_payload_bytes=count)
            self.assertEqual(self.compare(data=data)['details']['states']['interrupted'], 1)

    def test_invalid_last_tree_recheck_is_refused_before_any_system_read(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / 'catalog.json'
            table.write_bytes(encoded(self.table))
            self.base = ['--catalog', str(table)]
            args = ['--observe-local', '--deliveries', '-']
            data = self.rechecked()
            with patch.object(process_limits, 'collect', return_value=sample()) as probe:
                for value in (False, 499, TIMEOUT, '500'):
                    data['outcomes'][-1]['tree_recheck_ns'] = value
                    self.assertEqual(self.invoke(args, [encoded(data)]), 2)
                probe.assert_not_called()
                projected = self.invoke(args, [encoded(self.rechecked())])
                self.assertEqual(projected['details']['states']['interrupted'], 1)
                probe.assert_called_once()

    def test_delivery_margins_preserve_the_clock_boundary_and_job_order(self):
        report = self.compare()
        self.assertEqual(report['catalog_position'], 1)
        detail = report['details']
        self.assertEqual(detail['states'], dict(succeeded=1, failed=1, cancelled=1))
        self.assertEqual(detail['deadline_minus_observation_ns'],
                         [dict(request_id=2002, difference=1), dict(request_id=1001, difference=TIMEOUT),
                          dict(request_id=1, difference=TIMEOUT - 500)])
        self.assertEqual(detail['below_request'], ['disk_available', 'memory_max_bytes', 'ram_available'])
        self.assertFalse(detail['unknown_margins'] or detail['no_local_ceiling'])
        self.assertFalse(detail['effective_capacity_verified'] or detail['chronology_verified'])
        for key in (*exchange.ATTEMPT_FLAGS, *catalog.FLAGS, 'transport_verified', 'same_host_verified',
                    'device_identity_verified', 'backend_verified'):
            self.assertIs(report[key], False)
        text = catalog.render_text(report)
        self.assertIn('134 217 728 bytes abaixo do pedido', text)
        self.assertNotIn('private-hostname', text)

    def test_linux_missing_group_ceiling_is_distinct_from_explicit_max_and_zero(self):
        data = sample()
        for value, expected in ((None, 'unknown_margins'), ('max', 'no_local_ceiling'),
                                (0, 'below_request'), (128 * MIB, None)):
            data['limits']['values']['memory_max_bytes'] = value
            data['limits']['status'] = 'partial' if value is None else 'observed'
            report = self.compare(data)
            for key in ('unknown_margins', 'no_local_ceiling', 'below_request'):
                self.assertEqual('memory_max_bytes' in report['details'][key], key == expected)
            self.assertEqual('sem teto neste grupo. Limites superiores' in catalog.render_text(report),
                             value == 'max')
        data['limits'].update(status='unavailable', values=None)
        self.assertIn('memory_max_bytes', self.compare(data)['details']['unknown_margins'])
        plain = catalog.compare_deliveries(self.table, self.data, data['inventory'])
        self.assertIn('process_memory_ceiling', plain['details']['unknown_margins'])

    def test_windows_job_and_process_limits_stay_separate_in_both_representations(self):
        source = sample('Windows')
        report = self.compare(source)
        self.assertNotIn('job_memory_bytes', report['details']['below_request'])
        self.assertIn('process_memory_bytes', report['details']['unknown_margins'])
        source['limits']['values'].update(job_memory_bytes=127 * MIB, process_memory_bytes=129 * MIB)
        report = self.compare(source)
        self.assertIn('job_memory_bytes', report['details']['below_request'])
        self.assertNotIn('process_memory_bytes', report['details']['below_request'])
        projected = process_limits_summary.project(source)
        self.assertEqual(report, catalog.compare_deliveries(self.table, self.data, projected,
                                                            inventory_kind='process-summary'))
        self.assertIsNone(report['comparison']['process_limits']['cpu_quota_per_period'])
        self.assertIn('1 048 576 bytes abaixo do pedido', catalog.render_text(report))

    def test_comparison_has_no_mutable_links_to_source_messages_or_readings(self):
        inventory, graphics = sample(), saved_graphics()
        result = self.compare(inventory, **graphics)
        original = deepcopy(result)
        self.table['descriptors'].clear()
        self.data['descriptor']['requirements']['memory_mib'] = 1
        self.data['outcomes'][0]['observation_ns'] = 50
        inventory['limits']['values'].clear()
        graphics['nvidia']['vram_distribution'].clear()
        graphics['free_vram']['distribution'].clear()
        self.assertEqual(result, original)
        self.assertFalse(result['comparison']['vram']['requested'])

    def test_saved_pairs_do_not_establish_a_native_observation_or_capture(self):
        data = delivery_data(self.item, observed=False)
        data['outcomes'][0]['state'] = 'failed'
        with self.assertRaises(ValueError):
            self.compare(data=data)
        data['shared'] = False
        report = self.compare(data=data)
        self.assertEqual(report['details']['states']['failed'], 2)
        self.assertTrue(all(row['difference'] is None
                            for row in report['details']['deadline_minus_observation_ns']))
        for key, value in (('supervisor_exit', 0), ('observation_ns', 0), ('captured_bytes', SIZE)):
            altered = deepcopy(data)
            altered['outcomes'][-1][key] = value
            with self.assertRaises(ValueError):
                self.compare(data=altered)

    def test_bounded_reports_accept_the_last_valid_version_and_refuse_excess_or_duplicates(self):
        data = dict(self.data, count=32, outcomes=[success(10_000 - k, 1000) for k in range(32)])
        self.assertLess(len(encoded(data)), exchange.MAX_DESCRIPTION_INPUT)
        self.assertEqual(self.compare(data=data)['details']['states']['succeeded'], 32)
        for rows in ([], data['outcomes'] + [success(1)], [success(10_001)],
                     [success(1), success(1, 2)], [success(1, 1001)], [success(0)], [success(2, 0)]):
            with self.assertRaises(ValueError):
                self.compare(data=dict(self.data, outcomes=rows, count=len(rows)))

    def test_inconsistent_exit_reply_or_id_at_the_end_refuses_the_whole_report(self):
        for index, key, value in (
            (0, 'response_payload_bytes', SIZE - 1), (0, 'captured_bytes', None),
            (0, 'observation_ns', TIMEOUT), (0, 'supervisor_exit', False), (0, 'state', 'failed'),
            (1, 'response_payload_bytes', None), (1, 'request_payload_bytes', SIZE + 1),
            (1, 'supervisor_exit', 25), (1, 'observation_ns', True), (1, 'captured_bytes', 0),
            (2, 'state', 'interrupted'), (2, 'supervisor_exit', 0), (2, 'request_id', 1002),
            (2, 'job_id', True), (2, 'attempt', True), (2, 'response_payload_bytes', 0),
            (2, 'reply', 'invalid'), (2, 'path', 'private'), (2, 'observation_ns', -1),
        ):
            data = deepcopy(self.data)
            data['outcomes'][index][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                self.compare(data=data)
        self.data['outcomes'][1].update(reply='invalid', response_payload_bytes=None)
        self.assertIn('resposta inválida', catalog.render_text(self.compare()))

    def test_even_joint_catalog_replacements_cannot_change_the_fixed_contract(self):
        for key, value in (('artifact_sha256', 'f' * 64), ('adapter_version', '1.2.4'),
                           ('memory_mib', 129), ('timeout_s', 11), ('cpu_threads', 2)):
            update = self.item if key in self.item else self.item['requirements']
            original = update[key]
            update[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.compare(data=delivery_data(self.item))
            update[key] = original
        with self.assertRaises(ValueError):
            catalog.compare_deliveries(descriptors(), self.data, sample(), inventory_kind='process')

    def test_flags_and_profile_cannot_change_an_observation_into_a_decision(self):
        for key in exchange.ATTEMPT_FLAGS:
            for value in (True, 0, None):
                with self.assertRaises(ValueError):
                    self.compare(data=dict(self.data, **{key: value}))
        for changes in (dict(schema_version=True), dict(count=True), dict(count=2), dict(shared=False),
                        dict(shared=1), dict(scope='declared_fixture_attempts'), dict(source='saved_pairs'),
                        dict(source='local_simulation'), dict(task_key='not allowed')):
            with self.assertRaises(ValueError):
                self.compare(data=dict(self.data, **changes))

    def test_invalid_last_row_or_broken_pipe_precedes_any_hardware_read(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / 'catalog.json'
            table.write_bytes(encoded(self.table))
            self.base = ['--catalog', str(table)]
            args = ['--observe-local', '--deliveries', '-']
            raw = encoded(self.data)
            with patch.object(process_limits, 'collect', return_value=sample()) as probe:
                self.data['outcomes'][-1]['supervisor_exit'] = 0
                for chunks, code in (([encoded(self.data)], 2), ([raw, None, None], 1),
                                     ([raw, b'{}'], 2), ([raw.ljust(exchange.MAX_DESCRIPTION_INPUT), b' '], 2)):
                    self.assertEqual(self.invoke(args, chunks), code)
                probe.assert_not_called()
                projected = self.invoke(args, [bytes([v]) for v in raw])
                self.assertEqual(projected['details']['states']['cancelled'], 1)
                probe.assert_called_once()

    def test_mutually_exclusive_input_roles_never_trigger_a_probe(self):
        from contextlib import redirect_stderr
        import io

        with patch.object(process_limits, 'collect') as probe, redirect_stderr(io.StringIO()):
            for option in ('--attempts', '--exchange', '--deliv'):
                with self.assertRaises(SystemExit) as error:
                    catalog.main(['--catalog', 'unused', '--observe-local', '--deliveries', '-', option, '-'])
                self.assertEqual(error.exception.code, 2)
            probe.assert_not_called()
