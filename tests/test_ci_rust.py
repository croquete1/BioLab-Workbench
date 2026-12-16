"""Provas da validação de relatórios Cargo, sem exigir Rust nos jobs Python."""
from io import StringIO
import subprocess
import unittest
from unittest.mock import patch

from scripts import run_ci_rust as ci


def fixture(platform='linux', *, grow=False):
    floors = ci.MIN_PASSED | (ci.WINDOWS_FLOORS if platform == 'win32' else {})
    required = ci.required_successes(platform)
    lines = []
    for target, floor in floors.items():
        skips = ci.IGNORED.get(target, {})
        path = target.replace('/', '\\') if platform == 'win32' else target
        header = ('Doc-tests ' + target[4:] if target.startswith('doc:') else
                  'Running ' + ('unittests ' if target.startswith('src/') else '') + path + ' (target/fixture)')
        passed = floor + int(grow and target == 'src/lib.rs')
        total = passed + len(skips)
        lines.extend([header, f'running {total} tests'])
        names = sorted(required[target])
        if grow and target == 'src/lib.rs':
            names.append('new_test_fixture')
        lines.extend(f'test {name} ... ok' for name in names)
        for name, reason in skips.items():
            lines.append(f'test {name} ... ignored, {reason}')
        if target == 'tests/queue.rs':
            lines.extend(['running 1 test', 'running 1 test', 'test relative_queue_child ... ok',
                          f'test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; {total - 1} filtered out; finished in 0.01s'])
        lines.append(f'test result: ok. {passed} passed; 0 failed; {len(skips)} ignored; 0 measured; 0 filtered out; finished in 0.01s')
    return '\n'.join(lines) + '\n'


class RustCITests(unittest.TestCase):
    def test_baselines_and_growth(self):
        for platform in ('linux', 'win32'):
            for grow in (False, True):
                totals = ci.verify_output(fixture(platform, grow=grow), platform)
                self.assertEqual(len(totals), 13)
                self.assertEqual(sum(value[1] for value in totals.values()), 6)
                self.assertEqual(totals['src/lib.rs'][0], 70 + int(grow))
                self.assertEqual(totals['tests/queue.rs'][0], 34 if platform == 'linux' else 33)

    def test_missing_or_reduced_target_cannot_be_compensated(self):
        data = fixture(grow=True)
        name = sorted(ci.required_successes('linux')['src/main.rs'])[0]
        reduced = data.replace(f'test {name} ... ok\n', '').replace(
            'running 14 tests', 'running 13 tests').replace('14 passed;', '13 passed;')
        with self.assertRaisesRegex(ValueError, 'piso'):
            ci.verify_output(reduced, 'linux')
        start = data.index('Running tests/adapter_cli.rs')
        end = data.index('Running tests/canonical_properties.rs')
        with self.assertRaisesRegex(ValueError, 'ausentes'):
            ci.verify_output(data[:start] + data[end:], 'linux')

    def test_ignored_identity_reason_and_count(self):
        data = fixture()
        for altered in (data.replace('exchange_log_baseline_manual', 'unexpected'),
                        data.replace('medição manual opt-in', 'outra razão', 1),
                        data.replace('test exchange_log_baseline_manual ... ignored, medição manual opt-in, sem limite temporal em CI partilhado\n', '')):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_reject_filtered_or_incomplete_subprocess_proofs(self):
        data = fixture()
        for altered in (data.replace('37 filtered out;', '36 filtered out;'),
                        data.replace('running 1 test\nrunning 1 test', 'running 1 test'),
                        data.replace('0 filtered out;', '1 filtered out;', 1),
                        data.replace('test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 37 filtered out; finished in 0.01s\n', '')):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_malformed_duplicate_and_missing_results(self):
        data = fixture()
        for altered in (data.replace('70 passed;', '69 passed;'),
                        data.replace('test result: ok.', 'test result: unfamiliar.', 1),
                        data.replace('Running unittests src/main.rs', 'Running unittests src/lib.rs'),
                        data.rsplit('test result:', 1)[0], ''):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_cargo_command_and_failure_propagation(self):
        for status, output, expected in ((0, fixture(), 0), (0, '', 1), (101, fixture(), 1)):
            stream = StringIO()
            with patch.object(ci.subprocess, 'run', return_value=subprocess.CompletedProcess([], status, output)) as run:
                self.assertEqual(ci.run_cargo('1.85.0', platform='linux', stream=stream), expected)
                run.assert_called_once_with(['cargo', '+1.85.0', 'test', '--locked', '--offline', '--color', 'never'],
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            encoding='utf-8', errors='replace', check=False)
            self.assertTrue(stream.getvalue().startswith(output))
        with patch.object(ci.subprocess, 'run', side_effect=OSError):
            self.assertEqual(ci.run_cargo(platform='linux', stream=StringIO()), 1)

    def test_unsupported_platform_never_runs_cargo(self):
        with patch.object(ci.subprocess, 'run') as run:
            self.assertEqual(ci.run_cargo(platform='darwin', stream=StringIO()), 1)
            run.assert_not_called()

    def test_success_identity_baselines_and_platform_differences(self):
        for platform, expected in (('linux', 196), ('win32', 193)):
            required = ci.required_successes(platform)
            self.assertEqual(set(required), set(ci.MIN_PASSED))
            self.assertEqual(sum(map(len, required.values())), expected)
            floors = ci.MIN_PASSED | (ci.WINDOWS_FLOORS if platform == 'win32' else {})
            self.assertEqual({target: len(names) for target, names in required.items()}, floors)
        self.assertNotEqual(ci.required_successes('linux')['src/lib.rs'],
                            ci.required_successes('win32')['src/lib.rs'])

    def test_missing_duplicate_or_replaced_success(self):
        data = fixture()
        first, second = sorted(ci.required_successes('linux')['src/lib.rs'])[:2]
        for altered in (data.replace(f'test {first} ... ok\n', '', 1),
                        data.replace(f'test {first} ... ok', f'test {second} ... ok', 1),
                        data.replace(f'test {first} ... ok', 'test replacement ... ok', 1)):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_wrong_or_duplicate_child_success_is_rejected(self):
        data = fixture()
        for altered in (data.replace('test relative_queue_child ... ok', 'test wrong_child ... ok'),
                        data.replace('test relative_queue_child ... ok',
                                     'test relative_queue_child ... ok\ntest relative_queue_child ... ok'),
                        data.replace('running 1 test\nrunning 1 test\ntest relative_queue_child ... ok',
                                     'test relative_queue_child ... ok\nrunning 1 test\nrunning 1 test')):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_unexpected_terminal_and_conflicting_ignore(self):
        data = fixture()
        name = sorted(ci.required_successes('linux')['tests/queue.rs'])[0]
        for altered in (data.replace(f'test {name} ... ok', f'test {name} ... FAILED'),
                        data.replace(f'test {name} ... ok', 'test abrupt_queue_child ... ok'),
                        data + 'test stray ... ok\n'):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')
