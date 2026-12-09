"""Consolida metadados declarados num relatório local; não executa tarefas."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
    from .hardware_summary import (MAX_INPUT, reject_constant, render_summary, summarize,
                                   unique_object, validate_summary)
    from .local_input import read_bounded, read_regular_file
    from .metadata_html import render_report
    from .metadata_package import build_package
    from .panel_contract import validate_comparison, validate_references
else:
    from cli_exit import exit_cli, report_error, write_output
    from hardware_summary import (MAX_INPUT, reject_constant, render_summary, summarize,
                                   unique_object, validate_summary)
    from local_input import read_bounded, read_regular_file
    from metadata_html import render_report
    from metadata_package import build_package
    from panel_contract import validate_comparison, validate_references

FIELDS = {'schema_version', 'references', 'comparison', 'inventory'}


def build_report(data, *, inventory_kind='inventory'):
    """Confrontar as descrições antes de publicar o relatório completo."""
    if (type(data) is not dict or data.keys() != FIELDS
            or type(data['schema_version']) is not int or data['schema_version'] != 1):
        raise ValueError('Contrato de relatório não suportado.')
    references, comparison = data['references'], data['comparison']
    validate_references(references)
    validate_comparison(comparison)
    # A descrição conserva a ordem original; a comparação usa ordem canónica.
    # Comparar identidades e digests, não a posição nem apenas a contagem.
    declared = {entry['identifier']: entry['sha256']
                for entry in references['references']}
    current = {entry['identifier']: entry['current_sha256']
               for entry in comparison['entries'] if entry['current_sha256'] is not None}
    if declared != current:
        raise ValueError('Descrição não coincide com o manifesto atual.')
    # O operador escolhe a representação de entrada; nunca inferir pelo JSON.
    # Ambas as opções produzem o mesmo texto a partir da projeção validada.
    if inventory_kind == 'inventory':
        inventory = summarize(data['inventory'])
    elif inventory_kind == 'summary':
        inventory = render_summary(validate_summary(data['inventory']))
    else:
        raise ValueError('Tipo de inventário não suportado.')
    # Nunca republicar os campos não consumidos do inventário.
    return {
        'schema_version': 1,
        'references': references,
        'comparison': comparison,
        'inventory_summary': inventory,
        'content_verified': False,
        'review_verified': False,
        'compute_capabilities_verified': False,
    }


def parse_report(payload, *, output_format='json', inventory_payload=None,
                 inventory_kind='inventory'):
    if len(payload) + (len(inventory_payload) if inventory_payload is not None else 0) > MAX_INPUT:
        raise ValueError('Relatório demasiado extenso.')
    try:
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        if inventory_payload is not None:
            # Não substituir silenciosamente inventário presente no envelope.
            if type(data) is not dict or data.keys() != FIELDS - {'inventory'}:
                raise ValueError('Descrição conjunta inválida.')
            data['inventory'] = json.loads(inventory_payload.decode('utf-8'),
                                           object_pairs_hook=unique_object,
                                           parse_constant=reject_constant)
        report = build_report(data, inventory_kind=inventory_kind)
        if output_format == 'html':
            return render_report(report).encode('utf-8')
        if output_format not in ('json', 'zip'):
            raise ValueError('Formato de saída não suportado.')
        json_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True,
                                 separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
        if output_format == 'zip':
            return build_package(json_bytes, render_report(report).encode('utf-8'))
        return json_bytes
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        # Não apresentar texto arbitrário do documento nos diagnósticos.
        raise ValueError('Metadados inválidos ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--format', choices=('json', 'html', 'zip'), default='json',
                        help='formato de saída (por defeito: JSON)')
    parser.add_argument('--input', type=Path, metavar='FICHEIRO',
                        help='envelope ou describe-pair guardado; não consultar stdin')
    parser.add_argument('--inventory', type=Path, metavar='FICHEIRO',
                        help='inventário ou resumo guardado; a entrada contém apenas describe-pair')
    parser.add_argument('--inventory-kind', choices=('inventory', 'summary'), default='inventory',
                        help='tipo do inventário fornecido (por defeito: v6 bruto)')
    args = parser.parse_args()
    try:
        # A opção explícita seleciona o transporte, nunca os dados recebidos.
        payload = (read_regular_file(args.input, MAX_INPUT) if args.input is not None
                   else read_bounded(sys.stdin.buffer, MAX_INPUT))
        if len(payload) > MAX_INPUT:
            raise ValueError('Relatório demasiado extenso.')
        inventory = (read_regular_file(args.inventory, MAX_INPUT - len(payload))
                     if args.inventory is not None else None)
        result = parse_report(payload, output_format=args.format, inventory_payload=inventory,
                              inventory_kind=args.inventory_kind)
    except ValueError:
        return report_error('Metadados inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(result)


if __name__ == '__main__':
    exit_cli(main())
