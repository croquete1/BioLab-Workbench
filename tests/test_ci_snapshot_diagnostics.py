"""Diagnósticos de entrada da auditoria CI offline, sem ligações externas."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import check_ci_protection as ci


class SnapshotDiagnosticsTests(unittest.TestCase):
    def test_errors_identify_role_without_exposing_path_or_content(self):
        for index, role in enumerate(('ruleset', 'execução', 'jobs')):
            for payload, expected in ((None, 1), (b'{"private-payload":', 2)):
                with self.subTest(role=role, expected=expected), TemporaryDirectory() as tmp:
                    inputs = [Path(tmp) / f'private-path-{n}.json' for n in range(3)]
                    for candidate in inputs:
                        candidate.write_bytes(b'{"head_branch":"fix/fixture"}')
                    if payload is None:
                        inputs[index].unlink()
                    else:
                        inputs[index].write_bytes(payload)
                    argv = [*map(str, inputs), '--head', 'a' * 40, '--run', '1',
                            '--attempt', '1']
                    out, err = BytesIO(), StringIO()
                    # Os contratos dos conteúdos são cobertos no teste da auditoria.
                    with (patch.object(ci, 'check_ruleset'),
                          patch.object(ci, 'check_run', return_value='pull_request'),
                          patch.object(ci, 'read_snapshot', wraps=ci.read_snapshot) as read,
                          redirect_stdout(SimpleNamespace(buffer=out)), redirect_stderr(err)):
                        self.assertEqual(ci.main(argv), expected)
                    self.assertIn(f'({role})', err.getvalue())
                    self.assertNotIn('private-', err.getvalue())
                    self.assertEqual(out.getvalue(), b'')
                    self.assertEqual([call.args[0] for call in read.call_args_list],
                                     inputs[:index + 1])
