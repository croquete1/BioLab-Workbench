"""Provas da descoberta e dos códigos de saída do runner CI."""
from io import BytesIO, RawIOBase, StringIO, TextIOWrapper
import importlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import run_ci_tests as ci


def fixture(*, skip=False, fail=False):
    class Fixture(unittest.TestCase):
        def test_ok(self):
            if fail:
                self.fail('fixture')

        def test_optional(self):
            if skip:
                self.skipTest('fixture opcional')

    return Fixture


def execute(suite, allowed=None, **options):
    stream = StringIO()
    code = ci.run_suite(suite, allowed_skips=allowed or {}, stream=stream, **options)
    return code, stream.getvalue()


class CIRunnerTests(unittest.TestCase):
    def test_success_and_diagnostics(self):
        suite = unittest.TestLoader().loadTestsFromTestCase(fixture())
        code, output = execute(suite)
        self.assertEqual(code, 0)
        self.assertIn('descobertos=2; registados=2; ignorados=0', output)
        self.assertIn('Slowest test durations', output)

    def test_skip_requires_exact_identity_and_reason(self):
        cls = fixture(skip=True)
        identifier = cls('test_optional').id()
        for allowed, expected in (({}, 1), ({identifier: 'outra razão'}, 1),
                                  ({identifier: 'fixture opcional'}, 0)):
            with self.subTest(allowed=allowed):
                suite = unittest.TestLoader().loadTestsFromTestCase(cls)
                code, output = execute(suite, allowed)
                self.assertEqual(code, expected)
                self.assertIn('ignorados=1', output)
                if expected:
                    self.assertIn('skip não autorizado:', output)

        # Um resultado de extensão unittest sem razão não pode ser tratado
        # como autorização ausente só porque dict.get também devolveria None.
        class MissingReason(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                result.addSkip(self, None)
                result.stopTest(self)
                return result

            def test_one(self):
                pass

        cls = fixture()
        code, output = execute(unittest.TestSuite([MissingReason('test_one'), cls('test_ok')]))
        self.assertEqual(code, 1)
        self.assertIn('skip não autorizado:', output)

    def test_isolated_modules_keep_every_identity_check(self):
        def report(cls, **changes):
            names = [cls(name).id() for name in ('test_ok', 'test_optional')]
            return {'started': names, 'finished': names, 'successes': names, 'skipped': [],
                    'expected_failures': [], 'run': 2, 'sequence_ok': True, 'ok': True, **changes}

        cls = fixture()
        names = report(cls)['started']
        skip = {'successes': names[:1], 'skipped': [[names[1], 'razão']]}
        cases = (({}, {}, 0, 0), ({}, {}, 1, 1), ({'ok': False}, {}, 0, 1),
                 ({'finished': names[:1]}, {}, 0, 1), ({'started': names[:1]}, {}, 0, 1),
                 ({'successes': names[:1]}, {}, 0, 1), ({'run': 1}, {}, 0, 1),
                 ({'sequence_ok': False}, {}, 0, 1), (None, {}, 0, 1),
                 (skip, {}, 0, 1), (skip, {names[1]: 'razão'}, 0, 0))
        for changes, allowed, code, expected in cases:
            def process(command, **_):
                if changes is not None:
                    target = Path(command[command.index('--report') + 1])
                    target.write_text(json.dumps(report(cls, **changes)), encoding='utf-8')
                return SimpleNamespace(returncode=code)

            with self.subTest(changes=changes, code=code), \
                    patch.object(ci.subprocess, 'run', process):
                suite = unittest.TestLoader().loadTestsFromTestCase(cls)
                result, output = execute(suite, allowed, jobs=2)
                self.assertEqual(result, expected)
                if code:
                    self.assertIn(f'CI: módulo terminou sem sucesso ({code}): {names[0].partition(".")[0]}',
                                  output)

    def test_isolated_transport_failures_keep_summary_and_other_modules(self):
        # Um segundo módulo válido prova que o seu resultado não se perde.
        def in_module(name):
            return type('Fixture', (fixture(),), {'__module__': name, '__qualname__': 'Fixture'})

        broken, healthy = in_module('test_broken'), in_module('test_healthy')
        load = unittest.TestLoader().loadTestsFromTestCase
        good = [test.id() for test in load(healthy)]
        valid = {'started': good, 'finished': good, 'successes': good, 'skipped': [],
                 'expected_failures': [], 'run': 2, 'sequence_ok': True, 'ok': True}
        cases = (OSError('arranque'), '[]', '{}', '{', 'null',
                 *(json.dumps({**valid, **change}) for change in (
                     {'run': '2'}, {'run': True}, {'run': -1}, {'ok': 1}, {'sequence_ok': None},
                     {'started': None}, {'finished': [1]}, {'successes': 'x'},
                     {'skipped': [['só um']]}, {'expected_failures': {}}, {'extra': 0})))
        for case in cases:
            def process(command, **_):
                target = Path(command[command.index('--report') + 1])
                if command[command.index('--module') + 1] == 'test_healthy':
                    target.write_text(json.dumps(valid), encoding='utf-8')
                elif isinstance(case, OSError):
                    raise case
                else:
                    target.write_text(case, encoding='utf-8')
                return SimpleNamespace(returncode=0)

            with self.subTest(case=case), tempfile.TemporaryDirectory() as folder, \
                    patch.object(ci.subprocess, 'run', process):
                summary = Path(folder, 'summary.md')
                suite = unittest.TestSuite([load(broken), load(healthy)])
                code, output = execute(suite, jobs=2, summary=summary)
                self.assertEqual(code, 1)
                self.assertIn('CI: módulo sem relatório válido: test_broken', output)
                self.assertIn('descobertos=4; registados=2;', output)
                self.assertIn('| FAIL | 4 | 2 |', summary.read_text(encoding='utf-8'))
                if isinstance(case, OSError):
                    self.assertIn('CI: módulo não executado (OSError): test_broken', output)

    def test_isolated_reports_cannot_compensate_across_modules_or_hide_transport(self):
        bad, good = fixture(), fixture()
        bad.__module__, good.__module__ = 'test_bad_module', 'test_good_module'
        names = {cls.__module__: [cls('test_ok').id()] for cls in (bad, good)}
        cases = ('log_encoding', 'duplicate_key', 'offset_counts', 'swapped_modules', 'swapped_terminal')
        for scenario in (*cases, 'valid'):
            def process(command, **kwargs):
                module = command[command.index('--module') + 1]
                target = Path(command[command.index('--report') + 1])
                ids = names[module]
                data = {'started': ids, 'finished': ids, 'successes': ids, 'skipped': [],
                        'expected_failures': [], 'run': 1, 'sequence_ok': True, 'ok': True}
                if module == bad.__module__:
                    if scenario == 'duplicate_key':
                        target.write_text(json.dumps(data)[:-1] + ', "ok": true}', encoding='utf-8')
                        return SimpleNamespace(returncode=0)
                    if scenario == 'log_encoding':
                        kwargs['stdout'].write(bytes([255]))
                # Uma soma global certa não compensa contagens ou identidades
                # trocadas entre os dois processos.
                if scenario == 'offset_counts':
                    data['run'] = 0 if module == bad.__module__ else 2
                if scenario in ('swapped_modules', 'swapped_terminal'):
                    other = good.__module__ if module == bad.__module__ else bad.__module__
                    for field in (('successes',) if scenario == 'swapped_terminal'
                                  else ('started', 'finished', 'successes')):
                        data[field] = names[other]
                target.write_text(json.dumps(data), encoding='utf-8')
                return SimpleNamespace(returncode=0)

            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as folder:
                summary = Path(folder, 'summary.md')
                suite = unittest.TestSuite([bad('test_ok'), good('test_ok')])
                with patch.object(ci.subprocess, 'run', side_effect=process):
                    code, output = execute(suite, jobs=2, summary=summary)
                expected = 0 if scenario == 'valid' else 1
                registered = 2 if scenario in ('log_encoding', 'offset_counts', 'swapped_modules', 'swapped_terminal', 'valid') else 1
                self.assertEqual(code, expected)
                self.assertIn(f'descobertos=2; registados={registered}', output)
                self.assertIn(f'| {"PASS" if not expected else "FAIL"} | 2 | {registered} |',
                              summary.read_text(encoding='utf-8'))
                if expected:
                    self.assertIn('test_bad_module', output)
                    self.assertIn('test_good_module', output)

    def test_isolated_temporary_directory_failure_has_terminal_summary(self):
        cls = fixture()
        suite = unittest.TestSuite([cls('test_ok')])
        with tempfile.TemporaryDirectory() as folder:
            summary = Path(folder, 'summary.md')
            with (patch.object(ci.tempfile, 'TemporaryDirectory', side_effect=OSError('fixture')),
                  patch.object(ci.subprocess, 'run') as process):
                code, output = execute(suite, jobs=2, summary=summary)
            process.assert_not_called()
            self.assertEqual(code, 1)
            self.assertIn('descobertos=1; registados=0', output)
            self.assertIn('| FAIL | 1 | 0 |', summary.read_text(encoding='utf-8'))

        # Falha do encerramento da área após um relatório válido: preservar
        # os resultados observados e publicar FAIL, sem reexecutar o módulo.
        from contextlib import contextmanager
        temporary = tempfile.TemporaryDirectory
        @contextmanager
        def cleanup_failure(*args, **kwargs):
            with temporary(*args, **kwargs) as folder:
                yield folder
            raise OSError('fixture')

        identifier = cls('test_ok').id()
        def process(command, **_):
            target = Path(command[command.index('--report') + 1])
            target.write_text(json.dumps({
                'started': [identifier], 'finished': [identifier], 'successes': [identifier],
                'skipped': [], 'expected_failures': [], 'run': 1, 'sequence_ok': True, 'ok': True,
            }), encoding='utf-8')
            return SimpleNamespace(returncode=0)

        with tempfile.TemporaryDirectory() as folder:
            summary = Path(folder, 'summary.md')
            with (patch.object(ci.tempfile, 'TemporaryDirectory', side_effect=cleanup_failure),
                  patch.object(ci.subprocess, 'run', side_effect=process) as run):
                code, output = execute(unittest.TestSuite([cls('test_ok')]), jobs=2, summary=summary)
            run.assert_called_once()
            self.assertEqual(code, 1)
            self.assertIn('descobertos=1; registados=1', output)
            self.assertIn('| FAIL | 1 | 1 |', summary.read_text(encoding='utf-8'))

    def test_module_selection_from_root_loads_shared_and_deferred_fixtures(self):
        # A descoberta acrescenta tests/ à pesquisa. A seleção direta pela raiz
        # não o faz. Importar os módulos e chamar também um auxiliar diferido.
        modules = sorted({
            f'tests.{path.stem}' for pattern in ci.PATTERNS.values()
            for path in (ci.ROOT / 'tests').glob(pattern)
        })
        cases = ('test_absence_and_exclusive_metadata',
                 'test_builder_keeps_inputs_and_redundant_queue_sections_independent')
        filters = [item for name in cases for item in ('-k', f'*.{name}')]
        done = subprocess.run(
            [sys.executable, '-E', '-s', '-B', '-X', 'utf8', '-W', 'error',
             '-m', 'unittest', '-v', *filters, *modules],
            cwd=ci.ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        for name in cases:
            self.assertIn(name.encode('ascii'), done.stderr)
        self.assertNotIn(b'skipped', done.stderr)

    def test_isolated_module_reports_real_process_results(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder, 'report.json')
            done = subprocess.run(
                [sys.executable, '-m', 'scripts.run_ci_tests', 'unit',
                 '--module', 'test_json_object_contract', '--report', str(target)],
                cwd=ci.ROOT, stdin=subprocess.DEVNULL, capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            data = json.loads(target.read_text(encoding='utf-8'))
        self.assertTrue(data['ok'])
        self.assertGreaterEqual(data['run'], 6)
        self.assertEqual(data['started'], data['finished'])

    def test_child_log_short_write_is_not_success(self):
        # TextIOWrapper pode anunciar caracteres aceites apesar da escrita binária curta.
        class Raw(RawIOBase):
            def __init__(self, mode):
                self.mode = mode
                self.writes = 0

            def writable(self):
                return True

            def write(self, payload):
                self.writes += 1
                if self.mode == 'none':
                    return None
                return len(payload) - (self.mode == 'short')

        for mode in ('short', 'none', 'ok'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                path = Path(folder, 'report.json')
                raw = Raw(mode)
                with TextIOWrapper(raw, encoding='utf-8', write_through=True) as sink:
                    with patch.object(ci.sys, 'stderr', sink):
                        code = ci.run_module('test_json_object_contract', path)
                data = ci.read_report(path)
                self.assertGreater(raw.writes, 0)
                if mode != 'ok':
                    self.assertEqual(raw.writes, 1)
                self.assertEqual(code, 0 if mode == 'ok' else 1)
                self.assertIs(data['ok'], mode == 'ok')
                self.assertGreaterEqual(data['run'], 6)
                self.assertEqual(data['started'], data['finished'])
                self.assertEqual(data['started'], data['successes'])

    def test_child_log_flush_failure_preserves_results(self):
        class Sink(StringIO):
            def flush(self):
                raise OSError('fixture flush')

        with tempfile.TemporaryDirectory() as folder, patch.object(ci.sys, 'stderr', Sink()):
            path = Path(folder, 'report.json')
            self.assertEqual(ci.run_module('test_json_object_contract', path), 1)
            data = ci.read_report(path)
            self.assertIs(data['ok'], False)
            self.assertGreaterEqual(data['run'], 6)
            self.assertEqual(data['started'], data['finished'])
            self.assertEqual(data['started'], data['successes'])

    def test_child_report_short_write_is_failure(self):
        for mode in ('short', 'flush', 'ok'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                path = Path(folder, 'report.json')
                log = StringIO()
                original_open = Path.open
                writes, flushes = [], []

                class Destination:
                    def __enter__(self):
                        return self

                    def __exit__(self, *_):
                        return False

                    def write(self, payload):
                        writes.append(payload)
                        return len(payload) - (mode == 'short')

                    def flush(self):
                        flushes.append(True)
                        if mode == 'flush':
                            raise OSError('fixture flush')

                def open_file(target, *args, **kwargs):
                    if target == path:
                        return Destination()
                    return original_open(target, *args, **kwargs)

                with patch.object(Path, 'open', open_file), patch.object(ci.sys, 'stderr', log):
                    code = ci.run_module('test_json_object_contract', path)
                self.assertEqual(code, 0 if mode == 'ok' else 1)
                self.assertEqual(len(writes), 1)
                self.assertIsInstance(writes[0], bytes)
                self.assertTrue(json.loads(writes[0])['ok'])
                self.assertEqual(len(flushes), 0 if mode == 'short' else 1)
                if mode != 'ok':
                    self.assertIn('CI: falha ao publicar relatório do módulo.', log.getvalue())

    def test_empty_all_skipped_and_failed_suites(self):
        self.assertEqual(execute(unittest.TestSuite())[0], 5)
        cls = fixture(skip=True)
        skipped = cls('test_optional')
        self.assertEqual(execute(unittest.TestSuite([skipped]),
                                 {skipped.id(): 'fixture opcional'})[0], 1)
        failed = unittest.TestLoader().loadTestsFromTestCase(fixture(fail=True))
        self.assertEqual(execute(failed)[0], 1)

    def test_class_skip_cannot_hide_discovered_tests(self):
        class Fixture(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise unittest.SkipTest('classe indisponível')

            def test_one(self):
                pass

            def test_two(self):
                pass

        suite = unittest.TestLoader().loadTestsFromTestCase(Fixture)
        code, output = execute(suite)
        self.assertEqual(code, 1)
        self.assertIn('descobertos=2; registados=0', output)

    def test_expected_failure_is_not_a_pass(self):
        class Fixture(unittest.TestCase):
            @unittest.expectedFailure
            def test_expected(self):
                self.fail('fixture')

        code, output = execute(unittest.TestLoader().loadTestsFromTestCase(Fixture))
        self.assertEqual(code, 1)
        self.assertIn('falhas esperadas=1', output)

    def test_fixed_patterns_and_integration_without_skips(self):
        self.assertEqual(ci.PATTERNS, {
            'unit': 'test*.py', 'browser': 'e2e_demo_browser.py',
            'keyboard': 'e2e_keyboard.py', 'metadata': 'e2e_metadata.py'})
        for platform in ('linux', 'win32'):
            for name, pattern in ci.PATTERNS.items():
                with (self.subTest(platform=platform, suite=name),
                      patch.object(ci.sys, 'platform', platform),
                      patch.object(ci.os, 'environ', {'GITHUB_STEP_SUMMARY': ''}),
                      patch.object(ci.os, 'cpu_count', return_value=4),
                      patch.object(ci.unittest, 'TestLoader') as loader,
                      patch.object(ci, 'run_suite', return_value=7) as run):
                    self.assertEqual(ci.main([name]), 7)
                    loader.return_value.discover.assert_called_once_with(
                        str(ci.ROOT / 'tests'), pattern=pattern)
                    run.assert_called_once_with(loader.return_value.discover.return_value,
                        allowed_skips=ci.PLATFORM_SKIPS[platform] if name == 'unit' else {},
                        stream=sys.stderr, minimum=ci.MIN_TESTS[name],
                        suite_name=name, summary=None,
                        module_minimums=ci.MIN_MODULE_TESTS[name],
                        required_ids=ci.REQUIRED_TESTS[name], discovery_errors=(),
                        **({'jobs': 4} if name == 'unit' else {}))

    def test_real_discovery_error_prevents_any_test_execution(self):
        # Exercitar TestLoader real, não um _FailedTest fabricado ou uma
        # redução artificial do piso. As importações já ocorreram.
        good = 'test_biolab_discovery_good_fixture'
        bad = 'test_biolab_discovery_bad_fixture'
        identifier = good + '.Fixture.test_effect'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'marker'
            summary = root / 'summary.md'
            (root / (good + '.py')).write_text(
                "import unittest\nfrom pathlib import Path\n"
                "class Fixture(unittest.TestCase):\n"
                "    def test_effect(self):\n"
                f"        Path({str(marker)!r}).touch()\n", encoding='utf-8')
            broken = root / (bad + '.py')
            broken.write_text("raise RuntimeError('fixture import failure')\n", encoding='utf-8')
            with patch.object(sys, 'path', list(sys.path)):
                try:
                    loader = unittest.TestLoader()
                    discovered = loader.discover(str(root))
                    self.assertEqual(discovered.countTestCases(), 2)
                    self.assertEqual(len(loader.errors), 1)
                    code, output = execute(discovered, minimum=1, summary=summary,
                                           required_ids=frozenset({identifier}),
                                           module_minimums={good: 1},
                                           discovery_errors=tuple(loader.errors))
                    self.assertEqual(code, 1)
                    self.assertIn('CI: erros de descoberta: 1.', output)
                    self.assertIn(bad, output)
                    self.assertIn('fixture import failure', output)
                    self.assertNotIn('Ran 2 tests', output)
                    self.assertFalse(marker.exists())
                    self.assertIn('| FAIL | 2 | 0 | 0 | 0 | 0 |',
                                  summary.read_text(encoding='utf-8'))
                    self.assertNotIn('fixture import failure',
                                     summary.read_text(encoding='utf-8'))

                    # Conservar os diagnósticos de cobertura mesmo quando a
                    # descoberta já falhou.
                    code, output = execute(discovered, minimum=3,
                                           required_ids=frozenset({'missing.Fixture.test_required'}),
                                           module_minimums={'missing': 1},
                                           discovery_errors=tuple(loader.errors))
                    self.assertEqual(code, 1)
                    self.assertIn('CI: erros de descoberta: 1.', output)
                    self.assertIn('cobertura abaixo do piso (3)', output)
                    self.assertIn('módulo missing abaixo do piso (0/1)', output)
                    self.assertIn('identidade obrigatória ausente: missing.Fixture.test_required', output)
                    self.assertFalse(marker.exists())

                    broken.unlink()
                    loader = unittest.TestLoader()
                    discovered = loader.discover(str(root))
                    self.assertEqual(loader.errors, [])
                    self.assertEqual(execute(discovered, minimum=1,
                                             required_ids=frozenset({identifier}),
                                             discovery_errors=tuple(loader.errors))[0], 0)
                    self.assertTrue(marker.exists())
                finally:
                    sys.modules.pop(good, None)
                    sys.modules.pop(bad, None)
        self.assertEqual(execute(unittest.TestSuite(), discovery_errors=('fixture',))[0], 1)
        self.assertEqual(execute(unittest.TestSuite())[0], 5)

        # Colisão real de módulo: discover lança ImportError fora de
        # loader.errors. Exercitar a entrada pública e o resumo efetivo.
        name = 'test_biolab_discovery_shadow_fixture'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / 'original'
            target = root / 'tests'
            original.mkdir()
            target.mkdir()
            marker = root / 'shadow-marker'
            summary = root / 'summary.md'
            source = ("import unittest\nfrom pathlib import Path\n"
                      "class Fixture(unittest.TestCase):\n"
                      "    def test_effect(self):\n"
                      f"        Path({str(marker)!r}).touch()\n")
            for folder in (original, target):
                (folder / (name + '.py')).write_text(source, encoding='utf-8')
            with patch.object(sys, 'path', [str(original), *sys.path]):
                try:
                    importlib.import_module(name)
                    loader = unittest.TestLoader()
                    with self.assertRaises(ImportError):
                        loader.discover(str(target))
                    self.assertEqual(loader.errors, [])
                    stream = StringIO()
                    with (patch.object(ci, 'ROOT', root),
                          patch.object(ci.sys, 'stderr', stream),
                          patch.object(ci.os, 'environ', {'GITHUB_STEP_SUMMARY': str(summary)})):
                        self.assertEqual(ci.main(['unit']), 1)
                    self.assertIn('CI: erros de descoberta: 1.', stream.getvalue())
                    self.assertIn('ImportError', stream.getvalue())
                    self.assertIn(name, stream.getvalue())
                    self.assertIn('nenhuma suite utilizável', stream.getvalue())
                    self.assertFalse(marker.exists())
                    self.assertIn('| FAIL | 0 | 0 | 0 | 0 | 0 |',
                                  summary.read_text(encoding='utf-8'))
                    self.assertNotIn(name, summary.read_text(encoding='utf-8'))
                finally:
                    sys.modules.pop(name, None)

        # Conservar os erros acumulados quando a descoberta aborta;
        # não absorver interrupções nem exceções de programação arbitrárias.
        for exception in (ImportError('fixture'), OSError('fixture'), ValueError('fixture')):
            with (self.subTest(exception=type(exception).__name__),
                  patch.object(ci.unittest, 'TestLoader') as mocked,
                  patch.object(ci, 'run_suite', return_value=1) as run):
                mocked.return_value.errors = ['erro anterior']
                mocked.return_value.discover.side_effect = exception
                self.assertEqual(ci.main(['unit']), 1)
                suite = run.call_args.args[0]
                self.assertEqual(suite.countTestCases(), 0)
                errors = run.call_args.kwargs['discovery_errors']
                self.assertEqual(len(errors), 2)
                self.assertEqual(errors[0], 'erro anterior')
                self.assertIn(type(exception).__name__, errors[1])
        for exception in (KeyboardInterrupt(), SystemExit(7), RuntimeError('fixture')):
            with (self.subTest(exception=type(exception).__name__),
                  patch.object(ci.unittest, 'TestLoader') as mocked,
                  patch.object(ci, 'run_suite') as run):
                mocked.return_value.discover.side_effect = exception
                with self.assertRaises(type(exception)):
                    ci.main(['unit'])
                run.assert_not_called()

    def test_duplicate_discovery_rejected_before_execution(self):
        cls = fixture()
        suite = unittest.TestSuite([cls('test_ok'), cls('test_ok')])
        code, output = execute(suite)
        self.assertEqual(code, 1)
        self.assertIn('identidades descobertas repetidas', output)
        self.assertNotIn('Ran 2 tests', output)

    def test_equal_counts_cannot_replace_a_discovered_test(self):
        cls = fixture()

        class ReplacedSuite(unittest.TestSuite):
            def run(self, result, debug=False):
                cls('test_ok').run(result)
                cls('test_ok').run(result)
                return result

        suite = ReplacedSuite([cls('test_ok'), cls('test_optional')])
        code, output = execute(suite)
        self.assertEqual(code, 1)
        self.assertIn('descobertos=2; registados=2', output)
        self.assertIn('identidades iniciadas/concluídas diferem', output)

    def test_start_without_stop_rejected(self):
        cls = fixture()

        class IncompleteSuite(unittest.TestSuite):
            def run(self, result, debug=False):
                result.startTest(cls('test_ok'))
                result.addSuccess(cls('test_ok'))
                return result

        code, output = execute(IncompleteSuite([cls('test_ok')]))
        self.assertEqual(code, 1)
        self.assertIn('identidades iniciadas/concluídas diferem', output)

    def test_coverage_floor_and_growth(self):
        self.assertEqual(ci.MIN_TESTS,
                         {'unit': 1030, 'browser': 16, 'keyboard': 33, 'metadata': 42})
        calls = []

        class Fixture(unittest.TestCase):
            def test_one(self):
                calls.append('one')

            def test_two(self):
                calls.append('two')

        for minimum, expected in ((1, 0), (2, 0), (3, 1)):
            with self.subTest(minimum=minimum), tempfile.TemporaryDirectory() as directory:
                calls.clear()
                suite = unittest.TestLoader().loadTestsFromTestCase(Fixture)
                summary = Path(directory) / 'summary.md'
                code, output = execute(suite, minimum=minimum, summary=summary)
                self.assertEqual(code, expected)
                if expected:
                    self.assertIn('cobertura abaixo do piso (3)', output)
                    self.assertNotIn('Ran 2 tests', output)
                    self.assertIn('| FAIL | 2 | 0 | 0 | 0 | 0 |',
                                  summary.read_text(encoding='utf-8'))
                    self.assertEqual(calls, [])
                else:
                    self.assertEqual(calls, ['one', 'two'])
                    self.assertIn('| PASS | 2 | 2 | 0 | 0 | 0 |',
                                  summary.read_text(encoding='utf-8'))

    def test_summary_append_and_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / 'summary.md'
            summary.write_text('anterior\n', encoding='utf-8')
            suite = unittest.TestLoader().loadTestsFromTestCase(fixture())
            self.assertEqual(execute(suite, summary=summary, suite_name='browser')[0], 0)
            self.assertEqual(execute(unittest.TestSuite(), summary=summary,
                                     suite_name='keyboard')[0], 5)
            data = summary.read_text(encoding='utf-8')
            self.assertTrue(data.startswith('anterior\n'))
            self.assertIn('### CI Python — browser', data)
            self.assertIn('| PASS | 2 | 2 | 0 | 0 | 0 |', data)
            self.assertIn('### CI Python — keyboard', data)
            self.assertIn('| FAIL | 0 | 0 | 0 | 0 | 0 |', data)
            self.assertNotIn('test_ok', data)
            suite = unittest.TestLoader().loadTestsFromTestCase(fixture())
            code, output = execute(suite, summary=Path(directory))
            self.assertEqual(code, 1)
            self.assertIn('falha ao publicar resumo', output)

    def test_main_uses_summary_path_only_when_provided(self):
        with (patch.object(ci.os, 'environ', {'GITHUB_STEP_SUMMARY': 'summary.md'}),
              patch.object(ci.sys, 'platform', 'linux'),
              patch.object(ci.unittest, 'TestLoader'),
              patch.object(ci, 'run_suite', return_value=0) as run):
            self.assertEqual(ci.main(['metadata']), 0)
            self.assertEqual(run.call_args.kwargs['summary'], Path('summary.md'))
            self.assertEqual(run.call_args.kwargs['minimum'], 42)
            self.assertEqual(run.call_args.kwargs['minimum'], ci.MIN_TESTS['metadata'])
            self.assertEqual(run.call_args.kwargs['suite_name'], 'metadata')

    def test_missing_terminal_result_is_not_success(self):
        class Fixture(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                result.stopTest(self)
                return result

            def test_one(self):
                pass

        code, output = execute(unittest.TestSuite([Fixture('test_one')]))
        self.assertEqual(code, 1)
        self.assertIn('resultados terminais diferem da descoberta', output)

    def test_duplicate_success_is_not_success(self):
        class Fixture(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                result.addSuccess(self)
                result.addSuccess(self)
                result.stopTest(self)
                return result

            def test_one(self):
                pass

        code, output = execute(unittest.TestSuite([Fixture('test_one')]))
        self.assertEqual(code, 1)
        self.assertIn('resultados terminais diferem da descoberta', output)

    def test_success_for_wrong_identity_is_not_success(self):
        class Fixture(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                result.addSuccess(Fixture('test_two'))
                result.stopTest(self)
                return result

            def test_one(self):
                pass

            def test_two(self):
                pass

        code, output = execute(unittest.TestSuite([Fixture('test_one')]))
        self.assertEqual(code, 1)
        self.assertIn('resultados terminais diferem da descoberta', output)

    def test_success_and_authorized_skip_for_same_identity_rejected(self):
        class Fixture(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                result.addSuccess(self)
                if self._testMethodName == 'test_one':
                    result.addSkip(self, 'fixture opcional')
                result.stopTest(self)
                return result

            def test_one(self):
                pass

            def test_two(self):
                pass

        allowed = {Fixture('test_one').id(): 'fixture opcional'}
        suite = unittest.TestLoader().loadTestsFromTestCase(Fixture)
        code, output = execute(suite, allowed)
        self.assertEqual(code, 1)
        self.assertIn('resultados terminais diferem da descoberta', output)

    def test_successful_subtests_have_one_parent_result(self):
        class Fixture(unittest.TestCase):
            def test_one(self):
                for value in (1, 2, 3):
                    with self.subTest(value=value):
                        self.assertGreater(value, 0)

        code, output = execute(unittest.TestLoader().loadTestsFromTestCase(Fixture))
        self.assertEqual(code, 0)
        self.assertNotIn('resultados terminais diferem', output)

    def test_normal_error_and_failed_subtest_remain_failures(self):
        class Fixture(unittest.TestCase):
            def test_error(self):
                raise RuntimeError('fixture')

            def test_subtest(self):
                with self.subTest(value=0):
                    self.fail('fixture')

        for name in ('test_error', 'test_subtest'):
            with self.subTest(name=name):
                code, output = execute(unittest.TestSuite([Fixture(name)]))
                self.assertEqual(code, 1)
                self.assertNotIn('resultados terminais diferem', output)

    def test_swapped_successes_are_rejected_even_with_equal_totals(self):
        class Fixture(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                other = 'test_two' if self._testMethodName == 'test_one' else 'test_one'
                result.addSuccess(Fixture(other))
                result.stopTest(self)
                return result

            def test_one(self):
                pass

            def test_two(self):
                pass

        code, output = execute(unittest.TestLoader().loadTestsFromTestCase(Fixture))
        self.assertEqual(code, 1)
        self.assertIn('resultados terminais diferem da descoberta', output)

    def test_success_after_stop_is_rejected(self):
        class Fixture(unittest.TestCase):
            def run(self, result=None):
                result.startTest(self)
                result.stopTest(self)
                result.addSuccess(self)
                return result

            def test_one(self):
                pass

        code, output = execute(unittest.TestSuite([Fixture('test_one')]))
        self.assertEqual(code, 1)
        self.assertIn('resultados terminais diferem da descoberta', output)

    def test_module_floors_match_observed_suites(self):
        self.assertEqual(set(ci.MIN_MODULE_TESTS), set(ci.PATTERNS))
        self.assertEqual(len(ci.MIN_MODULE_TESTS['unit']), 90)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_echo_outcomes'], 18)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_echo_storage'], 20)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_catalog_changes'], 8)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_catalog_process_limits'], 6)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_catalog_verify'], 7)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_catalog_local'], 6)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_process_limits'], 11)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_process_limits_summary'], 8)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_hardware_inventory'], 38)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_process_tree'], 9)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_queue_recovery'], 11)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_demo_package'], 9)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_telemetry_resources'], 4)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_nvidia_resources'], 4)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_a2_publication'], 4)
        self.assertEqual(ci.MIN_MODULE_TESTS['metadata']['e2e_metadata'], 42)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_metadata_build'], 5)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_a2_resources'], 4)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_a2_process_limits'], 10)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_a2_resource_changes'], 6)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_a2_view'], 6)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_adapter_resources'], 16)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_ci_merge'], 7)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_workspace_output'], 8)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_workspace_package'], 6)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_workspace_notebook_batch'], 4)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_workspace_dossier'], 6)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_browser_support'], 24)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_workspace_notebook'], 4)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_report_audit'], 16)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_ci_runner'], 40)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_release_source'], 29)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_ci_protection'], 9)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_ci_rust'], 16)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_roadmap'], 39)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_a2_compare'], 5)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_exchange_resources'], 12)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_metadata_report'], 23)
        self.assertEqual(ci.MIN_MODULE_TESTS['unit']['test_queue_verify'], 15)
        for name, modules in ci.MIN_MODULE_TESTS.items():
            self.assertEqual(sum(modules.values()), ci.MIN_TESTS[name])
            self.assertTrue(all(type(n) is int and n > 0 for n in modules.values()))

    def test_missing_module_cannot_be_compensated_by_new_tests(self):
        calls = []

        class Fixture(unittest.TestCase):
            def id(self):
                return 'test_other.Fixture.' + self._testMethodName

            def test_one(self):
                calls.append(1)

            def test_two(self):
                calls.append(2)

        suite = unittest.TestLoader().loadTestsFromTestCase(Fixture)
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / 'summary.md'
            code, output = execute(suite, minimum=3, summary=summary,
                                   module_minimums={'test_missing': 1, 'test_other': 1},
                                   required_ids=frozenset({'test_missing.Fixture.test_required'}))
            self.assertEqual(code, 1)
            self.assertIn('cobertura abaixo do piso (3)', output)
            self.assertIn('módulo test_missing abaixo do piso (0/1)', output)
            self.assertIn('identidade obrigatória ausente: test_missing.Fixture.test_required', output)
            self.assertNotIn('Ran 2 tests', output)
            self.assertIn('| FAIL | 2 | 0 | 0 | 0 | 0 |', summary.read_text(encoding='utf-8'))
        self.assertEqual(calls, [])

    def test_partial_module_reduction_is_rejected_before_execution(self):
        class Fixture(unittest.TestCase):
            def id(self):
                module = 'test_old' if self._testMethodName == 'test_one' else 'test_new'
                return module + '.Fixture.' + self._testMethodName

            def test_one(self):
                self.fail('não executar')

            def test_two(self):
                self.fail('não executar')

        suite = unittest.TestLoader().loadTestsFromTestCase(Fixture)
        code, output = execute(suite, minimum=2, module_minimums={'test_old': 2})
        self.assertEqual(code, 1)
        self.assertIn('módulo test_old abaixo do piso (1/2)', output)
        self.assertNotIn('não executar', output)

    def test_module_growth_and_new_modules_are_accepted(self):
        class Fixture(unittest.TestCase):
            def id(self):
                module = 'test_new' if self._testMethodName == 'test_three' else 'test_old'
                return module + '.Fixture.' + self._testMethodName

            def test_one(self):
                pass

            def test_two(self):
                pass

            def test_three(self):
                pass

        suite = unittest.TestLoader().loadTestsFromTestCase(Fixture)
        code, output = execute(suite, minimum=1, module_minimums={'test_old': 1})
        self.assertEqual(code, 0)
        self.assertIn('descobertos=3; registados=3', output)

    def test_required_id_baseline_preserves_module_floors_and_skips(self):
        from collections import Counter
        self.assertEqual(set(ci.REQUIRED_TESTS), set(ci.PATTERNS))
        self.assertEqual({name: len(ids) for name, ids in ci.REQUIRED_TESTS.items()},
                         {'unit': 1030, 'browser': 16, 'keyboard': 33, 'metadata': 42})
        for name, identifiers in ci.REQUIRED_TESTS.items():
            self.assertIsInstance(identifiers, frozenset)
            counts = Counter(identifier.partition('.')[0] for identifier in identifiers)
            for module, minimum in ci.MIN_MODULE_TESTS[name].items():
                self.assertGreaterEqual(counts[module], minimum)
        for skips in ci.PLATFORM_SKIPS.values():
            self.assertTrue(skips.keys() <= ci.REQUIRED_TESTS['unit'])
        ci.validate_baseline()

        # Referências inconsistentes devem falhar antes de importar módulos,
        # mesmo numa suite diferente da referência alterada.
        modules = {name: dict(values) for name, values in ci.MIN_MODULE_TESTS.items()}
        modules['metadata']['e2e_metadata'] -= 1
        moved = {name: dict(values) for name, values in ci.MIN_MODULE_TESTS.items()}
        moved['unit']['test_ci_runner'] -= 1
        moved['unit']['test_release_source'] += 1
        bogus = dict(ci.REQUIRED_TESTS)
        bogus['unit'] = frozenset(set(bogus['unit']) |
                                  {'test_unknown.Fixture.test_extra'})
        totals = dict(ci.MIN_TESTS, metadata=True)
        invalid_skips = {name: dict(values) for name, values in ci.PLATFORM_SKIPS.items()}
        invalid_skips['linux']['test_unknown.Fixture.test_skip'] = 'fixture'
        empty_reason = {name: dict(values) for name, values in ci.PLATFORM_SKIPS.items()}
        identifier = next(iter(empty_reason['linux']))
        empty_reason['linux'][identifier] = ' '
        missing_suite = dict(ci.REQUIRED_TESTS)
        missing_suite.pop('browser')
        for attribute, value in (
                ('MIN_MODULE_TESTS', modules), ('MIN_MODULE_TESTS', moved),
                ('REQUIRED_TESTS', bogus), ('MIN_TESTS', totals),
                ('PLATFORM_SKIPS', invalid_skips), ('PLATFORM_SKIPS', empty_reason),
                ('REQUIRED_TESTS', missing_suite)):
            with (self.subTest(attribute=attribute), patch.object(ci, attribute, value),
                  tempfile.TemporaryDirectory() as directory,
                  patch.object(ci.unittest, 'TestLoader') as loader,
                  patch.object(ci.sys, 'platform', 'linux'),
                  patch.object(ci.sys, 'stderr', StringIO()) as log):
                summary = Path(directory) / 'summary.md'
                with patch.object(ci.os, 'environ', {'GITHUB_STEP_SUMMARY': str(summary)}):
                    self.assertEqual(ci.main(['keyboard']), 1)
                loader.assert_not_called()
                self.assertIn('referência de cobertura incoerente', log.getvalue())
                self.assertIn('| FAIL | 0 | 0 | 0 | 0 | 0 |',
                              summary.read_text(encoding='utf-8'))

    def test_replacing_one_test_in_same_module_is_rejected_before_execution(self):
        calls = []

        class Fixture(unittest.TestCase):
            def test_original(self):
                calls.append('original')

            def test_replacement(self):
                calls.append('replacement')

        original = Fixture('test_original').id()
        replacement = Fixture('test_replacement')
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / 'summary.md'
            code, output = execute(unittest.TestSuite([replacement]), minimum=1,
                                   module_minimums={original.partition('.')[0]: 1},
                                   required_ids=frozenset({original}), summary=summary)
            self.assertEqual(code, 1)
            self.assertIn(f'identidade obrigatória ausente: {original}', output)
            self.assertIn('| FAIL | 1 | 0 | 0 | 0 | 0 |', summary.read_text(encoding='utf-8'))
        self.assertEqual(calls, [])

        # Substituir cada identidade de diagnóstico por outra do mesmo módulo.
        # A contagem não pode mascarar a perda da interpretação das entregas.
        for module in ('test_echo_outcomes', 'test_process_limits', 'test_process_limits_summary',
                       'test_queue_verify', 'test_workspace_output', 'test_echo_storage', 'test_echo_probe'):
            required = {name for name in ci.REQUIRED_TESTS['unit'] if name.startswith(module + '.')}
            self.assertEqual(len(required), ci.MIN_MODULE_TESTS['unit'][module])
            for name in sorted(required):
                with self.subTest(name=name), patch.object(replacement, 'id', return_value=module + '.other'):
                    code, output = execute(unittest.TestSuite([replacement]), minimum=1,
                                           module_minimums={module: 1}, required_ids=frozenset({name}))
                    self.assertEqual(code, 1)
                    self.assertIn(f'identidade obrigatória ausente: {name}', output)
        self.assertEqual(calls, [])

    def test_required_ids_allow_growth_and_authorized_skip(self):
        cls = fixture(skip=True)
        optional = cls('test_optional').id()
        suite = unittest.TestLoader().loadTestsFromTestCase(cls)
        code, output = execute(suite, {optional: 'fixture opcional'},
                               required_ids=frozenset({optional}))
        self.assertEqual(code, 0)
        self.assertIn('descobertos=2; registados=2; ignorados=1', output)

    def test_missing_id_diagnostics_are_deterministic(self):
        cls = fixture()
        code, output = execute(unittest.TestSuite([cls('test_ok')]),
                               required_ids=frozenset({'z.missing', 'a.missing'}))
        self.assertEqual(code, 1)
        self.assertLess(output.index('a.missing'), output.index('z.missing'))
        self.assertNotIn('Ran 1 test', output)

    def test_growth_diagnostics_do_not_reject_new_tests(self):
        cls = fixture()
        suite = unittest.TestSuite([cls('test_ok'), cls('test_optional')])
        code, output = execute(suite, required_ids=frozenset())
        self.assertEqual(code, 0)
        prefix = 'CI: identidade nova (não consta da referência): '
        self.assertLess(output.index(prefix + cls('test_ok').id()),
                        output.index(prefix + cls('test_optional').id()))
        suite = unittest.TestLoader().loadTestsFromTestCase(cls)
        code, output = execute(suite, required_ids=frozenset({cls('test_ok').id()}))
        self.assertEqual(code, 0)
        self.assertNotIn(prefix + cls('test_ok').id(), output)
        self.assertIn(prefix + cls('test_optional').id(), output)

    def test_summary_short_write_and_flush_are_failures(self):
        for failure in ('short', 'flush'):
            with self.subTest(failure=failure), patch.object(Path, 'open') as opened:
                destination = opened.return_value.__enter__.return_value
                destination.write.side_effect = lambda text: len(text) - (failure == 'short')
                if failure == 'flush':
                    destination.flush.side_effect = OSError('fixture')
                suite = unittest.TestLoader().loadTestsFromTestCase(fixture())
                code, output = execute(suite, summary=Path('summary.md'))
                self.assertEqual(code, 1)
                self.assertIn('falha ao publicar resumo', output)
                opened.assert_called_once_with('ab', buffering=0)
                destination.write.assert_called_once()
                self.assertIsInstance(destination.write.call_args.args[0], bytes)
                self.assertTrue(destination.write.call_args.args[0].startswith('### CI Python — unit\n'.encode('utf-8')))
                if failure == 'short':
                    destination.flush.assert_not_called()
                else:
                    destination.flush.assert_called_once_with()

        # O resumo só pode anunciar PASS quando o log também foi publicado.
        # Simular uma falha inicial e outra na escrita/flush da linha final,
        # sem interferir nos resultados de unittest nem repetir o transporte.
        class Sink(StringIO):
            def __init__(self, failure):
                super().__init__()
                self.failure = failure
                self.final_line = False
                self.failures = 0

            def write(self, text):
                if self.failures:
                    raise AssertionError('transporte repetido após falha')
                if text.startswith('CI: descobertos='):
                    self.final_line = True
                if ((self.failure == 'initial' and not self.final_line)
                        or (self.failure == 'short' and self.final_line)):
                    self.failures += 1
                    return len(text) - 1
                return super().write(text)

            def flush(self):
                if self.failures:
                    raise AssertionError('flush repetido após falha')
                if self.failure == 'flush' and self.final_line:
                    self.failures += 1
                    raise OSError('fixture')
                return super().flush()

        for failure in ('initial', 'short', 'flush', 'missing', 'none'):
            with self.subTest(log_failure=failure), tempfile.TemporaryDirectory() as directory:
                summary = Path(directory) / 'summary.md'
                calls = []

                class Probe(unittest.TestCase):
                    def test_one(self):
                        calls.append('executado')

                suite = unittest.TestSuite([Probe('test_one')])
                sink = None if failure == 'missing' else Sink(failure)
                code = ci.run_suite(suite, allowed_skips={}, stream=sink, summary=summary)
                self.assertEqual(code, 0 if failure == 'none' else 1)
                registered = 0 if failure == 'missing' else 1
                self.assertEqual(len(calls), registered)
                status = 'PASS' if failure == 'none' else 'FAIL'
                self.assertIn(f'| {status} | 1 | {registered} | 0 | 0 | 0 |',
                              summary.read_text(encoding='utf-8'))
                if sink is not None:
                    self.assertEqual(sink.failures, int(failure != 'none'))

        # Uma falha detetada ainda no diagnóstico de crescimento não
        # deve iniciar a suite; nem sequer um flush é repetido.
        sink = Sink('initial')
        calls = []

        class Growth(unittest.TestCase):
            def test_one(self):
                calls.append('executado')

        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / 'summary.md'
            self.assertEqual(ci.run_suite(unittest.TestSuite([Growth('test_one')]),
                                          allowed_skips={}, stream=sink, summary=summary,
                                          required_ids=frozenset()), 1)
            self.assertEqual(calls, [])
            self.assertEqual(sink.failures, 1)
            self.assertIn('| FAIL | 1 | 0 | 0 | 0 | 0 |',
                          summary.read_text(encoding='utf-8'))

        # TextIOWrapper em modo write_through pode reportar a contagem
        # integral de caracteres apesar de uma escrita binária curta.
        class ShortRaw(RawIOBase):
            def __init__(self):
                self.writes = []
            def writable(self):
                return True
            def write(self, payload):
                self.writes.append(bytes(payload))
                return len(payload) - 1

        raw = ShortRaw()
        wrapper = TextIOWrapper(raw, encoding='utf-8', newline='\n', write_through=True)
        try:
            self.assertEqual(wrapper.write('ação\n'), len('ação\n'))
            self.assertEqual(raw.writes, ['ação\n'.encode('utf-8')])
            raw.writes.clear()
            with tempfile.TemporaryDirectory() as directory:
                summary = Path(directory) / 'summary.md'
                calls.clear()
                self.assertEqual(ci.run_suite(unittest.TestSuite([Growth('test_one')]),
                                              allowed_skips={}, stream=wrapper, summary=summary,
                                              required_ids=frozenset()), 1)
                self.assertEqual(calls, [])
                self.assertEqual(len(raw.writes), 1)
                self.assertIn('| FAIL | 1 | 0 | 0 | 0 | 0 |',
                              summary.read_text(encoding='utf-8'))
        finally:
            wrapper.detach()
            raw.close()

        # Contagem de bytes, não de caracteres, mesmo quando o wrapper
        # exterior tem outro encoding. Preservar Unicode e LF.
        binary = BytesIO()
        wrapper = TextIOWrapper(binary, encoding='ascii', newline='\r\n', write_through=True)
        try:
            log = ci.CheckedLog(wrapper)
            self.assertEqual(log.write('ação\n'), len('ação\n'))
            log.flush()
            self.assertFalse(log.failed)
            self.assertEqual(binary.getvalue(), 'ação\n'.encode('utf-8'))
        finally:
            wrapper.detach()
            binary.close()
