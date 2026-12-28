"""Comparação declarativa de catálogos, sem sondar o anfitrião."""
import base64
from contextlib import redirect_stderr
import copy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from scripts import a2_resource_changes, adapter_catalog, catalog_changes as app, catalog_html, demo_panel
from tests.test_catalog_process_limits import descriptors, saved_graphics
from tests.test_process_limits_summary import sample


def side(system='Linux'):
    return dict(inventory=sample(system), inventory_kind='process')


class ComparisonTests(unittest.TestCase):
    def test_entire_catalog_and_separate_sources(self):
        items = descriptors()
        left, right = side(), side()
        left.update(saved_graphics())
        right['inventory']['limits']['values'].update(memory_max_bytes=1024, cpu_quota_us=100000)
        originals = copy.deepcopy((items, left, right))
        result = app.compare(items, left, right)
        self.assertEqual((items, left, right), originals)
        self.assertEqual(result['descriptor_count'], len(items['descriptors']))
        self.assertFalse(any(result[key] for key in adapter_catalog.FLAGS))
        first = adapter_catalog.build(items, **left)
        last = adapter_catalog.build(items, **right)
        for row, a, b in zip(result['entries'], first['entries'], last['entries'], strict=True):
            self.assertEqual(row['adapter_id'], a['adapter_id'])
            self.assertEqual(row['adapter_version'], b['adapter_version'])
            self.assertEqual(row['resources'], a2_resource_changes.compare_resources(
                a['comparison'], b['comparison']))
            self.assertEqual(row['resources']['sources']['telemetry_vram']['state'], 'removed')
            delta = row['process_limits']['delta']
            self.assertEqual(delta['cpu_quota_per_period'], dict(numerator=1, denominator=2))
            self.assertEqual(delta['ceilings']['memory_max_bytes'], 1024)
        self.assertNotIn('private-hostname', json.dumps(result))
        self.assertIn('+1 024', app.render_html(result))

    def test_projected_sides_are_independent_snapshots(self):
        from scripts import catalog_model, process_limits_summary

        reading = process_limits_summary.project(sample())
        graphics = saved_graphics()
        inputs = dict(inventory=reading, inventory_kind='process-summary', **graphics)
        original = copy.deepcopy(inputs)
        report, sides = catalog_model.calculate(descriptors(), inputs, inputs)
        reference = copy.deepcopy((report, sides['current']))
        sides['previous']['inventory']['limits']['values']['cpu_quota_us'] = 1
        sides['previous']['nvidia']['vram_distribution'][0]['records'] = 42
        sides['previous']['free_vram']['distribution'][0]['records'] = 42
        self.assertEqual(inputs, original)
        self.assertEqual((report, sides['current']), reference)
        reading['limits']['values']['cpu_quota_us'] = 2
        graphics['nvidia']['vram_distribution'][0]['records'] = 3
        self.assertEqual((report, sides['current']), reference)

    def test_different_systems_are_not_subtracted(self):
        report = app.compare(descriptors(), side(), side('Windows'))
        self.assertTrue(all(entry['process_limits']['delta'] is None for entry in report['entries']))
        html = app.render_html(report)
        self.assertIn('Job Object', html)
        self.assertIn('cgroup', html)
        self.assertIn('Sem dados', html)

    def test_missing_and_unlimited_are_not_zero(self):
        left = dict(inventory=demo_panel.fixture_inventory())
        right = side()
        right['inventory']['limits']['values']['memory_max_bytes'] = 'max'
        report = app.compare(descriptors(), left, right)
        self.assertIn('sem teto', app.render_html(report))
        self.assertEqual(catalog_html.amount(0), '0')
        self.assertNotEqual(catalog_html.amount(None), catalog_html.amount(0))
        self.assertIsNone(report['entries'][0]['process_limits']['delta'])

    def test_html_is_passive_and_escaped(self):
        report = app.compare(descriptors(), side(), side())
        report['entries'][0]['adapter_id'] = '"><script>bad</script>'
        html = app.render_html(report, synthetic=True)
        self.assertIn('Exemplo sintético', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<script', html)
        self.assertNotIn('private-hostname', html)
        css = html.split('<style>')[1].split('</style>')[0]
        self.assertIn(base64.b64encode(sha256(css.encode()).digest()).decode(), html)
        self.assertIn("default-src 'none'", html)
        self.assertEqual(html.count('<table>'), report['descriptor_count'])

    def test_cli_no_partial_or_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            catalog, previous, current, out = (root / n for n in ('catalog', 'left', 'right', 'report'))
            catalog.write_text(json.dumps(descriptors()), encoding='utf-8')
            previous.write_text(json.dumps(sample()), encoding='utf-8')
            current.write_bytes(b'{"inventory":1,"inventory":2}')
            args = ['--catalog', str(catalog), '--previous', str(previous), '--previous-kind', 'process',
                    '--current', str(current), '--current-kind', 'process', '--format', 'json',
                    '--output', str(out)]
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(app.main(args), 2)
            self.assertIn('inválida', errors.getvalue())
            self.assertFalse(out.exists())
            current.write_text(json.dumps(sample('Windows')), encoding='utf-8')
            self.assertEqual(app.main(args), 0)
            expected = out.read_bytes()
            self.assertEqual(json.loads(expected), app.compare(descriptors(), side(), side('Windows')))
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(app.main(args), 1)
            self.assertIn('Destino existente', errors.getvalue())
            self.assertEqual(out.read_bytes(), expected)

    def test_rejects_bad_catalog_and_invalid_second_reading(self):
        bad = descriptors()
        bad['execution_authorized'] = True
        with self.assertRaises(ValueError):
            app.compare(bad, side(), side())
        bad_side = side()
        bad_side['inventory']['resources_reserved'] = True
        with self.assertRaises(ValueError):
            app.compare(descriptors(), side(), bad_side)

    def test_limit_and_stable_order(self):
        items = descriptors()
        first = items['descriptors'][0]
        items['descriptors'] = [dict(first, adapter_id=f'item-{i:02d}') for i in range(32)]
        items['descriptor_count'] = 32
        report = app.compare(items, side(), side())
        self.assertEqual([r['adapter_id'] for r in report['entries']],
                         [r['adapter_id'] for r in items['descriptors']])
        items['descriptors'].append(dict(first, adapter_id='item-32'))
        items['descriptor_count'] += 1
        with self.assertRaises(ValueError):
            app.compare(items, side(), side())
