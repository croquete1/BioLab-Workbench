"""Conferir metadados nativos guardados ou a fixture A1 do checkout local.

Não abre HTML no browser, não extrai membros, não executa adaptadores.
"""
import argparse
import json
from pathlib import Path

from . import demo_package, demo_panel, exchange_summary, panel_contract, package_verify
from .cli_exit import exit_cli, report_error, write_output
from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file
from .package_format import MAX_PACKAGE_BYTES

# Limites do consumidor JSON: suportam a união máxima de dois manifestos
# com identificadores de 64 caracteres e todos os digests declarados.
LIMITS = {
    'references': 128 * 1024,
    'comparison': 256 * 1024,
    'pair': 384 * 1024,
    'adapter': 4096,
    'exchange-summary': exchange_summary.MAX_SUMMARY_INPUT,
    'a1-fixture': MAX_PACKAGE_BYTES,
}
VALIDATORS = {
    'references': panel_contract.validate_references,
    'comparison': panel_contract.validate_comparison,
    'pair': panel_contract.validate_pair_document,
    'adapter': panel_contract.validate_adapter,
    'exchange-summary': exchange_summary.validate_summary,
}


def verify_a1_fixture(payload):
    """Comparação exata com a versão local, não autenticação de um ZIP."""
    members = package_verify.verified_package(payload, 'demo')
    # Confirmar os três membros depois da conferência física integral.
    # A licença local é a única leitura adicional, nunca um caminho do ZIP.
    expected = {
        'LEIA-ME.txt': demo_package.INSTRUCTIONS.encode('utf-8'),
        'LICENSE.txt': demo_package.LICENSE_PATH.read_text(encoding='utf-8').encode('utf-8'),
        'painel.html': demo_panel.render_panel().encode('utf-8'),
    }
    for name, value in expected.items():
        if not members.equals(name, value):
            raise ValueError('Pacote não corresponde à fixture A1 local.')


def verify(payload, kind):
    """Delegar no contrato explícito; não inferir tipo nem devolver conteúdo."""
    try:
        if type(kind) is not str or kind not in LIMITS or type(payload) is not bytes:
            raise ValueError('Tipo de documento não suportado.')
        if len(payload) > LIMITS[kind]:
            raise ValueError('Documento demasiado extenso.')
        if kind == 'a1-fixture':
            verify_a1_fixture(payload)
        else:
            data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                              parse_constant=reject_constant)
            VALIDATORS[kind](data)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Metadados inválidos ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=tuple(LIMITS))
    parser.add_argument('input', type=Path, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        verify(read_regular_file(args.input, LIMITS[args.kind]), args.kind)
    except ValueError:
        return report_error('Metadados inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    if args.kind == 'a1-fixture':
        message = ('Pacote corresponde à demonstração A1 do checkout local; '
                   'origem e autenticidade não verificadas.\n')
    else:
        message = ('Metadados coerentes com o contrato verificado; '
                   'conteúdo, origem, recursos e execução não verificados.\n')
    return write_output(message.encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
