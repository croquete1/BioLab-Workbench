"""Provas do preflight Rust, sem exigir instalação do compilador."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_ci_rust_versions as ci


class RustVersionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.manifest = self.root / 'Cargo.toml'
        self.manifest.write_text('[package]\nrust-version = "1.85"\n', encoding='utf-8')
        self.channel = self.root / 'rust-toolchain.toml'
        self.channel.write_text('[toolchain]\nchannel = "1.100.1"\n', encoding='utf-8')
        self.versions = ('1.100.1', '1.85.1', '1.85.0')
        self.calls = []

    def run_version(self, command, **kwargs):
        self.calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, f'{command[0]} {command[1][1:]} (abc 2026-01-01)\n', '')

    def check(self, versions=None, run=None):
        with redirect_stdout(StringIO()):
            ci.check_versions(*(self.versions if versions is None else versions),
                              root=self.root, run=self.run_version if run is None else run)

    def test_exact_six_commands(self):
        self.check()
        self.assertEqual(self.calls, [
            ([program, '+' + version, '--version'], dict(cwd=self.root,
             capture_output=True, encoding='utf-8', check=True, timeout=30))
            for version in self.versions for program in ('rustc', 'cargo')])

    def test_invalid_configuration_prevents_commands(self):
        for versions in [('1.100.1', '1.85.0', '1.85.1'),
                         ('1.100.1', '1.85.0', '1.85.0'),
                         ('1.100.1-nightly', '1.85.1', '1.85.0'),
                         ('1.100.1', '1.85.2', '1.85.1')]:
            with self.subTest(versions=versions), self.assertRaises(ValueError):
                self.check(versions)
        self.channel.write_text('[toolchain]\nchannel = "stable"\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.check()
        self.assertEqual(self.calls, [])

    def test_wrong_version_or_prerelease_in_either_program(self):
        for program in ('rustc', 'cargo'):
            for suffix in ('1.100.0', '1.100.1-nightly', '1.100.1-beta.1', '1.100.10', '1.100.1\nextra'):
                def wrong(command, **kwargs):
                    result = self.run_version(command, **kwargs)
                    if command[0] == program:
                        result.stdout = f'{program} {suffix}\n'
                    return result
                with self.subTest(program=program, suffix=suffix), self.assertRaises(ValueError):
                    self.check(run=wrong)

    def test_command_error_and_timeout_are_not_success(self):
        for error in (OSError('fixture'), subprocess.CalledProcessError(1, 'cargo'),
                      subprocess.TimeoutExpired('rustc', 30)):
            with self.subTest(error=error), patch.object(ci, 'check_versions', side_effect=error):
                with redirect_stderr(StringIO()):
                    self.assertEqual(ci.main(list(self.versions)), 1)

    def test_manifest_exact_patch_and_migration(self):
        self.manifest.write_text('[package]\nrust-version = "1.89.0"\n', encoding='utf-8')
        self.check(('1.100.1', '1.90.0', '1.89.0'))
        self.assertEqual(len(self.calls), 6)
