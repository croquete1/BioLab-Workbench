"""O produtor confirmado pelo Cargo tem de ser o que a bateria vai exercer."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests import metadata_build as build
from tests.probe_environment import probe_environment


class MetadataBuildTests(unittest.TestCase):
    def test_integration_build_uses_private_targets_and_restores_parent_on_failure(self):
        original = self.files[build.CORE]
        with probe_environment(CARGO_TARGET_DIR=str(self.target)), original.open('rb') as held:
            with self.assertRaises(build.BuildFailure), build.integration_target():
                private = build.target_directory()
                self.assertEqual(private.parent, self.target)
                self.assertNotEqual(private, original.parent)
                with build.integration_target():
                    nested = build.target_directory()
                    self.assertNotEqual(nested, private)
                    self.assertEqual(nested.parent, private)
                self.assertFalse(nested.exists())
                self.assertEqual(build.target_directory(), private)
                files = build.expected_files(private, integrated=True)
                report = self.messages(self.artifacts(files))
                result = subprocess.CompletedProcess([], 0, stdout=report)
                with patch.object(build.subprocess, 'run', return_value=result) as invoke:
                    self.assertEqual(build.build_producers(integrated=True), files)
                    self.assertEqual(invoke.call_args.kwargs['env']['CARGO_TARGET_DIR'], str(private))
                    self.assertIn(str(private), invoke.call_args.args[0])
                    result.returncode = 101
                    build.build_producers(integrated=True)
            self.assertFalse(private.exists())
            self.assertEqual(build.target_directory(), self.target)
            self.assertEqual(held.read(), b'fixture')
            self.assertEqual(original.read_bytes(), b'fixture')

    def test_integration_build_restores_absent_target_and_redacts_cargo_errors(self):
        from scripts.verify_local_delivery import _diagnostic

        with patch.object(os, 'environ', {}), patch.object(build, 'ROOT', self.root):
            with build.integration_target():
                private = build.target_directory()
                self.assertEqual(private.parent, self.root / 'target')
            self.assertNotIn('CARGO_TARGET_DIR', os.environ)
            self.assertFalse(private.exists())
        for token, category in ((b'os error 32)', 'sharing'), (b'LNK1104', 'link-input'),
                                (b'os error 5)', 'access'), (b'other', 'build')):
            result = subprocess.CompletedProcess([], 101, stdout=b'PRIVATE', stderr=b'PRIVATE ' + token)
            with self.subTest(category=category):
                error = build.BuildFailure(result)
                self.assertEqual((error.code, error.category), (101, category))
                self.assertNotIn('PRIVATE', str(error))
                self.assertEqual(_diagnostic(error).split(), ['F02-DIAG', 'setup', 'cargo:101', category])

    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name).resolve()
        self.target = self.root / 'out with spaces'
        self.files = build.expected_files(self.target)
        self.events = self.artifacts(self.files)

    @staticmethod
    def artifacts(targets):
        events = []
        for name, path in targets.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'fixture')
            core = name == build.CORE
            source = build.ROOT / ('src/main.rs' if core else f'examples/{name}.rs')
            events.append({
                'reason': 'compiler-artifact',
                'manifest_path': str(build.ROOT / 'Cargo.toml'),
                'target': {'kind': ['bin' if core else 'example'], 'name': name,
                           'src_path': str(source)},
                'profile': {'test': False},
                'executable': str(path),
            })
        events.append({'reason': 'build-finished', 'success': True})
        return events

    @staticmethod
    def messages(events):
        return b''.join(json.dumps(item).encode('utf-8') + b'\n' for item in events)

    def test_build_uses_one_offline_invocation_and_the_configured_directory(self):
        result = subprocess.CompletedProcess([], 0, stdout=self.messages(self.events))
        with (probe_environment(CARGO_TARGET_DIR=str(self.target)),
              patch.object(build.subprocess, 'run', return_value=result) as invoke):
            self.assertEqual(build.build_producers(), self.files)
        invoke.assert_called_once()
        args, kwargs = invoke.call_args
        command = args[0]
        self.assertEqual(command[:6], [
            'cargo', '+1.100.1', 'build', '--locked', '--offline', '--message-format=json',
        ])
        self.assertEqual(command[6:10], ['--target-dir', str(self.target), '--bin', 'biolab-core'])
        self.assertEqual(command[10::2], ['--example'] * len(build.EXAMPLES))
        self.assertEqual(command[11::2], list(build.EXAMPLES))
        self.assertEqual(kwargs['cwd'], build.ROOT)
        self.assertEqual(kwargs['env']['RUSTUP_AUTO_INSTALL'], '0')
        self.assertEqual(kwargs['env']['CARGO_NET_OFFLINE'], 'true')
        for release in (False, True):
            with self.subTest(release=release):
                targets = build.expected_files(self.target, integrated=True, release=release)
                self.assertEqual(set(targets), {build.CORE, build.GUARDED})
                staged = self.artifacts(targets)
                payload = self.messages(staged)
                result = subprocess.CompletedProcess([], 0, stdout=payload)
                with (probe_environment(CARGO_TARGET_DIR=str(self.target)),
                      patch.object(build.subprocess, 'run', return_value=result) as invoke):
                    self.assertEqual(build.build_producers(integrated=True, release=release), targets)
                args = invoke.call_args.args[0]
                self.assertEqual(args[:5], ['cargo', 'build', '--locked', '--offline', '--message-format=json'])
                self.assertEqual(args[-2:], ['--example', 'guarded_echo'])
                self.assertEqual('--release' in args, release)
                for other in (self.messages(self.events), self.messages([staged[0], self.events[-1]])):
                    with self.assertRaises(ValueError):
                        build.verify_artifacts(other, self.target, integrated=True, release=release)
                with self.assertRaises(ValueError):
                    build.verify_artifacts(payload, self.target, integrated=True, release=not release)

    def test_relative_target_is_anchored_to_the_checkout_and_ambiguous_values_fail(self):
        with patch.object(os, 'environ', {}):
            self.assertEqual(build.target_directory(), (build.ROOT / 'target').resolve())
            os.environ['CARGO_TARGET_DIR'] = 'another build'
            self.assertEqual(build.target_directory(), (build.ROOT / 'another build').resolve())
            for value in ('', '//host/out', r'\\host\out'):
                os.environ['CARGO_TARGET_DIR'] = value
                with patch.object(build.subprocess, 'run') as invoke:
                    with self.assertRaises(ValueError):
                        build.build_producers()
                    invoke.assert_not_called()

    def test_missing_or_failed_build_never_falls_back_to_an_existing_file(self):
        payload = self.messages(self.events)
        failed = subprocess.CompletedProcess([], 1, stdout=payload)
        with (probe_environment(CARGO_TARGET_DIR=str(self.target)),
              patch.object(build.subprocess, 'run', return_value=failed),
              self.assertRaises(RuntimeError)):
            build.build_producers()
        other = self.root / 'target'
        for path in build.expected_files(other).values():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'old')
        with self.assertRaises(ValueError):
            build.verify_artifacts(payload, other)
        missing = self.files[build.CORE]
        missing.unlink()
        with self.assertRaises(ValueError):
            build.verify_artifacts(payload, self.target)
        missing.mkdir()
        with self.assertRaises(ValueError):
            build.verify_artifacts(payload, self.target)

    def test_wrong_project_profile_sources_and_duplicate_or_omitted_outputs_fail(self):
        core, *remaining = self.events
        for mutation in [
                {'manifest_path': str(self.target / 'Cargo.toml')},
                {'profile': {'test': True}}, {'profile': {'test': 0}},
                {'target': {**core['target'], 'name': 'other'}},
                {'target': {**core['target'], 'kind': ['example']}},
                {'target': {**core['target'], 'src_path': 'src/other.rs'}},
                {'executable': str(self.files[build.EXAMPLES[0]])}]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                build.verify_artifacts(self.messages([{**core, **mutation}, *remaining]), self.target)
        for index, event in enumerate(self.events[:-1]):
            missing = self.events[:index] + self.events[index + 1:]
            for selection in (missing, [event, *self.events]):
                with self.assertRaises(ValueError):
                    build.verify_artifacts(self.messages(selection), self.target)

    def test_partial_oversized_or_unsuccessful_cargo_report_is_not_confirmation(self):
        complete = self.messages(self.events)
        for bad in [
                complete.rstrip(), complete + complete, self.messages(self.events[:-1]),
                complete.replace(b'"success": true', b'"success": false'),
                complete.replace(b'"success": true', b'"success": false, "success": true'),
                complete.replace(b'"success": true', b'"success": 1'),
                b'null\n' + complete, b'\xff\n' + complete,
                b' ' * build.MAX_REPORT_BYTES + complete]:
            with self.assertRaises(ValueError):
                build.verify_artifacts(bad, self.target)
