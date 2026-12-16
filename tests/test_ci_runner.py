"""Provas da descoberta e dos códigos de saída do runner CI."""
from io import StringIO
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


def execute(suite, allowed=None):
    stream = StringIO()
    code = ci.run_suite(suite, allowed_skips=allowed or {}, stream=stream)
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
                      patch.object(ci.unittest, 'TestLoader') as loader,
                      patch.object(ci, 'run_suite', return_value=7) as run):
                    self.assertEqual(ci.main([name]), 7)
                    loader.return_value.discover.assert_called_once_with(
                        str(ci.ROOT / 'tests'), pattern=pattern)
                    run.assert_called_once_with(loader.return_value.discover.return_value,
                        allowed_skips=ci.PLATFORM_SKIPS[platform] if name == 'unit' else {},
                        stream=sys.stderr)
