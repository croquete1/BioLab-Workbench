"""Pacote portátil de caderno próprio e demonstrações fictícias, sem instalador."""
import argparse
from pathlib import Path

from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .package_format import MAX_PACKAGE_BYTES, build_stored_package
from .package_verify import verified_package
from .report_audit_contract import FLAGS, encode_report
from .workspace_dossier import build as build_dossier
from .workspace_notebook import encode_records, decode_notebook
from .workspace_output import publish

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / 'workbench' / 'notebook.html'
LICENSE = ROOT / 'LICENSE'
INSTRUCTIONS = """BioLab Workbench — caderno portátil

1. Antes de extrair, confirmar a correspondência com um checkout local de confiança:
   python -m scripts.workspace_package verify --input caderno-portatil.zip
2. Extrair o ZIP para um diretório novo à escolha.
3. Abrir notebook.html em Chrome, Chromium ou Edge.
4. Importar caderno-exemplo.json explicitamente; experimentar editar, desfazer
   e exportar para outro ficheiro. Não substituir o exemplo original.
5. Abrir dossier-exemplo.html para consultar um exemplo estático imprimível.

O pacote inclui apenas software próprio e dados de demonstração fictícios.
O exemplo de diagnóstico não corresponde a uma execução ou observação real.
Não incluir dados pessoais, clínicos ou sensíveis no caderno.
A página não executa tarefas; não necessita de servidor, Python ou Rust.
Os registos permanecem em memória até à exportação manual.
SHA256SUMS cobre os cinco membros de conteúdo; não é uma assinatura.
A comparação com o checkout não autentica a proveniência do próprio checkout.
Não é um instalador, release científica ou motor de cálculo.
Consultar LICENSE.txt.
"""


def source_text(path):
    # Mesmos bytes em checkouts com LF ou CRLF, sem consultar ficheiros de trabalho.
    data = read_regular_file(path, MAX_PACKAGE_BYTES)
    if len(data) > MAX_PACKAGE_BYTES:
        raise ValueError('Fonte demasiado extensa.')
    return data.decode('utf-8').replace('\r\n', '\n').encode('utf-8')


def example_notebook():
    rows = [
        {'id': 1, 'title': 'Fixture de planeamento', 'state': 'rascunho',
         'objective': 'Conferir a apresentação de software próprio.', 'notes': 'Exemplo fictício.'},
        {'id': 2, 'title': 'Revisão do formato', 'state': 'preparacao',
         'objective': 'Verificar a leitura de um documento sintético.', 'notes': 'Sem execução.'},
    ]
    payload = encode_records(rows)
    decode_notebook(payload)
    return payload


def example_diagnostic():
    return encode_report({
        'schema_version': 1, 'scope': 'explicit_local_documents', 'requested': 2,
        'counts': {'coherent': 1, 'invalid': 1, 'unreadable': 0},
        'items': [{'position': 1, 'kind': 'a2-json', 'state': 'coherent'},
                  {'position': 2, 'kind': 'a2-json', 'state': 'invalid'}],
        **dict.fromkeys(FLAGS, False),
    })


def contents():
    notebook = example_notebook()
    dossier = build_dossier(notebook, audit=example_diagnostic())
    # Distinguir inequivocamente o exemplo de um diagnóstico produzido.
    marker = b'<main>'
    if dossier.count(marker) != 1:
        raise ValueError('Estrutura do dossier inesperada.')
    dossier = dossier.replace(marker, marker +
                              '<p><strong>Exemplo fictício: nenhuma conferência real ocorreu.</strong></p>'
                              .encode('utf-8'), 1)
    return {
        'LEIA-ME.txt': INSTRUCTIONS.encode('utf-8'),
        'LICENSE.txt': source_text(LICENSE),
        'caderno-exemplo.json': notebook,
        'dossier-exemplo.html': dossier,
        'notebook.html': source_text(NOTEBOOK),
    }


def build_package():
    return build_stored_package('workspace', contents())


def verify_checkout(payload):
    """Estrutura, checksums e correspondência exata dos membros com a versão local."""
    members = verified_package(payload, 'workspace')
    for name, expected in contents().items():
        if not members.equals(name, expected):
            raise ValueError('Pacote não corresponde ao checkout local.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    build = sub.add_parser('build')
    build.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                       help='publicar sem substituir ficheiros; exige hard links no filesystem')
    check = sub.add_parser('verify')
    check.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == 'build':
            payload = build_package()
        else:
            verify_checkout(read_regular_file(args.input, MAX_PACKAGE_BYTES))
            payload = ('Pacote coerente e correspondente ao checkout local; '
                       'autenticidade não verificada.\n').encode('utf-8')
    except ValueError:
        return report_error('Pacote inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura ou preparação.', 1)
    return publish(payload, args.output) if args.mode == 'build' else write_output(payload)


if __name__ == '__main__':
    exit_cli(main())
