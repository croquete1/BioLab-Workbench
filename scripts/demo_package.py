"""Gera um pacote ZIP portátil da demonstração fictícia; não é um instalador."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo

if __package__:
    from .cli_exit import exit_cli, report_error
    from .demo_panel import render_panel
else:
    from cli_exit import exit_cli, report_error
    from demo_panel import render_panel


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
FIXED_DATE = (1980, 1, 1, 0, 0, 0)


def build_package():
    """Produzir apenas os quatro membros fixos, sem publicar ficheiros intermédios."""
    # Normalizar finais de linha do checkout; não recolher ficheiros locais do utilizador.
    license_text = LICENSE_PATH.read_text(encoding='utf-8')
    contents = {
        'LICENSE.txt': license_text.encode('utf-8'),
        'LEIA-ME.txt': INSTRUCTIONS.encode('utf-8'),
        'painel.html': render_panel().encode('utf-8'),
    }
    manifest = ''.join(
        f'{sha256(data).hexdigest()}  {name}\n'
        for name, data in sorted(contents.items())
    )
    contents['SHA256SUMS'] = manifest.encode('ascii')
    output = BytesIO()
    # Sem compressão nem timestamps do sistema: resultado estável para os mesmos bytes.
    with ZipFile(output, 'w', compression=ZIP_STORED) as archive:
        for name, data in sorted(contents.items()):
            info = ZipInfo(name, date_time=FIXED_DATE)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_STORED
            archive.writestr(info, data)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        package = build_package()
    except ValueError:
        return report_error('Fixture de demonstração inválida.', 2)
    except OSError:
        return report_error('Falha ao preparar o pacote.', 1)
    try:
        sys.stdout.buffer.write(package)
        sys.stdout.buffer.flush()
    except OSError:
        return report_error('Falha de escrita.', 1)
    return 0


if __name__ == '__main__':
    exit_cli(main())
