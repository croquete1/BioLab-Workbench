"""Provas da descoberta e dos códigos de saída do runner CI."""
from io import StringIO
import os
from pathlib import Path
import tempfile
import sys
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
                      patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': ''}),
                      patch.object(ci.unittest, 'TestLoader') as loader,
                      patch.object(ci, 'run_suite', return_value=7) as run):
                    self.assertEqual(ci.main([name]), 7)
                    loader.return_value.discover.assert_called_once_with(
                        str(ci.ROOT / 'tests'), pattern=pattern)
                    run.assert_called_once_with(loader.return_value.discover.return_value,
                        allowed_skips=ci.PLATFORM_SKIPS[platform] if name == 'unit' else {},
                        stream=sys.stderr, minimum=ci.MIN_TESTS[name],
                        suite_name=name, summary=None)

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
                         {'unit': 567, 'browser': 13, 'keyboard': 29, 'metadata': 15})
        for minimum, expected in ((1, 0), (2, 0), (3, 1)):
            with self.subTest(minimum=minimum):
                suite = unittest.TestLoader().loadTestsFromTestCase(fixture())
                code, output = execute(suite, minimum=minimum)
                self.assertEqual(code, expected)
                if expected:
                    self.assertIn('cobertura abaixo do piso (3)', output)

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
        with (patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': 'summary.md'}),
              patch.object(ci.sys, 'platform', 'linux'),
              patch.object(ci.unittest, 'TestLoader'),
              patch.object(ci, 'run_suite', return_value=0) as run):
            self.assertEqual(ci.main(['metadata']), 0)
            self.assertEqual(run.call_args.kwargs['summary'], Path('summary.md'))
            self.assertEqual(run.call_args.kwargs['minimum'], 15)
            self.assertEqual(run.call_args.kwargs['suite_name'], 'metadata')
