"""Conferir e reproduzir um pacote de comparação local sem extrair ficheiros."""
import argparse
from pathlib import Path

from . import adapter_catalog as catalog, adapter_resources as resources
from .catalog_html import render_html
from .catalog_model import calculate, encode
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .package_format import MAX_PACKAGE_BYTES, build_stored_package
from .package_verify import verified_package
from .panel_contract import fields, require

KIND = 'catalog'
INSTRUCTIONS = """BioLab Workbench · Comparação de catálogo v1

Conferir antes de abrir o HTML com o comando seguinte na raiz do projeto.
python -B -m scripts.catalog_verify caminho-do-pacote.zip

entradas.json inclui os descritores e as duas projeções guardadas.
comparacao.json conserva as diferenças numéricas nas unidades originais.
relatorio.html apresenta os mesmos cálculos. SHA256SUMS cobre estes ficheiros e este texto.

A conferência deteta discrepâncias internas. Não autentica a origem nem comprova
que as observações são atuais, ordenadas ou provenientes da mesma máquina.
Não há seleção de equipamentos, reserva de recursos ou autorização de execução.
""".encode('utf-8')


def _contents(descriptors: dict, previous: dict, current: dict, synthetic: bool,
              *, comparison_limit: int = MAX_PACKAGE_BYTES) -> dict[str, bytes]:
    require(type(synthetic) is bool)
    report, sides = calculate(descriptors, previous, current, byte_limit=comparison_limit)
    inputs = encode(dict(schema_version=1, scope='catalog_inputs', synthetic=synthetic,
                         catalog=descriptors, **sides))
    comparison = encode(report)
    require(len(comparison) <= comparison_limit)
    require(len(inputs) + len(comparison) + len(INSTRUCTIONS) < MAX_PACKAGE_BYTES)
    return {'LEIA-ME.txt': INSTRUCTIONS, 'entradas.json': inputs,
            'comparacao.json': comparison,
            'relatorio.html': render_html(report, synthetic=synthetic).encode('utf-8')}


def build(descriptors: dict, previous: dict, current: dict, *, synthetic: bool = False) -> bytes:
    return build_stored_package(KIND, _contents(descriptors, previous, current, synthetic))


def verify(payload: bytes) -> dict:
    """Verificar a estrutura uma vez e recalcular o JSON e o HTML a partir dos resumos."""
    try:
        package = verified_package(payload, KIND)
        require(package.equals('LEIA-ME.txt', INSTRUCTIONS))
        raw = package.read('entradas.json')
        data = resources.decode(raw, MAX_PACKAGE_BYTES)
        fields(data, {'schema_version', 'scope', 'synthetic', 'catalog', 'previous', 'current'})
        require(type(data['schema_version']) is int and data['schema_version'] == 1)
        require(data['scope'] == 'catalog_inputs' and type(data['synthetic']) is bool)
        require(len(encode(data['catalog'])) <= catalog.MAX_CATALOG)
        for side in ('previous', 'current'):
            fields(data[side], {'inventory_kind', 'inventory', 'nvidia', 'free_vram'})
            require(data[side]['inventory_kind'] in ('summary', 'process-summary'))
        contents = _contents(data['catalog'], data['previous'], data['current'], data['synthetic'],
                             comparison_limit=len(package.read('comparacao.json')))
        require(all(package.equals(name, expected) for name, expected in contents.items()))
        return {'schema_version': 1, 'scope': 'catalog_internal_consistency',
                'descriptor_count': data['catalog']['descriptor_count'], 'synthetic': data['synthetic'],
                'consistent': True, 'origin_verified': False, 'same_host_verified': False,
                'chronology_verified': False, **dict.fromkeys(catalog.FLAGS, False)}
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Comparação inválida ou incoerente.') from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('package', type=Path, metavar='PACOTE')
    args = parser.parse_args(argv)
    try:
        result = verify(read_regular_file(args.package, MAX_PACKAGE_BYTES))
    except OSError:
        return report_error('Falha de leitura do pacote.', 1)
    except ValueError:
        return report_error('Comparação inválida ou incoerente.', 2)
    return write_output(encode(result))


if __name__ == '__main__':
    exit_cli(main())
