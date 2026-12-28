"""Conferir a identidade e os pares de um lote antes da comparação de recursos."""
from copy import deepcopy
import unittest

from scripts import adapter_catalog as catalog, adapter_resources as resources
from scripts import demo_panel, exchange_summary as exchange, hardware_summary
from tests.test_catalog_process_limits import descriptors, encoded, sample, saved_graphics


def description(index=0):
    return {
        'schema_version': 1,
        'descriptor': descriptors()['descriptors'][index],
        'summary': dict(schema_version=1, format_valid=True, pair_count=3, ok=2, rejected=1,
                        request_payload_bytes=9, response_payload_bytes=4,
                        **dict.fromkeys(exchange.FALSE_FLAGS, False)),
        'pairs': [
            dict(request_id=request_id, operation='fixture-echo', status=status,
                 request_payload_bytes=size, response_payload_bytes=size if status == 'ok' else 0)
            for request_id, status, size in ((exchange.MAX_REQUEST_ID, 'ok', 4),
                                              (2, 'rejected', 5), (1, 'ok', 0))
        ],
    }


def attempts_doc():
    report = description()
    rows = []
    for pair, (job, number, state) in zip(report['pairs'], [
            (4294967, 1000, 'failed'), (2, 1, 'failed'), (1, 2, 'succeeded')], strict=True):
        pair['request_id'] = (job - 1) * 1000 + number
        rows.append(dict(job_id=job, attempt=number, request_id=pair['request_id'],
                         area_registered=job == 2, state=state))
    return dict(schema_version=1, scope='declared_fixture_attempts', source='saved_log',
                exchange=report, attempts=rows, **dict.fromkeys(exchange.ATTEMPT_FLAGS, False))


class ExchangeResourceTests(unittest.TestCase):
    def setUp(self):
        self.catalog = descriptors()
        self.inventory = demo_panel.fixture_inventory()

    def compare(self, data, **options):
        return catalog.compare_exchange(self.catalog, data, self.inventory, **options)

    def test_numeric_version_order_and_one_comparison_per_descriptor(self):
        original = deepcopy((self.catalog, self.inventory))
        for index, descriptor in enumerate(self.catalog['descriptors']):
            data = description(index)
            before = deepcopy(data)
            result = self.compare(data)
            self.assertEqual(result['catalog_position'], index + 1)
            self.assertEqual(result['descriptor_count'], 3)
            self.assertEqual(result['comparison'], resources.build(descriptor, self.inventory))
            self.assertEqual(result['exchange'], before)
            self.assertEqual(data, before)
            for key in (*catalog.FLAGS, 'transport_verified', 'same_host_verified',
                        'device_identity_verified', 'backend_verified'):
                self.assertIs(result[key], False)
            text = catalog.render_text(result)
            self.assertIn('4294967295 | fixture-echo | ok | 4 | 4', text)
            self.assertIn('2 | fixture-echo | rejected | 5 | 0', text)
            self.assertIn(descriptor['artifact_sha256'], text)
        self.assertEqual((self.catalog, self.inventory), original)

    def test_bound_report_is_an_independent_snapshot(self):
        for attempts in (False, True):
            with self.subTest(attempts=attempts):
                source = attempts_doc() if attempts else description()
                original = deepcopy(source)
                compare = catalog.compare_attempts if attempts else catalog.compare_exchange
                first = compare(self.catalog, source, self.inventory)
                second = compare(self.catalog, source, self.inventory)
                frozen = deepcopy(second)
                first['exchange']['descriptor']['requirements']['memory_mib'] += 1
                first['exchange']['pairs'][0]['request_payload_bytes'] += 1
                first['exchange']['summary']['ok'] = 0
                if attempts:
                    first['attempts'][0]['state'] = 'succeeded'
                self.assertEqual(source, original)
                self.assertEqual(second, frozen)
                (source['exchange'] if attempts else source)['descriptor']['backend'] = 'rocm'
                if attempts:
                    source['attempts'][0]['area_registered'] = True
                self.assertEqual(second, frozen)

    def test_same_name_and_version_do_not_allow_different_artifact_backend_or_requirements(self):
        for key, value in (('artifact_sha256', 'f' * 64), ('backend', 'rocm'),
                           ('adapter_version', '1.2.4'), ('adapter_id', 'absent')):
            data = description()
            data['descriptor'][key] = value
            exchange.validate_description(data)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.compare(data)
        for key in description()['descriptor']['requirements']:
            data = description()
            data['descriptor']['requirements'][key] += 1
            exchange.validate_description(data)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.compare(data)

    def test_unknowns_and_process_limits_survive_all_graphics_sources(self):
        for system in ('Linux', 'Windows'):
            raw = sample(system)
            summary = hardware_summary.parse_report(encoded(raw), output_format='json',
                                                     process_limits=True).encode('utf-8')
            data = description()
            graphics = saved_graphics()
            full = catalog.compare_exchange(self.catalog, data, raw, inventory_kind='process',
                                            **graphics)
            compact = catalog.compare_exchange(self.catalog, data,
                                               resources.decode(summary, len(summary)),
                                               inventory_kind='process-summary', **graphics)
            self.assertEqual(full, compact)
            self.assertIn('process_limits', full['comparison'])
            self.assertEqual(full['comparison'], resources.build(
                data['descriptor'], raw, inventory_kind='process', **graphics))
            self.assertNotIn(b'private-hostname', encoded(full))
            self.assertNotIn('private-hostname', catalog.render_text(full))

    def test_all_counts_are_strict_and_recomputed_from_the_pairs(self):
        for key, value in [('request_payload_bytes', 10), ('response_payload_bytes', 5),
                           ('pair_count', 2), ('ok', True), ('rejected', 1.0)]:
            data = description()
            data['summary'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.compare(data)
        data = description()
        data['summary'].update(ok=1, rejected=2)
        exchange.validate_summary(data['summary'])
        with self.assertRaises(ValueError):
            self.compare(data)

    def test_late_pair_fields_and_duplicates_are_rejected(self):
        for key, value in (('operation', 'other'), ('status', 'failed'), ('request_id', 2),
                           ('request_id', exchange.MAX_REQUEST_ID + 1), ('request_id', 0),
                           ('request_id', True), ('request_payload_bytes', 1),
                           ('response_payload_bytes', False), ('request_payload_bytes', -1),
                           ('payload', 'private'), ('request_payload_bytes', 65537)):
            data = description()
            data['pairs'][-1][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.compare(data)
        # Manter a soma de bytes inalterada também não dispensa o eco por par.
        data = description()
        data['pairs'][0]['response_payload_bytes'] -= 1
        data['pairs'][1]['response_payload_bytes'] += 1
        with self.assertRaises(ValueError):
            self.compare(data)

    def test_summary_alone_extra_fields_and_promotions_cannot_bind(self):
        for invalid in [None, [], description()['summary'], dict(description(), schema_version=True),
                        dict(description(), pairs=[]), dict(description(), extra=False)]:
            with self.assertRaises(ValueError):
                self.compare(invalid)
        for component, flags in [('summary', exchange.FALSE_FLAGS), ('descriptor', catalog.FLAGS)]:
            for flag in flags:
                data = description()
                data[component][flag] = True
                with self.subTest(component=component, flag=flag), self.assertRaises(ValueError):
                    self.compare(data)
        self.catalog['descriptors'][-1]['execution_authorized'] = True
        with self.assertRaises(ValueError):
            self.compare(description())

    def test_attempts_keep_exit_failure_distinct_from_a_valid_response(self):
        data = attempts_doc()
        original = deepcopy(data)
        result = catalog.compare_attempts(self.catalog, data, self.inventory)
        self.assertEqual(data, original)
        self.assertEqual(result['attempts'], data['attempts'])
        self.assertEqual(result['comparison'], self.compare(data['exchange'])['comparison'])
        for key in exchange.ATTEMPT_FLAGS:
            self.assertIs(result[key], False)
        text = catalog.render_text(result)
        self.assertIn('4294967 | 1000 | 4294967000 | falhou apesar do eco | não', text)
        self.assertIn('2 | 1 | 1001 | falhou | sim', text)
        self.assertIn('1 | 2 | 2 | concluída | não', text)

    def test_attempts_never_accept_unbound_keys_statuses_or_new_permissions(self):
        for key, value in (('attempt', True), ('attempt', 0), ('attempt', 1001),
                           ('job_id', 0), ('job_id', 4294968), ('job_id', True),
                           ('request_id', 1), ('request_id', True), ('request_id', 1001.0),
                           ('state', 'succeeded'), ('state', 'cancelled'), ('state', None),
                           ('area_registered', 1), ('key', 'hidden')):
            data = attempts_doc()
            data['attempts'][1][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                catalog.compare_attempts(self.catalog, data, self.inventory)
        for key in (*exchange.ATTEMPT_FLAGS, 'scope', 'schema_version', 'source', 'more'):
            for value in (True, 0, None):
                data = attempts_doc()
                data[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    exchange.validate_attempts(data)

    def test_attempts_reject_repeated_jobs_missing_rows_and_reordered_pairs(self):
        data = attempts_doc()
        data['attempts'][0].update(job_id=1, attempt=1, request_id=1)
        data['exchange']['pairs'][0]['request_id'] = 1
        exchange.validate_description(data['exchange'])
        with self.assertRaises(ValueError):
            exchange.validate_attempts(data)
        for modify in (list.pop, list.reverse, list.clear):
            data = attempts_doc()
            modify(data['attempts'])
            with self.assertRaises(ValueError):
                exchange.validate_attempts(data)

    def test_full_attempt_report_fits_the_same_bounded_reader(self):
        sample = attempts_doc()
        size = exchange.MAX_PAYLOAD_BYTES
        sample['attempts'] = [
            dict(job_id=i, attempt=1000, request_id=i * 1000,
                 area_registered=False, state='succeeded')
            for i in range(4294967, 4294967 - exchange.MAX_PAIRS, -1)]
        sample['exchange']['pairs'] = [
            dict(request_id=row['request_id'], operation='fixture-echo', status='ok',
                 request_payload_bytes=size, response_payload_bytes=size) for row in sample['attempts']]
        total = size * exchange.MAX_PAIRS
        sample['exchange']['summary'].update(pair_count=32, ok=32, rejected=0,
                                             request_payload_bytes=total, response_payload_bytes=total)
        exchange.validate_attempts(resources.decode(encoded(sample), exchange.MAX_DESCRIPTION_INPUT))

    def test_maximum_batch_and_strict_json_input(self):
        data = description()
        n, size = exchange.MAX_PAIRS, exchange.MAX_PAYLOAD_BYTES
        data['pairs'] = [dict(data['pairs'][0], request_id=exchange.MAX_REQUEST_ID - i,
                              request_payload_bytes=size, response_payload_bytes=size)
                         for i in range(n)]
        data['summary'].update(pair_count=n, ok=n, rejected=0, request_payload_bytes=n * size,
                               response_payload_bytes=n * size)
        payload = encoded(data)
        self.assertEqual(self.compare(resources.decode(payload, exchange.MAX_DESCRIPTION_INPUT)),
                         self.compare(data))
        for invalid in (b'{"x":false,"x":true}', b'{"x":0.0}', b'{"x":NaN}',
                        b'\xff', payload + b' ' * exchange.MAX_DESCRIPTION_INPUT):
            with self.assertRaises(ValueError):
                resources.decode(invalid, exchange.MAX_DESCRIPTION_INPUT)
