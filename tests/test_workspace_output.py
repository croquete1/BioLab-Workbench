"""Provas de publicação exclusiva, sem alterar os documentos originais."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import report_audit, report_audit_contract, workspace_dossier
from scripts import workspace_notebook, workspace_output

ROOT = Path(__file__).resolve().parents[1]
EMPTY = b'{"schema_version":1,"records":[]}'


class WorkspaceOutputTests(unittest.TestCase):
    def test_unknown_destination_never_prepares_a_publication(self):
        with patch.object(Path, 'lstat', side_effect=PermissionError), \
                patch.object(workspace_output.tempfile, 'NamedTemporaryFile') as create, \
                patch.object(workspace_output.os, 'link') as link:
            with self.assertRaises(PermissionError):
                workspace_output.publish_new(EMPTY, Path('unknown'))
            create.assert_not_called()
            link.assert_not_called()

    def test_existing_destination_and_racing_producer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado.json'
            path.write_bytes(b'original')
            with self.assertRaises(FileExistsError):
                workspace_output.publish_new(b'novo', path)
            self.assertEqual(path.read_bytes(), b'original')
            path.unlink()

            def racing_link(source, destination):
                self.assertEqual(Path(source).read_bytes(), b'novo')
                Path(destination).write_bytes(b'concorrente')
                raise FileExistsError('Corrida simulada')

            with patch.object(workspace_output.os, 'link', side_effect=racing_link):
                with self.assertRaises(FileExistsError):
                    workspace_output.publish_new(b'novo', path)
            self.assertEqual(path.read_bytes(), b'concorrente')
            self.assertEqual(list(root.iterdir()), [path])

    def test_write_sync_and_link_failure_leave_no_partial_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado.json'
            def short_write(stream, payload):
                stream.write(payload[:1])
                raise OSError('Escrita curta simulada')

            for target, attribute, effect in (
                    (workspace_output, 'write_complete', short_write),
                    (workspace_output.os, 'fsync', OSError('sync simulado')),
                    (workspace_output.os, 'link', OSError('link não suportado'))):
                with self.subTest(attribute=attribute):
                    with patch.object(target, attribute, side_effect=effect):
                        with self.assertRaises(OSError):
                            workspace_output.publish_new(b'novo', path)
                    self.assertFalse(path.exists())
                    self.assertEqual(list(root.iterdir()), [])

    def test_replaced_temporary_is_never_cleaned(self):
        factory = tempfile.NamedTemporaryFile
        for stage in ('before', 'during'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / 'resultado'
                original = root / 'original'

                def swap(source):
                    source.rename(original)
                    source.write_bytes(b'externo')

                @contextmanager
                def create(**kwargs):
                    with factory(**kwargs) as stream:
                        yield stream
                    if stage == 'before':
                        swap(Path(stream.name))

                def fail(source, destination):
                    if stage == 'during':
                        swap(source)
                    raise OSError('Falha simulada')

                with patch.object(tempfile, 'NamedTemporaryFile', create), \
                        patch.object(workspace_output.os, 'link', side_effect=fail) as link:
                    with self.assertRaises(OSError):
                        workspace_output.publish_new(EMPTY, path)
                self.assertEqual(link.call_count, int(stage == 'during'))
                self.assertFalse(path.exists())
                self.assertEqual(original.read_bytes(), EMPTY)
                self.assertEqual([p.read_bytes() for p in root.glob('*.tmp')], [b'externo'])

    def test_missing_link_is_not_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(workspace_output.os, 'link', return_value=None):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, root / 'resultado')
            self.assertEqual(list(root.iterdir()), [])

    def test_actual_publication_and_repeated_call(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado — novo.json'
            workspace_output.publish_new(EMPTY, path)
            self.assertEqual(path.read_bytes(), EMPTY)
            self.assertEqual(list(root.iterdir()), [path])
            with self.assertRaises(FileExistsError):
                workspace_output.publish_new(b'outro', path)
            self.assertEqual(path.read_bytes(), EMPTY)

    def test_cleanup_failure_does_not_remove_published_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado.json'
            with patch.object(Path, 'unlink', side_effect=OSError('limpeza simulada')):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, path)
            self.assertEqual(path.read_bytes(), EMPTY)
            temporary = list(root.glob('.biolab-output-*.tmp'))
            self.assertEqual(len(temporary), 1)
            self.assertEqual(temporary[0].read_bytes(), EMPTY)

    def test_real_notebook_and_dossier_cli_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, second = root / 'caderno.json', root / 'segundo.json'
            source.write_bytes(EMPTY)
            second.write_bytes(EMPTY)
            target = root / 'conjunto.json'
            cmd = [sys.executable, '-m', 'scripts.workspace_notebook',
                   'merge', '--input', str(source), '--input', str(second)]

            def run(command, path):
                return subprocess.run(command + ['--output', str(path)],
                                      cwd=ROOT, capture_output=True, timeout=30)

            result = run(cmd, target)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            self.assertEqual(target.read_bytes(), workspace_notebook.merge([EMPTY, EMPTY]))
            for existing in (source, second, target):
                result = run(cmd, existing)
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertEqual(existing.read_bytes(), EMPTY)
            second.write_bytes(b'null')
            missing = root / 'invalido.json'
            result = run(cmd, missing)
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(missing.exists())

            audit = root / 'diagnostico.json'
            report = report_audit.audit([('a2-json', second)])
            audit.write_bytes(report_audit_contract.encode_report(report))
            original = audit.read_bytes()
            command = [sys.executable, '-m', 'scripts.workspace_dossier',
                       '--notebook', str(source), '--audit', str(audit)]
            html = root / 'dossier.html'
            result = run(command, html)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            self.assertEqual(html.read_bytes(), workspace_dossier.build(EMPTY, audit=original))
            result = run(command, audit)
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertEqual(audit.read_bytes(), original)
            self.assertEqual(source.read_bytes(), EMPTY)
            self.assertFalse(list(root.glob('.biolab-output-*.tmp')))


if __name__ == '__main__':
    unittest.main()
