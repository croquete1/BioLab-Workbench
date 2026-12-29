"""Requisitos e inventário: comparação aritmética, sem hardware ou admissão."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import adapter_catalog as catalog, adapter_resources as resources
from scripts import benchmark_adapter_catalog as benchmark
from scripts.hardware_summary import validate_inventory
from tests.fixtures.local_git import FOREGROUND_GIT, fixture_environment
from tests.test_hardware_summary import fixture

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = Path(__file__).parent / 'fixtures' / 'adapter-describe-v1.json'
MIB = resources.MIB


def inputs():
    adapter = json.loads(ADAPTER.read_text(encoding='utf-8'))
    hardware = fixture()
    hardware['memory'].update(total_bytes=4096 * MIB, available_bytes=2048 * MIB - 1)
    hardware['storage'].update(total_bytes=1024 * MIB, used_bytes=512 * MIB,
                               available_bytes=512 * MIB)
    hardware['graphics']['devices'] = [
        {'vram_status': 'observed', 'vram_total_bytes': 768 * MIB},
        {'vram_status': 'observed', 'vram_total_bytes': 768 * MIB},
        {'vram_status': 'unavailable', 'vram_total_bytes': None},
    ]
    return adapter, hardware


def encode(data):
    return json.dumps(data).encode('utf-8')


class AdapterResourceTests(unittest.TestCase):
    def test_exact_differences_and_immutable_inputs(self):
        adapter, hardware = inputs()
        before = copy.deepcopy((adapter, hardware))
        report = resources.build(adapter, hardware)
        self.assertEqual((adapter, hardware), before)
        self.assertEqual(report['values']['cpu_process_logical']['difference'], 0)
        self.assertEqual(report['values']['ram_total']['difference'], 2048 * MIB)
        self.assertEqual(report['values']['ram_available']['difference'], -1)
        self.assertEqual(report['values']['disk_available']['difference'], 0)
        self.assertEqual(report['vram']['distribution'], [
            {'total_bytes': 768 * MIB, 'record_count': 2, 'difference': -256 * MIB}])
        self.assertEqual(report['vram']['unknown_vram_records'], 1)
        self.assertTrue(all(value is False for key, value in report.items()
                            if key.endswith(('_verified', '_authorized', '_reserved'))))
        self.assertFalse(report['vram']['available_vram_verified'])
        self.assertNotIn('adapter_id', report)
        self.assertNotIn('artifact_sha256', report)

    def test_unknown_not_zero_and_no_cpu_total_fallback(self):
        adapter, hardware = inputs()
        hardware['cpu'].update(process_logical_count=None, process_count_source=None)
        hardware['memory'].update(status='partial', available_bytes=None)
        hardware['storage'].update(available_bytes=0)
        hardware['graphics'] = {'status': 'unavailable', 'devices': []}
        report = resources.build(adapter, hardware)
        self.assertIsNone(report['values']['cpu_process_logical']['observed'])
        self.assertIsNone(report['values']['ram_available']['difference'])
        self.assertEqual(report['values']['disk_available']['observed'], 0)
        self.assertEqual(report['values']['disk_available']['difference'], -512 * MIB)
        self.assertIsNone(report['vram']['received_records'])
        self.assertIsNone(report['vram']['unknown_vram_records'])
        self.assertEqual(report['vram']['distribution'], [])
        hardware['graphics']['status'] = 'observed'
        report = resources.build(adapter, hardware)
        self.assertEqual(report['vram']['received_records'], 0)
        self.assertEqual(report['vram']['unknown_vram_records'], 0)

    def test_cpu_backend_and_summary_equivalence(self):
        adapter, hardware = inputs()
        adapter['backend'] = 'cpu'
        adapter['requirements']['vram_mib'] = 0
        report = resources.build(adapter, hardware)
        self.assertEqual(report, resources.build(adapter, validate_inventory(hardware),
                                                  inventory_kind='summary'))
        self.assertFalse(report['vram']['requested'])
        self.assertIsNone(report['vram']['distribution'][0]['difference'])
        self.assertIn('CPU: sem pedido de VRAM.', resources.render_text(report))
        hardware['graphics']['devices'].reverse()
        self.assertEqual(report, resources.build(adapter, hardware))

    def test_reject_invalid_contracts_and_size_before_output(self):
        adapter, hardware = inputs()
        for change in (
                lambda a, h: a.update(execution_authorized=True),
                lambda a, h: a['requirements'].update(memory_mib=True),
                lambda a, h: h['memory'].update(available_bytes=2**64),
                lambda a, h: h['cpu'].update(process_logical_count=99),
                lambda a, h: h.update(compute_capabilities_verified=True)):
            a, h = copy.deepcopy((adapter, hardware))
            change(a, h)
            with self.assertRaises(ValueError):
                resources.parse_report(encode(a), encode(h))
        for bad in (b'null', b'{"a":1,"a":2}', b' ' * (resources.MAX_ADAPTER + 1)):
            with self.assertRaises(ValueError):
                resources.parse_report(bad, encode(hardware))
        with self.assertRaises(ValueError):
            resources.parse_report(encode(adapter), encode(hardware), inventory_kind='summary')
        with self.assertRaises(ValueError):
            resources.parse_report(encode(adapter), encode(hardware), output_format='bad')

    def test_cli_json_text_and_exclusive_output(self):
        adapter, hardware = inputs()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'inventario.json'
            path.write_bytes(encode(hardware))
            cmd = [sys.executable, '-m', 'scripts.adapter_resources', '--adapter', str(ADAPTER),
                   '--inventory', str(path)]

            def run(*args):
                return subprocess.run(cmd + list(args), cwd=ROOT, capture_output=True, timeout=30)

            result = run('--format', 'json')
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            self.assertEqual(json.loads(result.stdout), resources.build(adapter, hardware))
            text = run()
            self.assertEqual(text.returncode, 0)
            self.assertIn(b'Sem sele', text.stdout)
            self.assertNotIn(b'fixture-adapter', text.stdout)
            target = root / 'resultado.json'
            result = run('--format', 'json', '--output', str(target))
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            original = target.read_bytes()
            self.assertEqual(run('--output', str(target)).returncode, 1)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(run('--output', str(path)).returncode, 1)
            self.assertEqual(path.read_bytes(), encode(hardware))
            path.write_bytes(b'null')
            missing = root / 'nao-criado.json'
            result = run('--output', str(missing))
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(missing.exists())
            path.unlink()
            result = run()
            self.assertEqual((result.returncode, result.stdout), (1, b''))


class AdapterCatalogTests(unittest.TestCase):
    def fixture_catalog(self):
        path = ADAPTER.with_name('adapter-catalog-v1.json')
        return catalog.decode_catalog(path.read_bytes())

    def test_shared_catalog_matrix_and_unknowns(self):
        data = self.fixture_catalog()
        adapter, hardware = inputs()
        before = copy.deepcopy((data, hardware))
        matrix = catalog.build(data, hardware)
        self.assertEqual((data, hardware), before)
        self.assertEqual(matrix['descriptor_count'], 3)
        self.assertEqual([(row['adapter_id'], row['adapter_version']) for row in matrix['entries']],
                         [('fixture-adapter', '1.2.3'), ('fixture-adapter', '1.10.0'),
                          ('fixture-other', '1.2.3')])
        self.assertEqual(matrix['entries'][0]['comparison'], resources.build(adapter, hardware))
        self.assertEqual(matrix, catalog.build(data, validate_inventory(hardware),
                                              inventory_kind='summary'))
        for source, row in zip(data['descriptors'], matrix['entries']):
            self.assertEqual(row['comparison'], resources.build(source, hardware))
            self.assertNotIn('artifact_sha256', row)
        self.assertIsNone(matrix['entries'][1]['comparison']['vram']['distribution'][0]['difference'])
        self.assertTrue(all(matrix[flag] is False for flag in catalog.FLAGS))
        hardware['cpu'].update(process_logical_count=None, process_count_source=None)
        hardware['memory'].update(status='partial', available_bytes=None)
        matrix = catalog.build(data, hardware)
        for row in matrix['entries']:
            self.assertIsNone(row['comparison']['values']['cpu_process_logical']['observed'])
            self.assertIsNone(row['comparison']['values']['ram_available']['difference'])

    def test_catalog_validates_projection_and_distribution_once(self):
        data = self.fixture_catalog()
        _, hardware = inputs()
        prototype = data['descriptors'][0]
        for n in (1, 32):
            entries = [dict(prototype, adapter_id=f'fixture-{i:02}') for i in range(n)]
            candidate = dict(data, descriptor_count=n, descriptors=entries)
            for kind, inventory in (('inventory', hardware),
                                    ('summary', validate_inventory(hardware))):
                with self.subTest(n=n, kind=kind):
                    before = copy.deepcopy((candidate, inventory))
                    expected = [resources.build(item, inventory, inventory_kind=kind)
                                for item in entries]
                    with (patch.object(resources.hw, 'validate_inventory',
                                       wraps=resources.hw.validate_inventory) as inv,
                          patch.object(resources.hw, 'validate_summary',
                                       wraps=resources.hw.validate_summary) as summary,
                          patch.object(resources, '_graphics_distribution',
                                       wraps=resources._graphics_distribution) as dist,
                          patch.object(catalog, 'validate_adapter',
                                       wraps=catalog.validate_adapter) as validate):
                        actual = catalog.build(candidate, inventory, inventory_kind=kind)
                    self.assertEqual(inv.call_count, 1)
                    self.assertEqual(summary.call_count, int(kind == 'summary'))
                    self.assertEqual(dist.call_count, 1)
                    self.assertEqual(validate.call_count, n)
                    self.assertEqual([row['comparison'] for row in actual['entries']], expected)
                    self.assertEqual((candidate, inventory), before)
                    if n > 1:
                        actual['entries'][0]['comparison']['vram']['distribution'][0]['difference'] = 999
                        self.assertEqual(actual['entries'][1]['comparison'], expected[1])

    def test_catalog_validates_each_extended_source_once_before_rows(self):
        from tests.test_catalog_process_limits import saved_graphics
        from tests.test_process_limits_summary import sample

        data, raw, graphics = self.fixture_catalog(), sample(), saved_graphics()
        limits = resources.process.limits
        with (patch.object(limits, 'validate_limits', wraps=limits.validate_limits) as check_limits,
              patch.object(resources.nv, 'validate_summary', wraps=resources.nv.validate_summary) as total,
              patch.object(resources.nt, 'validate_free_vram_projection',
                           wraps=resources.nt.validate_free_vram_projection) as free):
            catalog.build(data, raw, inventory_kind='process', **graphics)
        check_limits.assert_called_once_with(raw['limits'])
        total.assert_called_once_with(graphics['nvidia'])
        free.assert_called_once_with(graphics['free_vram'])
        with patch.object(resources, '_build_validated') as compare:
            graphics['free_vram']['current_availability_verified'] = True
            with self.assertRaises(ValueError):
                catalog.build(data, raw, inventory_kind='process', **graphics)
            compare.assert_not_called()

    def test_catalog_full_graphics_inventory_mixed_backends(self):
        data = self.fixture_catalog()
        _, hardware = inputs()
        hardware['graphics']['devices'] = [
            {'vram_status': 'unavailable', 'vram_total_bytes': None}
            if i % 5 == 4 else
            {'vram_status': 'observed', 'vram_total_bytes': (768 + 256 * i) * MIB}
            for i in range(256)
        ]
        descriptors = []
        for i in range(32):
            item = copy.deepcopy(data['descriptors'][0])
            item['adapter_id'] = f'fixture-{i:02}'
            item['backend'] = ('cuda', 'cpu', 'rocm', 'sycl')[i % 4]
            item['requirements']['vram_mib'] = 0 if item['backend'] == 'cpu' else 1024 + i
            descriptors.append(item)
        candidate = dict(data, descriptor_count=len(descriptors), descriptors=descriptors)
        expected = [resources.build(item, hardware) for item in descriptors]
        for kind, inventory in (('inventory', hardware),
                                ('summary', validate_inventory(hardware))):
            with self.subTest(kind=kind):
                before = copy.deepcopy((candidate, inventory))
                actual = catalog.build(candidate, inventory, inventory_kind=kind)
                self.assertEqual([entry['comparison'] for entry in actual['entries']], expected)
                self.assertEqual((candidate, inventory), before)
                self.assertEqual(actual['entries'][0]['comparison']['vram']['received_records'], 256)
                self.assertEqual(actual['entries'][0]['comparison']['vram']['unknown_vram_records'], 51)
                self.assertEqual(len(actual['entries'][0]['comparison']['vram']['distribution']), 205)
                self.assertTrue(all(row['difference'] is None for row in
                                    actual['entries'][1]['comparison']['vram']['distribution']))
                actual['entries'][0]['comparison']['vram']['distribution'][0]['difference'] = 0
                self.assertEqual(actual['entries'][2]['comparison'], expected[2])

    def test_catalog_rejects_invalid_inputs_before_comparison(self):
        data = self.fixture_catalog()
        _, hardware = inputs()
        invalid = copy.deepcopy(data)
        invalid['descriptors'][-1]['execution_authorized'] = True
        with (patch.object(resources.hw, 'validate_inventory') as validate,
              patch.object(resources, '_graphics_distribution') as dist):
            with self.assertRaises(ValueError):
                catalog.build(invalid, hardware)
            validate.assert_not_called()
            dist.assert_not_called()
        summary = validate_inventory(hardware)
        summary['graphics']['received_records'] = True
        with patch.object(resources, '_build_validated') as compare:
            with self.assertRaises(ValueError):
                catalog.build(data, summary, inventory_kind='summary')
            compare.assert_not_called()

    def test_catalog_closed_order_conflicts_and_bounds(self):
        data = self.fixture_catalog()
        for change in (
                lambda d: d.update(schema_version=True),
                lambda d: d.update(descriptor_count=True),
                lambda d: d.update(descriptor_count=2),
                lambda d: d.update(execution_authorized=True),
                lambda d: d.update(extra='private'),
                lambda d: d['descriptors'].reverse(),
                lambda d: d['descriptors'][1].update(adapter_version='1.2.3'),
                lambda d: d['descriptors'][0].update(resources_reserved=True),
                lambda d: d['descriptors'][0]['requirements'].update(cpu_threads=True)):
            invalid = copy.deepcopy(data)
            change(invalid)
            with self.subTest(change=change), self.assertRaises(ValueError):
                catalog.decode_catalog(encode(invalid))
        for bad in (b'null', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff',
                    b' ' * (catalog.MAX_CATALOG + 1)):
            with self.assertRaises(ValueError):
                catalog.decode_catalog(bad)
        _, hardware = inputs()
        prototype = data['descriptors'][0]
        entries = [dict(prototype, adapter_id=f'fixture-{i:02}') for i in range(32)]
        maximum = dict(data, descriptor_count=32, descriptors=entries)
        self.assertEqual(catalog.build(maximum, hardware)['descriptor_count'], 32)
        with self.assertRaises(ValueError):
            catalog.validate_catalog(dict(maximum, descriptor_count=33,
                                          descriptors=entries + [dict(prototype, adapter_id='z')]))

    def test_catalog_cli_publication_and_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, inventory, target = [root / name for name in ('catalog', 'inventory', 'out')]
            source.write_bytes(encode(self.fixture_catalog()))
            _, hardware = inputs()
            inventory.write_bytes(encode(hardware))
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(source),
                       '--inventory', str(inventory)]

            def run(*extra):
                return subprocess.run(command + list(extra), cwd=ROOT, capture_output=True, timeout=30)

            expected = run('--format', 'json')
            self.assertEqual((expected.returncode, expected.stderr), (0, b''))
            self.assertEqual(json.loads(expected.stdout), catalog.build(self.fixture_catalog(), hardware))
            self.assertIn(b'Sem sele', run().stdout)
            result = run('--format', 'json', '--output', str(target))
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            self.assertEqual(target.read_bytes(), expected.stdout)
            for path in (source, inventory, target):
                original = path.read_bytes()
                result = run('--output', str(path))
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertEqual(path.read_bytes(), original)
            target.unlink()
            source.write_bytes(b'null')
            result = run('--output', str(target))
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(target.exists())
            source.write_bytes(encode(self.fixture_catalog()))
            inventory.unlink()
            result = run('--output', str(target))
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertFalse(target.exists())


class AdapterCatalogBenchmarkTests(unittest.TestCase):
    def test_exact_worker_executes_catalog_for_all_cases(self):
        rows = benchmark.run_checkout(ROOT)
        self.assertEqual([tuple(row['case']) for row in rows], list(benchmark.CASES))
        for row, (n, g, kind) in zip(rows, benchmark.CASES):
            data, hardware = benchmark.fixture(n, g)
            if kind == 'summary':
                hardware = validate_inventory(hardware)
            expected = catalog.build(data, hardware, inventory_kind=kind)
            self.assertEqual(row['result'], benchmark.canonical(expected))
            self.assertGreaterEqual(row['elapsed_ns'], 0)
            self.assertGreater(row['peak_traced_bytes'], 0)

    def test_compare_alternates_and_rejects_divergence(self):
        calls = []

        def run(root):
            calls.append(root)
            return [{'case': list(case), 'result': benchmark.canonical(list(case)),
                     'elapsed_ns': 3 if root == 'base' else 1, 'peak_traced_bytes': 5}
                    for case in benchmark.CASES]

        report = benchmark.compare('base', 'candidate', 3, run=run)
        self.assertEqual(calls, ['base', 'candidate', 'candidate', 'base', 'base', 'candidate'])
        self.assertEqual(len(report), 8)
        for row in report:
            self.assertEqual(row['baseline']['median_ns'], 3)
            self.assertEqual(row['candidate']['p95_ns'], 1)
            self.assertEqual(row['candidate']['peak_traced_bytes_max'], 5)
            self.assertEqual(len(row['result_sha256']), 64)

        def divergent(root):
            rows = run(root)
            if root == 'candidate':
                rows[-1]['result'] = 'null'
            return rows

        with self.assertRaisesRegex(ValueError, 'Relatórios integrais divergentes'):
            benchmark.compare('base', 'candidate', 1, run=divergent)
        for invalid in (0, 32, True):
            with self.assertRaises(ValueError):
                benchmark.compare('base', 'candidate', invalid, run=run)

    def test_checkout_rejects_hidden_files_flags_and_transformations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()

            def git(*args):
                return subprocess.run([*FOREGROUND_GIT, '-C', str(root), *args], check=True,
                                      env=fixture_environment(), capture_output=True, timeout=30).stdout

            git('init', '-q')
            git('config', 'core.autocrlf', 'false')
            git('config', 'commit.gpgsign', 'false')
            source = root / 'a.py'
            source.write_bytes(b'x=1\n')
            git('add', 'a.py')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                'commit', '-qm', 'fixture')
            sha = git('rev-parse', 'HEAD').decode('ascii').strip()
            self.assertEqual(benchmark.check_checkout(root, sha), root)
            for flag, clear in (('--assume-unchanged', '--no-assume-unchanged'),
                                ('--skip-worktree', '--no-skip-worktree')):
                with self.subTest(flag=flag):
                    git('update-index', flag, 'a.py')
                    source.write_bytes(b'x=2\n')
                    with self.assertRaisesRegex(ValueError, 'flags ocultas'):
                        benchmark.check_checkout(root, sha)
                    git('update-index', clear, 'a.py')
                    source.write_bytes(b'x=1\n')
            info = root / '.git' / 'info'
            (info / 'exclude').write_text('ignored.py\n', encoding='ascii')
            ignored = root / 'ignored.py'
            ignored.write_bytes(b'x=2\n')
            with self.assertRaisesRegex(ValueError, 'ficheiros ignorados'):
                benchmark.check_checkout(root, sha)
            ignored.unlink()
            attrs = info / 'attributes'
            for attribute in ('filter=unset', 'filter=unspecified', '-filter',
                              'ident', 'working-tree-encoding=UTF-8'):
                with self.subTest(attribute=attribute):
                    attrs.write_text(f'a.py {attribute}\n', encoding='ascii')
                    with self.assertRaisesRegex(ValueError, 'transformações Git'):
                        benchmark.check_checkout(root, sha)
            # Keep the attribute fixture byte-identical across operating systems;
            # the source itself is intentionally CRLF on both.
            attrs.write_bytes(b'a.py text eol=crlf\n')
            # Have Git materialize the clean CRLF checkout and refresh its
            # index metadata. A manual rewrite can legitimately report M.
            git('checkout-index', '--force', '--index', '--', 'a.py')
            self.assertEqual(source.read_bytes(), b'x=1\r\n')
            try:
                self.assertEqual(benchmark.check_checkout(root, sha), root)
            except ValueError as error:
                status = git('--no-optional-locks', '-c', 'core.fsmonitor=false', 'status',
                             '--porcelain', '--untracked-files=all', '--ignored')
                eol = git('ls-files', '--eol', '--', 'a.py')
                effective = git('check-attr', '--all', '--', 'a.py')
                self.fail(f'{error}; status={status!r}; eol={eol!r}; attrs={effective!r}')
            attrs.unlink()
            source.write_bytes(b'x=2\n')
            with self.assertRaisesRegex(ValueError, 'Checkout não limpo'):
                benchmark.check_checkout(root, sha)
            git('checkout-index', '--force', '--index', '--', 'a.py')
            self.assertEqual(source.read_bytes(), b'x=1\n')
            self.assertEqual(benchmark.check_checkout(root, sha), root)

    def test_measure_rejects_mutation(self):
        def mutate(data, hardware, *, inventory_kind):
            data['descriptor_count'] = 0
            return {'result': 1}

        with self.assertRaisesRegex(ValueError, 'entrada alterada'):
            benchmark.measure(mutate, validate_inventory, 1, 1, 'inventory')


if __name__ == '__main__':
    unittest.main()
