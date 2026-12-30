"""O consumidor aceita apenas tetos coerentes com a plataforma declarada."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import demo_panel, hardware_summary as summary
from scripts.process_limits_summary import GUARDS


def sample(system='Linux'):
    inventory = {**demo_panel.fixture_inventory(), 'os': system, 'architecture': 'private-hostname'}
    if system == 'Linux':
        values = dict(cpu_quota_us=50000, cpu_period_us=100000, memory_max_bytes=0, pids_max='max')
        source = 'cgroup_v2_current'
    else:
        values = dict(cpu_mode='hard_cap', cpu_rate_per_10000=455, process_memory_bytes=None,
                      job_memory_bytes=536870912, active_process_limit=32)
        source = 'windows_job_current'
    return dict(schema_version=1, scope='local_process_observation', inventory=inventory,
                limits=dict(source=source, values=values, status='observed'),
                **{name: False for name in GUARDS})


def parse(data, fmt='text'):
    return summary.parse_report(json.dumps(data).encode(), output_format=fmt, process_limits=True)


class LimitSummaryTests(unittest.TestCase):
    def test_validated_readings_are_independent_in_both_directions(self):
        from scripts import a2_process_limits, process_limits_summary as limits

        for system in ('Linux', 'Windows'):
            for absent in (False, True):
                raw = sample(system)
                if absent:
                    raw['limits'].update(status='unavailable', values=None)
                saved = limits.project(raw)
                expected = copy.deepcopy(saved)
                verified = limits.validate_projection(saved)
                for kind, source in [('process', raw), ('process-summary', saved)]:
                    inventory, ceilings = a2_process_limits.read_inventory(source, kind)
                    inventory['graphics']['records'].clear()
                    inventory['cpu']['logical_count'] = 9999
                    ceilings['status'] = 'invalid'
                    if not absent:
                        ceilings['values'].clear()
                    self.assertEqual(saved, expected)
                    self.assertEqual(limits.project(raw), expected)
                raw['limits'].clear()
                self.assertEqual(saved, expected)
                saved['limits'].clear()
                saved['inventory_summary']['cpu'].clear()
                saved['execution_authorized'] = True
                self.assertEqual(verified, expected)

    def test_linux_quota_is_not_affinity_or_free_ram(self):
        rendered = parse(sample())
        self.assertIn('50000 µs por período de 100000 µs', rendered)
        self.assertIn('Memória do grupo  0 bytes', rendered)
        self.assertIn('Tarefas do grupo  sem teto neste grupo', rendered)
        self.assertNotIn('private-hostname', rendered)

    def test_windows_rate_and_projection(self):
        data = sample('Windows')
        self.assertIn('4,55%', parse(data))
        text = parse(data, 'json')
        self.assertNotIn('private-hostname', text)
        projected = json.loads(text)
        self.assertEqual(projected['scope'], 'declared_process_summary')
        self.assertEqual(projected['limits'], data['limits'])
        self.assertEqual(projected['inventory_summary'], summary.validate_inventory(data['inventory']))
        for key in GUARDS:
            self.assertIs(projected[key], False)

    def test_partial_and_absent(self):
        partial = sample()
        partial['limits']['values']['memory_max_bytes'] = None
        partial['limits']['status'] = 'partial'
        self.assertIn('sem valor reportado', parse(partial))
        other = sample('Windows')
        other['limits']['values'].update(cpu_mode='other', cpu_rate_per_10000=None)
        other['limits']['status'] = 'partial'
        self.assertIn('outro modo de controlo', parse(other))
        for status in ('no_job', 'invalid', 'unavailable', 'unstable', 'unsupported'):
            data = sample('Windows')
            data['limits'].update(status=status, values=None)
            self.assertIsNone(json.loads(parse(data, 'json'))['limits']['values'])

    def test_no_downgrade_to_inventory_or_foreign_scope(self):
        data = sample()
        with self.assertRaises(ValueError):
            summary.parse_report(json.dumps(data).encode())
        for wrong in (data['inventory'], dict(data, schema_version=True), dict(data, extra=False),
                      dict(data, scope='declared_process_summary'),
                      dict(data, limits=sample('Windows')['limits']),
                      dict(data, inventory=dict(data['inventory'], compute_capabilities_verified=True)),
                      dict(data, limits=dict(data['limits'], status='no_job', values=None))):
            with self.assertRaises(ValueError):
                parse(wrong)

    def test_all_authority_claims_rejected(self):
        for key in GUARDS:
            for forged in (True, 0, 'false', None):
                with self.subTest(key=key, forged=forged), self.assertRaises(ValueError):
                    parse(dict(sample(), **{key: forged}))

    def test_units_and_types_are_strict(self):
        for system, key, value in (
            ('Windows', 'cpu_rate_per_10000', 0), ('Windows', 'cpu_rate_per_10000', 10001),
            ('Windows', 'cpu_rate_per_10000', None), ('Windows', 'cpu_mode', 'other'),
            ('Windows', 'active_process_limit', 2**32), ('Windows', 'process_memory_bytes', True),
            ('Windows', 'extra', 1), ('Linux', 'cpu_quota_us', 0), ('Linux', 'cpu_period_us', None),
            ('Linux', 'cpu_quota_us', '0.5'), ('Linux', 'cpu_period_us', 'max'),
            ('Linux', 'memory_max_bytes', 2**64), ('Linux', 'memory_max_bytes', None),
            ('Linux', 'pids_max', 1.0), ('Linux', 'pids_max', 'max\n'), ('Linux', 'extra', False),
        ):
            data = sample(system)
            data['limits']['values'][key] = value
            with self.subTest(system=system, key=key, value=value), self.assertRaises(ValueError):
                parse(data)

    def test_real_reader_rejects_tampering_without_partial_output(self):
        good = sample()
        bad = copy.deepcopy(good)
        bad['limits']['values']['memory_max_bytes'] = 'private-hostname'
        raw = json.dumps(good).encode()
        duplicate = raw.replace(b'"cpu_period_us":', b'"cpu_period_us": 1, "cpu_period_us":')
        for args in (['-m', 'scripts.hardware_summary'], ['scripts/hardware_summary.py']):
            for payload in (raw, duplicate, json.dumps(bad).encode()):
                tool = subprocess.run(
                    [sys.executable, '-s', '-S', '-B', *args, '--process-limits'],
                    cwd=Path(__file__).resolve().parents[1], capture_output=True, input=payload, timeout=15,
                )
                if payload == raw:
                    self.assertEqual((tool.returncode, tool.stderr), (0, b''))
                    self.assertEqual(tool.stdout, parse(good).encode())
                else:
                    self.assertEqual((tool.returncode, tool.stdout), (2, b''))
                    self.assertNotIn(b'private-hostname', tool.stderr)
