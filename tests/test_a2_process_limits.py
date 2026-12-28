"""Conferir observações sintéticas A2 preservando limites e unidades."""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from scripts import a2_compare, a2_verify, hardware_summary, metadata_html, metadata_package, metadata_report
from scripts.process_limits_summary import GUARDS
from tests.test_process_limits_summary import sample

FIXTURES = Path(__file__).parent / 'fixtures'
MIB = 1024 ** 2


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


def pair():
    return dict(schema_version=1,
                references=json.loads((FIXTURES / 'a2-current-v1.json').read_bytes()),
                comparison=json.loads((FIXTURES / 'panel-comparison-v1.json').read_bytes()))


def export(observation, *, kind='process', fmt='json', memory=2048):
    options = dict(inventory_kind=kind, structured_inventory=True, output_format=fmt)
    if memory is not None:
        adapter = json.loads((FIXTURES / 'adapter-describe-v1.json').read_bytes())
        adapter['requirements']['memory_mib'] = memory
        options.update(adapter_payload=encoded(adapter), resource_comparison=True)
    return metadata_report.parse_report(encoded(pair()), inventory_payload=encoded(observation), **options)


def read(observation, **kwargs):
    return a2_verify.verify_json(export(observation, **kwargs))


def changes(before, after):
    return a2_compare.compare_verified(
        before, after, include_resource_changes=True)['sections']['process_limits']['changes']


class Sections(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = []
        self.aria = []

    def handle_starttag(self, tag, attrs):
        attrib = dict(attrs)
        if 'id' in attrib:
            self.ids.append(attrib['id'])
        if 'href' in attrib:
            self.links.append(attrib['href'])
        if 'aria-labelledby' in attrib:
            self.aria.append(attrib['aria-labelledby'])
        if tag in ('script', 'img', 'iframe', 'object', 'form') or 'src' in attrib:
            raise AssertionError('elemento externo ou ativo')


class ProcessReportTests(unittest.TestCase):
    def test_explicit_kinds_and_no_silent_loss(self):
        raw = sample()
        summary = json.loads(hardware_summary.parse_report(encoded(raw), output_format='json', process_limits=True))
        for kind, value in (('process', raw), ('process-summary', summary)):
            for fmt in ('json', 'html', 'zip'):
                with self.assertRaises(ValueError):
                    metadata_report.parse_report(encoded(dict(pair(), inventory=value)),
                                                 inventory_kind=kind, output_format=fmt)
            for wrong in ('inventory', 'summary', 'process', 'process-summary'):
                if kind != wrong:
                    with self.subTest(wrong=wrong, kind=kind), self.assertRaises(ValueError):
                        export(value, kind=wrong)

    def test_projection_roundtrip_zip_html_privacy_and_structure(self):
        for system in ('Linux', 'Windows'):
            raw = sample(system)
            raw['inventory']['graphics']['devices'][0]['name'] = 'private-device'
            summary = json.loads(hardware_summary.parse_report(
                encoded(raw), output_format='json', process_limits=True))
            for memory in (None, 2048):
                direct = export(raw, memory=memory)
                model = a2_verify.verify_json(direct)
                section = model['process_limits']
                self.assertEqual(section['limits'], raw['limits'])
                self.assertEqual(section['memory_comparison'] is None, memory is None)
                self.assertTrue(all(section[k] is False for k in GUARDS))
                self.assertEqual(model['inventory_details'], summary['inventory_summary'])
                for fmt in ('json', 'html', 'zip'):
                    result = export(raw, fmt=fmt, memory=memory)
                    self.assertEqual(result, export(summary, kind='process-summary', fmt=fmt, memory=memory))
                    self.assertNotIn(b'private-', result)
                    if fmt == 'zip':
                        self.assertEqual(a2_verify.verified_zip_model(result), model)
                    if fmt == 'html':
                        self.assertEqual(result, metadata_html.render_report(model).encode())
                        parsed = Sections()
                        parsed.feed(result.decode())
                        self.assertEqual(len(parsed.ids), len(set(parsed.ids)))
                        self.assertTrue(all(link.startswith('#') and link[1:] in parsed.ids for link in parsed.links))
                        self.assertIn('#processo', parsed.links)
                        self.assertTrue(set(parsed.aria) <= set(parsed.ids))
                        self.assertIn('titulo-processo', parsed.aria)

    def test_reject_tampered_json_and_repacked_archive(self):
        model = read(sample())
        for field, value in (
            ('schema_version', True), ('scope', 'local_process_observation'),
            ('extra', 1), ('cpu_quota_per_period', {'numerator': True, 'denominator': 2}),
            ('cpu_quota_per_period', {'numerator': 1, 'denominator': 2.0}),
            ('cpu_quota_per_period', {'numerator': 2, 'denominator': 4}),
            ('memory_comparison', None), ('memory_comparison', {'required_bytes': 0}),
            *((flag, 0) for flag in GUARDS), *((flag, True) for flag in GUARDS),
        ):
            forged = copy.deepcopy(model)
            forged['process_limits'][field] = value
            body = encoded(forged)
            package = metadata_package.build_package(body, metadata_html.render_report(model).encode())
            with self.subTest(field=field), self.assertRaises(ValueError):
                a2_verify.verify_json(body)
            with self.assertRaises(ValueError):
                a2_verify.verify_zip(package)
        with self.assertRaises(ValueError):
            a2_verify.verify_json(encoded({k: v for k, v in model.items() if k != 'inventory_details'}))
        changed_html = metadata_html.render_report(model).replace('1/2 CPU', '2 CPU').encode()
        with self.assertRaises(ValueError):
            a2_verify.verify_zip(metadata_package.build_package(encoded(model), changed_html))

    def test_disagreeing_totals_even_if_html_matches_and_hashes_recomputed(self):
        model = read(sample('Windows'))
        comp = model['process_limits']['memory_comparison']
        comp['ceiling_minus_required_bytes']['job_memory_bytes'] += 1
        package = metadata_package.build_package(encoded(model), metadata_html.render_report(model).encode())
        with self.assertRaises(ValueError):
            a2_verify.verify_zip(package)
        del model['process_limits']['memory_comparison']
        with self.assertRaises(ValueError):
            a2_verify.verify_json(encoded(model))

    def test_duplicate_keys_unexpected_source_and_mixed_records(self):
        doc = sample()
        with self.assertRaises(ValueError):
            metadata_report.parse_report(encoded(pair()), inventory_kind='process', structured_inventory=True,
                                         inventory_payload=encoded(doc).replace(
                                             b'"pids_max":', b'"pids_max":12,"pids_max":'))
        projected = json.loads(hardware_summary.parse_report(encoded(doc), output_format='json', process_limits=True))
        for field, value in (('status', 'no_job'), ('status', 'partial'), ('source', 'windows_job_current'),
                             ('source', 'unknown'), ('source', None), ('values', None), ('host', 'private')):
            modified = dict(projected, limits=dict(projected['limits'], **{field: value}))
            with self.assertRaises(ValueError):
                export(modified, kind='process-summary')
        for field in GUARDS:
            with self.assertRaises(ValueError):
                export(dict(projected, **{field: 0}), kind='process-summary')
        with self.assertRaises(ValueError):
            export(dict(projected, inventory_summary=dict(projected['inventory_summary'], extra=1)),
                   kind='process-summary')
        with self.assertRaises(ValueError):
            export(dict(doc, inventory=dict(doc['inventory'], os='Windows')))

    def test_limit_comparison_is_a_snapshot_even_with_the_same_input(self):
        before = read(sample())
        original = copy.deepcopy(before)
        first = changes(before, before)
        second = changes(before, before)
        reference = copy.deepcopy(second)
        first['previous']['limits']['values']['cpu_quota_us'] = 1
        self.assertEqual(before, original)
        self.assertEqual(first['current'], reference['current'])
        self.assertEqual(second, reference)
        before['process_limits']['limits']['values']['cpu_quota_us'] = 2
        self.assertEqual(second, reference)

    def test_exact_fractional_quota_periods_and_unbounded_integer_arithmetic(self):
        before, after = sample(), sample()
        before['limits']['values'].update(cpu_quota_us=2, cpu_period_us=3, pids_max=19)
        after['limits']['values'].update(cpu_quota_us=4, cpu_period_us=8, pids_max=14, memory_max_bytes=128*MIB)
        old, new = read(before), read(after, memory=3072)
        delta = changes(old, new)['delta']
        self.assertEqual(delta['cpu_quota_per_period'], dict(numerator=-1, denominator=6))
        self.assertEqual(delta['ceilings'], dict(memory_max_bytes=128*MIB, pids_max=-5))
        self.assertEqual(delta['ceiling_minus_required_bytes']['memory_max_bytes'], (128 - 1024)*MIB)
        self.assertEqual(changes(new, old)['delta']['cpu_quota_per_period'], dict(numerator=1, denominator=6))
        after['limits']['values'].update(cpu_quota_us=2**64 - 1, cpu_period_us=2**64 - 2)
        ratio = changes(old, read(after))['delta']['cpu_quota_per_period']
        self.assertEqual(ratio['numerator'] * (3 * (2**64 - 2)), (2**64 + 1) * ratio['denominator'])
        with self.assertRaises(ValueError):
            after['limits']['values']['cpu_quota_us'] += 1
            read(after)

    def test_missing_max_zero_and_partial_are_distinct(self):
        before, after = sample(), sample()
        before['limits']['values'].update(cpu_quota_us='max', pids_max=0, memory_max_bytes='max')
        after['limits']['values'].update(cpu_quota_us=None, cpu_period_us=None, pids_max=0)
        after['limits']['status'] = 'partial'
        old, new = read(before), read(after)
        self.assertIsNone(old['process_limits']['cpu_quota_per_period'])
        old_differences = old['process_limits']['memory_comparison']['ceiling_minus_required_bytes']
        new_differences = new['process_limits']['memory_comparison']['ceiling_minus_required_bytes']
        self.assertIsNone(old_differences['memory_max_bytes'])
        self.assertEqual(new_differences['memory_max_bytes'], -2048 * MIB)
        report = changes(old, new)
        self.assertEqual(report['delta']['ceilings'], dict(pids_max=0, memory_max_bytes=None))
        self.assertIsNone(report['delta']['cpu_quota_per_period'])
        self.assertIsNone(report['delta']['ceiling_minus_required_bytes']['memory_max_bytes'])
        text = a2_compare.render_text(a2_compare.compare_verified(old, new, include_resource_changes=True))
        for part in ('sem teto neste grupo', 'sem valor reportado', 'Tarefas do grupo  0', 'parcial'):
            self.assertIn(part, text)

    def test_windows_per_process_and_job_separate_from_host(self):
        a, b = sample('Windows'), sample('Windows')
        b['limits']['values'].update(cpu_rate_per_10000=342, process_memory_bytes=100,
                                     job_memory_bytes=256*MIB, active_process_limit=8)
        previous, current = read(a), read(b)
        projected = current['process_limits']['memory_comparison']
        self.assertEqual(projected['ceiling_minus_required_bytes'],
                         dict(process_memory_bytes=100-2048*MIB, job_memory_bytes=-1792*MIB))
        self.assertEqual(current['resource_comparison']['values']['ram_total']['observed'], 8192*MIB)
        report = changes(previous, current)
        self.assertIsNone(report['delta']['cpu_quota_per_period'])
        self.assertEqual(report['delta']['ceilings'], dict(active_process_limit=-24, cpu_rate_per_10000=-113,
                                                          process_memory_bytes=None, job_memory_bytes=-256*MIB))
        for name in (*GUARDS, 'same_group_verified'):
            self.assertIs(report[name], False)
        text = a2_compare.render_text(a2_compare.compare_verified(previous, current, include_resource_changes=True))
        self.assertIn('3,42%', text)
        self.assertIn('4,55%', text)

    def test_no_invented_delta_between_origins_or_missing_sections(self):
        linux, windows = read(sample()), read(sample('Windows'))
        self.assertIsNone(changes(linux, windows)['delta'])
        legacy = read(sample()['inventory'], kind='inventory')
        self.assertNotIn('process_limits', legacy)
        self.assertNotIn('process_limits', a2_compare.compare_verified(legacy, legacy)['sections'])
        for old, new, state in ((legacy, linux, 'added'), (windows, legacy, 'removed')):
            self.assertIsNone(changes(old, new)['delta'])
            self.assertEqual(a2_compare.compare_verified(old, new)['sections']['process_limits'], {'state': state})
        for status in ('unavailable', 'unsupported', 'invalid', 'unstable', 'no_job'):
            raw = sample('Windows')
            raw['limits'].update(status=status, values=None)
            self.assertIsNone(changes(windows, read(raw))['delta'])
        raw = sample()
        raw['inventory']['os'] = 'Other'
        raw['limits'].update(status='unsupported', source=None, values=None)
        self.assertIsNone(changes(linux, read(raw))['delta'])


if __name__ == '__main__':
    unittest.main()
