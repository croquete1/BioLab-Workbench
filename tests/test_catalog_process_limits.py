"""A matriz e a consulta de uma linha usam as mesmas observações declaradas."""
import copy
from hashlib import sha256
import json
import unittest

from scripts import adapter_catalog as catalog, adapter_resources as resources
from scripts import demo_panel, hardware_summary, metadata_report
from scripts.process_limits_summary import GUARDS
from tests.test_a2_process_limits import FIXTURES, MIB, encoded, pair
from tests.test_process_limits_summary import sample


def descriptors():
    return catalog.decode_catalog((FIXTURES / 'adapter-catalog-v1.json').read_bytes())


def saved_graphics(count=2):
    base = dict(schema_version=1, source='nvidia-smi', status='observed',
                received_records=count, device_identity_verified=False)
    return {
        'nvidia': dict(base, vram_known_records=count, driver_known_records=count,
                       compute_capabilities_verified=False, vram_distribution=[
                           dict(vram_total_bytes=(i + 1) * MIB, records=1) for i in range(count)]),
        'free_vram': dict(base, known_records=count, current_availability_verified=False,
                          distribution=[dict(free_bytes=i * MIB, records=1) for i in range(count)]),
    }


class CatalogLimitTests(unittest.TestCase):
    def test_existing_renderings_unchanged(self):
        data, raw = descriptors(), demo_panel.fixture_inventory()
        for module, item, digest, text_digest in (
            (catalog, data,
             '8324c6071ad411cc67dccf598695efb034dce569580bcae638175258634d10ac',
             '5c09cccdff0734435860cee1370a9d346050e40894c4716ea8eecab23acb68cb'),
            (resources, data['descriptors'][0],
             'a7923fb89c6339c639e71815e2a89e97ef81aa058ea549871109c8eb2a5472db',
             'a8d4b7bfffff4458f2966042479112dc25845330b1860ac187552be1afe6a35c'),
        ):
            for kind, source in (('inventory', raw), ('summary', hardware_summary.validate_inventory(raw))):
                result = module.build(item, source, inventory_kind=kind)
                self.assertEqual(result['schema_version'], 1)
                self.assertEqual(sha256(encoded(result)).hexdigest(), digest)
                self.assertEqual(sha256(module.render_text(result).encode()).hexdigest(), text_digest)

    def test_direct_and_matrix_match_a2_for_each_source_and_representation(self):
        data = descriptors()
        for system in ('Linux', 'Windows'):
            raw = sample(system)
            summary = json.loads(hardware_summary.parse_report(encoded(raw), output_format='json',
                                                               process_limits=True))
            for keys in ((), ('nvidia',), ('free_vram',), ('nvidia', 'free_vram')):
                options = {k: v for k, v in saved_graphics().items() if k in keys}
                matrix = catalog.build(data, raw, inventory_kind='process', **options)
                self.assertEqual(matrix, catalog.build(data, summary, inventory_kind='process-summary', **options))
                self.assertEqual(matrix['schema_version'], 2)
                self.assertTrue(all(matrix[flag] is False for flag in catalog.FLAGS))
                self.assertNotIn(b'private-hostname', encoded(matrix))
                self.assertNotIn('private-hostname', catalog.render_text(matrix))
                for entry, descriptor in zip(matrix['entries'], data['descriptors'], strict=True):
                    direct = resources.build(descriptor, summary, inventory_kind='process-summary', **options)
                    self.assertEqual(entry['comparison'], direct)
                    self.assertEqual(direct['schema_version'], 4)
                    model = metadata_report.build_report(
                        dict(pair(), inventory=raw), inventory_kind='process', adapter=descriptor,
                        structured_inventory=True, resource_comparison=True, **options)
                    comparison = model['resource_comparison']
                    self.assertEqual(direct, dict(comparison, schema_version=4, process_limits=model['process_limits']))
                    self.assertEqual(comparison['schema_version'], 3 if 'free_vram' in keys else 2 if keys else 1)
                    self.assertTrue(all(direct['process_limits'][flag] is False for flag in GUARDS))
                    self.assertTrue(all(direct[flag] is False for flag in catalog.FLAGS))
                    self.assertIs(direct['device_identity_verified'], False)

    def test_saved_graphics_alone_do_not_invent_limits_or_device_identity(self):
        data, raw, graphics = descriptors(), demo_panel.fixture_inventory(), saved_graphics()
        for keys, version in ((('nvidia',), 2), (('free_vram',), 3), (('nvidia', 'free_vram'), 3)):
            options = {name: graphics[name] for name in keys}
            matrix = catalog.build(data, raw, **options)
            self.assertEqual(matrix['schema_version'], 2)
            for entry in matrix['entries']:
                item = entry['comparison']
                self.assertEqual(item['schema_version'], version)
                self.assertNotIn('process_limits', item)
                for key in ('nvidia_vram', 'telemetry_vram'):
                    if key in item:
                        self.assertIs(item[key]['device_identity_verified'], False)
                        self.assertIs(item[key]['same_host_verified'], False)

    def test_maximum_matrix_has_independent_rows_and_preserves_input(self):
        raw, data, graphics = sample(), descriptors(), saved_graphics(256)
        raw['inventory']['graphics'] = dict(status='observed', devices=[
            dict(vram_status='observed', vram_total_bytes=(i + 1) * MIB) for i in range(256)])
        entries = [dict(data['descriptors'][i % 3], adapter_id=f'fixture-{i:02}') for i in range(32)]
        for i, item in enumerate(entries):
            item['requirements'] = dict(item['requirements'], memory_mib=i + 1)
        data.update(descriptor_count=len(entries), descriptors=entries)
        before = copy.deepcopy((raw, data, graphics))
        matrix = catalog.build(data, raw, inventory_kind='process', **graphics)
        self.assertEqual(matrix['descriptor_count'], 32)
        rows = [entry['comparison'] for entry in matrix['entries']]
        for i, row in enumerate(rows):
            for source, field in (('vram', 'total_bytes'), ('nvidia_vram', 'total_bytes'),
                                  ('telemetry_vram', 'free_bytes')):
                items = row[source]['distribution']
                self.assertEqual(len(items), 256)
                self.assertEqual(items[0][field], 0 if field == 'free_bytes' else MIB)
                if entries[i]['backend'] == 'cpu':
                    self.assertIsNone(items[0]['difference'])
                else:
                    self.assertEqual(items[0]['difference'], items[0][field] - row[source]['required_bytes'])
            memory = row['process_limits']['memory_comparison']
            self.assertEqual(memory['ceiling_minus_required_bytes'], {'memory_max_bytes': -(i + 1) * MIB})
        other = copy.deepcopy(rows[1])
        rows[0]['process_limits']['limits']['values']['cpu_quota_us'] = 1
        rows[0]['process_limits']['memory_comparison']['ceiling_minus_required_bytes']['memory_max_bytes'] = 1
        rows[0]['nvidia_vram']['distribution'][0]['total_bytes'] = 1
        rows[0]['telemetry_vram']['distribution'][0]['free_bytes'] = 1
        self.assertEqual(rows[1], other)
        self.assertEqual((raw, data, graphics), before)

    def test_partial_or_missing_observations_are_never_replaced(self):
        data = descriptors()
        for system, status in (('Windows', 'no_job'), ('Linux', 'partial')):
            raw = sample(system)
            values = (dict(cpu_quota_us=None, cpu_period_us=None, memory_max_bytes='max', pids_max=0)
                      if system == 'Linux' else None)
            raw['limits'].update(status=status, values=values)
            graphics = saved_graphics()
            graphics['nvidia'].update(status='partial', vram_known_records=1,
                                      vram_distribution=[dict(vram_total_bytes=MIB, records=1)])
            graphics['free_vram'].update(status='partial', known_records=0, distribution=[])
            matrix = catalog.build(data, raw, inventory_kind='process', **graphics)
            for entry in matrix['entries']:
                row = entry['comparison']
                section = row['process_limits']
                self.assertIsNone(section['cpu_quota_per_period'])
                self.assertEqual(section['limits'], raw['limits'])
                differences = section['memory_comparison']['ceiling_minus_required_bytes']
                self.assertTrue(differences and all(number is None for number in differences.values()))
                self.assertEqual(row['nvidia_vram']['unknown_vram_records'], 1)
                self.assertEqual(row['telemetry_vram']['unknown_vram_records'], 2)
                self.assertEqual(row['telemetry_vram']['distribution'], [])

    def test_closed_inputs_do_not_fall_back_to_another_representation(self):
        data, raw = descriptors(), sample()
        for build, item in ((resources.build, data['descriptors'][0]), (catalog.build, data)):
            for kind in ('inventory', 'summary', 'process-summary', 'auto', None):
                with self.assertRaises(ValueError):
                    build(item, raw, inventory_kind=kind)
            for flag in GUARDS:
                with self.assertRaises(ValueError):
                    build(item, dict(raw, **{flag: True}), inventory_kind='process')
            for invalid in (dict(raw, inventory=dict(raw['inventory'], os='Windows')),
                            dict(raw, limits=sample('Windows')['limits']),
                            dict(raw, limits=dict(raw['limits'], values=None))):
                with self.assertRaises(ValueError):
                    build(item, invalid, inventory_kind='process')
            bad = saved_graphics()
            bad['free_vram']['distribution'][1]['free_bytes'] = 0
            with self.assertRaises(ValueError):
                build(item, raw, inventory_kind='process', **bad)
            bad = saved_graphics()
            bad['nvidia']['device_identity_verified'] = True
            with self.assertRaises(ValueError):
                build(item, raw, inventory_kind='process', **bad)
        data['descriptors'][-1]['execution_authorized'] = True
        with self.assertRaises(ValueError):
            catalog.build(data, raw, inventory_kind='process', **saved_graphics())
