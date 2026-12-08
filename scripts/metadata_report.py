"""Consolida metadados declarados num relatório local; não executa tarefas."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

if __package__:
    from .cli_exit import exit_cli, report_error
    from .hardware_summary import MAX_INPUT, reject_constant, summarize, unique_object
    from .metadata_html import render_report
    from .metadata_package import build_package
    from .panel_contract import validate_comparison, validate_references
else:
    from cli_exit import exit_cli, report_error
    from hardware_summary import MAX_INPUT, reject_constant, summarize, unique_object
    from metadata_html import render_report
    from metadata_package import build_package
    from panel_contract import validate_comparison, validate_references

FIELDS = {'schema_version', 'references', 'comparison', 'inventory'}


def build_report(data):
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
    inventory = summarize(data['inventory'])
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


def parse_report(payload, *, output_format='json', inventory_payload=None):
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
        report = build_report(data)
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


def read_inventory(path, limit):
    """Ler apenas o ficheiro regular escolhido pelo operador, nunca um caminho do JSON."""
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('O inventário deve ser um ficheiro regular.')
    with path.open('rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('O inventário deve ser um ficheiro regular.')
        return stream.read(limit + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--format', choices=('json', 'html', 'zip'), default='json',
                        help='formato de saída (por defeito: JSON)')
    parser.add_argument('--inventory', type=Path, metavar='FICHEIRO',
                        help='inventário v6 guardado; stdin contém apenas describe-pair')
    args = parser.parse_args()
    try:
        payload = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(payload) > MAX_INPUT:
            raise ValueError('Relatório demasiado extenso.')
        inventory = (read_inventory(args.inventory, MAX_INPUT - len(payload))
                     if args.inventory is not None else None)
        result = parse_report(payload, output_format=args.format, inventory_payload=inventory)
    except ValueError:
        return report_error('Metadados inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    try:
        sys.stdout.buffer.write(result)
        sys.stdout.buffer.flush()
    except OSError:
        return report_error('Falha de escrita.', 1)
    return 0


if __name__ == '__main__':
    exit_cli(main())
