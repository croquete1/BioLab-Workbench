"""Variações de recursos A2 sobre dados fictícios, sem consultar hardware."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import a2_compare, a2_verify, metadata_report, nvidia_inventory, nvidia_telemetry
from tests.test_a2_verify import encode, inputs
from tests.test_nvidia_summary import observation
from tests.test_telemetry_resources import fixture

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 ** 2


def documents():
    payload, opts = inputs()
    opts.update(structured_inventory=True, resource_comparison=True,
                nvidia_payload=encode(observation()), telemetry_payload=encode(fixture()))
    current = json.loads(payload)
    current['inventory']['memory']['available_bytes'] = 3072 * MIB
    adapter = json.loads(opts['adapter_payload'])
    adapter['requirements'].update(cpu_threads=6, memory_mib=3072, timeout_s=700)
    return (payload, opts), (encode(current), dict(opts, adapter_payload=encode(adapter)))


def export(doc, kind='json'):
    data, options = doc
    return metadata_report.parse_report(data, output_format=kind, **options)


def read(doc):
    return a2_verify.verify_json(export(doc))


def compare(old, new):
    return a2_compare.compare_verified(old, new, include_resource_changes=True)


def resources(report):
    return report['sections']['resource_comparison']['changes']


class ResourceChangeTests(unittest.TestCase):
    def test_exact_deltas_and_legacy_bytes(self):
        old, new = map(read, documents())
        before = copy.deepcopy((old, new))
        default = a2_compare.compare_verified(old, new)
        # Bytes medidos no código anterior ao novo modo.
        self.assertEqual(sha256(encode(default)).hexdigest(),
                         '6a82631c7943dae1e0513b4e7426a5460f83eee71cd3d744090c71102c543a39')
        self.assertEqual(sha256(a2_compare.render_text(default).encode()).hexdigest(),
                         '47e9fb5a64f5948aebfa43600bc9b58157df31cf01f15e3eccd75638e461f8af')
        changes = resources(compare(old, new))
        self.assertEqual(changes['timeout_s_declared']['delta'], 100)
        cpu = changes['values']['cpu_process_logical']
        self.assertEqual(cpu['unit'], 'threads')
        self.assertEqual(cpu['required']['delta'], 2)
        self.assertEqual(cpu['observed']['delta'], 0)
        self.assertEqual(cpu['difference']['delta'], -2)
        ram = changes['values']['ram_available']
        self.assertEqual(ram['unit'], 'bytes')
        self.assertEqual(ram['observed']['previous'], 0)
        self.assertEqual(ram['observed']['delta'], 3072 * MIB)
        self.assertEqual(ram['required']['delta'], 1024 * MIB)
        self.assertEqual(ram['difference']['delta'], 2048 * MIB)
        self.assertEqual(changes['values']['ram_total']['difference']['delta'], -1024 * MIB)
        self.assertEqual(changes['values']['disk_available']['difference']['delta'], 0)
        self.assertEqual((old, new), before)
        for option in (None, '', 0, 1, 'true', {}):
            with self.assertRaises(ValueError):
                a2_compare.compare_verified(old, new, include_resource_changes=option)

    def test_source_separation_unknowns_and_zero(self):
        left, (right, options) = documents()
        hardware = json.loads(right)
        hardware['inventory']['cpu'].update(process_logical_count=None, process_count_source=None)
        hardware['inventory']['graphics']['devices'][0].update(vram_status='observed',
                                                                vram_total_bytes=4096 * MIB)
        options.update(nvidia_payload=encode(nvidia_inventory.result('unavailable')),
                       telemetry_payload=encode(nvidia_telemetry.result('observed', [])))
        old, new = read(left), read((encode(hardware), options))
        data = resources(compare(old, new))
        cpu = data['values']['cpu_process_logical']
        self.assertIsNone(cpu['observed']['current'])
        self.assertEqual(cpu['difference']['state'], 'unknown')
        self.assertIsNone(cpu['difference']['delta'])
        graphic, nvidia, free = (data['sources'][k] for k in ('vram', 'nvidia_vram', 'telemetry_vram'))
        self.assertEqual(graphic['distribution'][0]['total_bytes'], 4096 * MIB)
        self.assertEqual(graphic['distribution'][0]['record_count']['previous'], 0)
        self.assertIsNone(graphic['distribution'][0]['difference']['previous'])
        self.assertEqual(graphic['unknown_vram_records']['current'], 1)
        self.assertEqual([r['total_bytes'] for r in nvidia['distribution']], [4096 * MIB, 8192 * MIB])
        self.assertIsNone(nvidia['received_records']['current'])
        self.assertTrue(all(r['record_count']['current'] is None for r in nvidia['distribution']))
        self.assertEqual([r['free_bytes'] for r in free['distribution']], [0, 7000 * MIB])
        self.assertEqual(free['received_records']['current'], 0)
        self.assertEqual(free['distribution'][1]['record_count']['delta'], -2)
        self.assertTrue(all(r['difference']['current'] is None for r in free['distribution']))
        self.assertEqual(free['distribution'][0]['difference']['previous'], -1024 * MIB)

    def test_schema_boundaries_and_no_request(self):
        (payload, options), _ = documents()
        old = read((payload, options))
        adapter = json.loads(options['adapter_payload'])
        adapter.update(backend='cpu')
        adapter['requirements']['vram_mib'] = 0
        cpu = read((payload, dict(options, adapter_payload=encode(adapter))))
        changes = resources(compare(old, cpu))
        self.assertIs(changes['vram_request']['requested']['current'], False)
        self.assertIsNone(changes['vram_request']['requested']['delta'])
        self.assertIsNone(changes['sources']['nvidia_vram']['distribution'][0]['difference']['current'])
        del options['telemetry_payload']
        middle = read((payload, options))
        del options['nvidia_payload']
        first = read((payload, options))
        for earlier, version, absent in ((first, 1, 'nvidia_vram'), (middle, 2, 'telemetry_vram')):
            forward = resources(compare(earlier, old))
            reverse = resources(compare(old, earlier))
            self.assertEqual((forward['previous_version'], forward['current_version']), (version, 3))
            self.assertEqual(forward['sources'][absent]['state'], 'added')
            self.assertEqual(reverse['sources'][absent]['state'], 'removed')
            self.assertIsNone(forward['sources'][absent]['received_records']['previous'])
            self.assertTrue(all(r['record_count']['delta'] is None
                                for r in forward['sources'][absent]['distribution']))

    def test_missing_projection_never_implies_a_measurement(self):
        (payload, options), _ = documents()
        empty = read((payload, {}))
        model = read((payload, options))
        for old, new, state in ((empty, empty, 'absent_both'), (model, empty, 'removed'),
                                (empty, model, 'added')):
            report = compare(old, new)
            self.assertEqual(report['sections']['resource_comparison']['state'], state)
            changes = resources(report)
            self.assertIsNone(changes['values']['ram_available']['required']['delta'])
            self.assertEqual(changes['values']['ram_available']['observed']['state'], 'unknown')
            self.assertIn('não inclui', a2_compare.render_text(report))

    def test_all_formats_are_equal_no_extra_access_or_private_identifiers(self):
        old, new = documents()
        expected = compare(read(old), read(new))
        with tempfile.TemporaryDirectory() as folder, patch.object(
                nvidia_telemetry, 'capture', side_effect=AssertionError('consulta inesperada')):
            a, b = Path(folder) / 'a', Path(folder) / 'b'
            for prev in ('json', 'zip'):
                for curr in ('json', 'zip'):
                    a.write_bytes(export(old, prev))
                    b.write_bytes(export(new, curr))
                    report = a2_compare.compare_files(a, b, previous_kind=prev, current_kind=curr,
                                                      include_resource_changes=True)
                    self.assertEqual(report, expected)
        for section in (expected, resources(expected)):
            for name, value in section.items():
                if name.endswith('_verified') or name in ('execution_authorized', 'resources_reserved'):
                    self.assertIs(value, False)
        for output in (encode(expected), a2_compare.render_text(expected).encode()):
            for private in (b'private-', b'fixture-adapter', b'620.70', b'0000:01:00.0', b'abcdef012345'):
                self.assertNotIn(private, output)

    def test_cli_verifies_before_publication(self):
        old, new = documents()
        with tempfile.TemporaryDirectory() as folder:
            a, b, out = (Path(folder) / name for name in ('old', 'new', 'out'))
            a.write_bytes(export(old, 'zip'))
            b.write_bytes(export(new))
            args = ['--previous', str(a), '--previous-kind', 'zip',
                    '--current', str(b), '--current-kind', 'json',
                    '--resource-changes', '--include-vram-distribution']

            def invoke(*args):
                return subprocess.run([sys.executable, '-m', 'scripts.a2_compare', *args],
                                      cwd=ROOT, timeout=15, capture_output=True)

            result = invoke(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = a2_compare.compare_verified(read(old), read(new), include_resource_changes=True,
                                                   include_vram_distribution=True)
            self.assertEqual(result.stdout, encode(expected))
            write = [*args, '--output', str(out), '--format', 'text']
            saved = invoke(*write)
            self.assertEqual((saved.returncode, saved.stdout), (0, b''))
            self.assertEqual(out.read_bytes(), a2_compare.render_text(expected).encode())
            self.assertIn('Processadores lógicos visíveis ao processo'.encode(), out.read_bytes())
            self.assertIn(b'quotas do grupo do processo', out.read_bytes())
            self.assertNotEqual(invoke(*write).returncode, 0)
            self.assertEqual(out.read_bytes(), a2_compare.render_text(expected).encode())
            out.unlink()
            model = read(new)
            model['resource_comparison']['values']['ram_available']['observed'] = True
            b.write_bytes(encode(model))
            failure = invoke(*write)
            self.assertEqual((failure.returncode, failure.stdout, out.exists()), (2, b'', False))
