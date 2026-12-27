"""Pacote portátil: reprodução, correspondência, CLI e browser após extração."""
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts import package_format, package_verify, workspace_notebook, workspace_package
from tests.browser_support import BrowserDirectory
from tests.e2e_keyboard import Browser

ROOT = Path(__file__).resolve().parents[1]


class WorkspacePackageTests(unittest.TestCase):
    def test_reproducible_package_and_fixture(self):
        payload = workspace_package.build_package()
        self.assertEqual(payload, workspace_package.build_package())
        workspace_package.verify_checkout(payload)
        with ZipFile(BytesIO(payload)) as archive:
            self.assertEqual(tuple(archive.namelist()), package_format.MEMBERS['workspace'])
            self.assertEqual(archive.read('notebook.html'),
                             workspace_package.source_text(workspace_package.NOTEBOOK))
            data = workspace_notebook.decode_notebook(archive.read('caderno-exemplo.json'))
            self.assertEqual(len(data), 2)
            self.assertIn('Exemplo fictício'.encode(), archive.read('dossier-exemplo.html'))
            self.assertIn('nenhuma conferência real ocorreu'.encode(),
                          archive.read('dossier-exemplo.html'))

    def test_recomputed_hashes_do_not_prove_checkout_match(self):
        contents = workspace_package.contents()
        for name in contents:
            mutated = dict(contents)
            mutated[name] += b'\n'
            payload = package_format.build_stored_package('workspace', mutated)
            package_verify.verify_package(payload, 'workspace')
            with self.subTest(name=name), self.assertRaises(ValueError):
                workspace_package.verify_checkout(payload)
        with self.assertRaises(ValueError):
            workspace_package.verify_checkout(b'null')

    def test_portable_probe_refuses_foreign_html_before_starting_any_browser(self):
        from tests import portable_workspace

        contents = workspace_package.contents()
        contents['notebook.html'] += b'<!-- other checkout -->'
        changed = package_format.build_stored_package('workspace', contents)
        package_verify.verify_package(changed, 'workspace')
        with patch.object(portable_workspace.WorkspaceNotebookTests, 'verify_workflow') as workflow:
            for payload in (changed, b'', b'x' * (package_format.MAX_PACKAGE_BYTES + 1)):
                with self.assertRaises(ValueError):
                    portable_workspace.verify_browser(payload)
            workflow.assert_not_called()
        result = subprocess.run(
            [sys.executable, '-m', 'tests.portable_workspace'], cwd=ROOT, input=changed,
            capture_output=True, timeout=15,
        )
        self.assertEqual((result.returncode, result.stdout), (2, b''))
        self.assertNotIn(b'other checkout', result.stderr)

    def test_portable_probe_does_not_publish_a_prefix_after_late_failure(self):
        from tests import portable_workspace as probe

        with (patch.object(probe, 'read_stdin', return_value=workspace_package.build_package()),
              patch.object(probe.WorkspaceNotebookTests, 'verify_workflow'),
              patch.object(probe.WorkspaceNotebookTests, 'verify_local_import'),
              patch.object(probe.WorkspaceNotebookTests, 'verify_local_export', return_value=b'partial'),
              patch.object(probe.WorkspacePackageTests, 'verify_extracted_notebook',
                           side_effect=AssertionError('last check')),
              patch.object(probe, 'write_output') as publish,
              patch.object(probe, 'report_error', return_value=1) as report,
              patch.object(sys, 'argv', ['tests.portable_workspace'])):
            self.assertEqual(probe.main(), 1)
            publish.assert_not_called()
            report.assert_called_once()

    def test_cli_build_verify_and_failure(self):
        prefix = [sys.executable, '-m', 'scripts.workspace_package']
        result = subprocess.run(prefix + ['build'], cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, workspace_package.build_package())
        self.assertEqual(result.stderr, b'')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pacote.zip'
            built = subprocess.run(prefix + ['build', '--output', str(path)], cwd=ROOT,
                                   capture_output=True, timeout=30)
            self.assertEqual((built.returncode, built.stdout, built.stderr), (0, b'', b''))
            self.assertEqual(path.read_bytes(), result.stdout)
            repeated = subprocess.run(prefix + ['build', '--output', str(path)], cwd=ROOT,
                                      capture_output=True, timeout=30)
            self.assertEqual((repeated.returncode, repeated.stdout), (1, b''))
            self.assertEqual(path.read_bytes(), result.stdout)
            command = prefix + ['verify', '--input', str(path)]
            verified = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertIn(b'checkout local', verified.stdout)
            generic = subprocess.run([sys.executable, '-m', 'scripts.package_verify',
                                      'workspace', str(path)], cwd=ROOT,
                                     capture_output=True, timeout=30)
            self.assertEqual(generic.returncode, 0, generic.stderr)
            path.write_bytes(b'null')
            invalid = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((invalid.returncode, invalid.stdout), (2, b''))
            path.unlink()
            missing = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((missing.returncode, missing.stdout), (1, b''))
        with patch.object(workspace_package, 'NOTEBOOK', ROOT / 'absent-notebook.html'):
            with self.assertRaises(OSError):
                workspace_package.build_package()

    def test_extracted_notebook_import_edit_and_dossier(self):
        self.verify_extracted_notebook(workspace_package.build_package())

    def verify_extracted_notebook(self, payload: bytes) -> None:
        workspace_package.verify_checkout(payload)
        with BrowserDirectory(prefix='biolab-portable-') as directory:
            root = Path(directory) / 'extraido'
            root.mkdir()
            # Extrair apenas os membros fixos depois de conferir o pacote próprio.
            members = package_verify.verified_package(payload, 'workspace')
            for name in package_format.MEMBERS['workspace']:
                (root / name).write_bytes(members.read(name))
            browser = Browser(directory)
            try:
                browser.confirm_workspace_browser()
                tools = browser.open(root / 'notebook.html', width=360, height=800)
                dom = tools.call('DOM.getDocument')['root']['nodeId']
                node = tools.call('DOM.querySelector', nodeId=dom, selector='#importar')['nodeId']
                self.assertGreater(node, 0)
                tools.call('DOM.setFileInputFiles', nodeId=node,
                           files=[str(root / 'caderno-exemplo.json')])
                result = tools.evaluate("""new Promise(resolve => {
                    const step = () => {
                        const input = document.getElementById('importar');
                        const text = document.getElementById('status').textContent;
                        if (!input.disabled && text) {
                            resolve([text, document.getElementById('contagem').textContent]);
                        } else requestAnimationFrame(step);
                    };
                    step();
                })""", await_promise=True)
                self.assertIn('Caderno importado', result[0])
                self.assertEqual(result[1], '(2/2)')
                self.assertTrue(tools.evaluate("""(() => {
                    const $ = id => document.getElementById(id);
                    [...document.querySelectorAll('button')]
                        .find(button => button.textContent === 'Editar 1').click();
                    $('titulo').value = 'Fixture editada';
                    $('guardar').click();
                    return $('lista').textContent.includes('Fixture editada');
                })()"""))
                self.assertTrue(tools.evaluate(
                    'document.documentElement.scrollWidth <= document.documentElement.clientWidth'))
                tools = browser.open(root / 'dossier-exemplo.html', width=360, height=800)
                self.assertTrue(tools.evaluate(
                    "document.body.textContent.includes('nenhuma conferência real ocorreu')"))
                self.assertTrue(tools.evaluate(
                    'document.documentElement.scrollWidth <= document.documentElement.clientWidth'))
                self.assertEqual(tools.evaluate('document.scripts.length'), 0)
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main()
