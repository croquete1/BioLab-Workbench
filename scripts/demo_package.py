"""Gera um pacote ZIP portátil da demonstração fictícia; não é um instalador."""
import argparse
from pathlib import Path

if __package__:
    from .workspace_output import publish
    from .cli_exit import exit_cli, report_error
    from .demo_panel import render_panel
    from .package_format import FIXED_DATE, build_stored_package
else:
    from workspace_output import publish
    from cli_exit import exit_cli, report_error
    from demo_panel import render_panel
    from package_format import FIXED_DATE, build_stored_package


INSTRUCTIONS = """BioLab Workbench — demonstração offline

1. Extrair o ZIP para um diretório à escolha.
2. Abrir painel.html num navegador local.
3. Consultar SHA256SUMS para verificar a integridade dos três ficheiros.

A demonstração contém apenas dados fictícios, sem significado biológico.
Não executa experiências, não observa hardware e não apresenta resultados
científicos ou clínicos. Não necessita de rede, servidor ou dependências.
Os hashes verificam a integridade dos bytes, não autenticidade ou ciência.
Não é uma release instalável. Consultar LICENSE.txt.
"""
LICENSE_PATH = Path(__file__).resolve().parents[1] / 'LICENSE'


def build_package():
    """Produzir apenas os quatro membros fixos, sem publicar ficheiros intermédios."""
    # Normalizar finais de linha do checkout; não recolher ficheiros locais do utilizador.
    license_text = LICENSE_PATH.read_text(encoding='utf-8')
    contents = {
        'LICENSE.txt': license_text.encode('utf-8'),
        'LEIA-ME.txt': INSTRUCTIONS.encode('utf-8'),
        'painel.html': render_panel().encode('utf-8'),
    }
    return build_stored_package('demo', contents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        package = build_package()
    except ValueError:
        return report_error('Fixture de demonstração inválida.', 2)
    except OSError:
        return report_error('Falha ao preparar o pacote.', 1)
    return publish(package, args.output)


if __name__ == '__main__':
    exit_cli(main())
