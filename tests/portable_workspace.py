"""Prova opcional entre sistemas. Só admite o pacote idêntico ao do checkout local."""

from pathlib import Path
import subprocess
import sys
import tempfile

from scripts import package_verify, workspace_package
from scripts.cli_exit import exit_cli, report_error, write_output
from scripts.local_input import read_stdin
from scripts.package_format import MAX_PACKAGE_BYTES
from tests.test_workspace_notebook import WorkspaceNotebookTests
from tests.test_workspace_package import WorkspacePackageTests


def verify_browser(payload: bytes) -> bytes:
    # Nunca abrir HTML arbitrário. Nem os hashes recalculados do ZIP nem o
    # nome dos membros autorizam conteúdo distinto da versão própria fixada.
    if (type(payload) is not bytes or len(payload) > MAX_PACKAGE_BYTES
            or payload != workspace_package.build_package()):
        raise ValueError('Pacote diferente da versão local.')
    workspace_package.verify_checkout(payload)
    members = package_verify.verified_package(payload, 'workspace')
    with tempfile.TemporaryDirectory(prefix='biolab-portable-probe-') as directory:
        page = Path(directory) / 'notebook.html'
        with page.open('xb') as output:
            output.write(members.read('notebook.html'))
        if page.read_bytes() != workspace_package.source_text(workspace_package.NOTEBOOK):
            raise OSError('Extração incompleta.')
        notebook = WorkspaceNotebookTests()
        notebook.verify_workflow(page)
        notebook.verify_local_import(page)
        exported = notebook.verify_local_export(page)
        WorkspacePackageTests().verify_extracted_notebook(payload)
    # Só emitir o ficheiro exportado pelo navegador após as quatro provas
    # e a limpeza. O produtor pode voltar a validá-lo no seu próprio SO.
    return exported


def main() -> int:
    if len(sys.argv) != 1:
        return report_error('Ler o pacote exclusivamente por stdin.', 2)
    try:
        payload = read_stdin(MAX_PACKAGE_BYTES)
        exported = verify_browser(payload)
    except ValueError:
        return report_error('Pacote inválido ou divergente.', 2)
    except (OSError, RuntimeError, AssertionError, subprocess.SubprocessError):
        return report_error('Não foi possível concluir a prova no navegador local.', 1)
    return write_output(exported)


if __name__ == '__main__':
    exit_cli(main())
