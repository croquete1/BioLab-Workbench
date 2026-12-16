"""Conferir lotes explícitos de documentos locais guardados, sem executar tarefas."""
import argparse
import json
from pathlib import Path

from . import (a2_verify, benchmark_evidence, benchmark_suite, hardware_summary,
               nvidia_summary, package_verify, queue_verify)
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .package_format import MAX_PACKAGE_BYTES

MAX_ITEMS = 32
LIMITS = {
    'a1-zip': MAX_PACKAGE_BYTES,
    'a2-json': MAX_PACKAGE_BYTES,
    'a2-zip': MAX_PACKAGE_BYTES,
    'queue-summary': queue_verify.MAX_INPUT,
    'queue-comparison': queue_verify.MAX_INPUT,
    'inventory-summary': hardware_summary.MAX_INPUT,
    'nvidia-summary': hardware_summary.NVIDIA_MAX_INPUT,
    'benchmark': benchmark_suite.MAX_REPORT,
    'benchmark-evidence': benchmark_evidence.MAX_EVIDENCE,
}
STATES = ('coherent', 'invalid', 'unreadable')
LABELS = {'coherent': 'coerente', 'invalid': 'inválido ou incoerente',
          'unreadable': 'falha de leitura'}


def validate_payload(kind, payload):
    """Delegar no contrato escolhido explicitamente, sem inferir formatos."""
    if type(kind) is not str or kind not in LIMITS or type(payload) is not bytes:
        raise ValueError('Tipo de documento não suportado.')
    if len(payload) > LIMITS[kind]:
        raise ValueError('Documento demasiado extenso.')
    if kind == 'a1-zip':
        package_verify.verify_package(payload, 'demo')
    elif kind == 'a2-json':
        a2_verify.verify_json(payload)
    elif kind == 'a2-zip':
        a2_verify.verify_zip(payload)
    elif kind in ('queue-summary', 'queue-comparison'):
        queue_verify.verify(payload, kind.removeprefix('queue-'))
    else:
        data = json.loads(payload.decode('utf-8'),
                          object_pairs_hook=hardware_summary.unique_object,
                          parse_constant=hardware_summary.reject_constant)
        if kind == 'inventory-summary':
            hardware_summary.validate_summary(data)
        elif kind == 'nvidia-summary':
            nvidia_summary.validate_summary(data)
        elif kind == 'benchmark':
            benchmark_suite.validate_report(data)
        elif kind == 'benchmark-evidence':
            benchmark_evidence.validate_evidence(data)


def audit(items):
    """Conferir até MAX_ITEMS documentos por ordem, sem conservar conteúdos."""
    # Verificar a seleção toda antes de abrir o primeiro ficheiro.
    if type(items) not in (list, tuple) or not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError('Número de documentos fora dos limites.')
    for item in items:
        if (type(item) not in (list, tuple) or len(item) != 2
                or type(item[0]) is not str or item[0] not in LIMITS
                or not isinstance(item[1], Path)):
            raise ValueError('Seleção de documentos inválida.')

    counts = dict.fromkeys(STATES, 0)
    rows = []
    for index, (kind, path) in enumerate(items, 1):
        try:
            payload = read_regular_file(path, LIMITS[kind])
        except OSError:
            state = 'unreadable'
        except ValueError:
            state = 'invalid'
        else:
            try:
                validate_payload(kind, payload)
            except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
                state = 'invalid'
            else:
                state = 'coherent'
            finally:
                # A validação não devolve modelos; não acumular bytes nem
                # tracebacks que referenciem documentos anteriores.
                del payload
        counts[state] += 1
        rows.append({'position': index, 'kind': kind, 'state': state})
    return {'schema_version': 1, 'scope': 'explicit_local_documents',
            'authenticity_verified': False, 'scientific_content_verified': False,
            'device_identity_verified': False, 'chronology_verified': False,
            'execution_authorized': False, 'requested': len(items),
            'counts': counts, 'items': rows}


def result_code(report):
    """Dados inválidos prevalecem sobre falhas de transporte no lote."""
    if report['counts']['invalid']:
        return 2
    if report['counts']['unreadable']:
        return 1
    return 0


def render_text(report):
    counts = report['counts']
    lines = ['Conferência local de documentos — BioLab Workbench',
             f"Documentos: {report['requested']}; coerentes: {counts['coherent']}; "
             f"inválidos: {counts['invalid']}; falhas de leitura: {counts['unreadable']}.",
             '']
    for row in report['items']:
        lines.append(f"{row['position']}. {row['kind']}: {LABELS[row['state']]}")
    lines.extend(('', 'A posição corresponde à ordem fornecida pelo operador.',
                  'Coerência com o contrato não prova autenticidade, conteúdo científico,',
                  'identidade de dispositivos ou cronologia. Não autoriza execução.'))
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--item', nargs=2, metavar=('TIPO', 'FICHEIRO'), action='append',
                        required=True, help='repetir até 32 vezes; tipo explícito')
    parser.add_argument('--format', choices=('json', 'text'), default='json')
    parser.epilog = 'Tipos: ' + ', '.join(LIMITS)
    args = parser.parse_args()
    try:
        report = audit([(kind, Path(path)) for kind, path in args.item])
        output = (render_text(report) if args.format == 'text' else
                  json.dumps(report, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    except (ValueError, TypeError, RecursionError, OverflowError):
        return report_error('Seleção de documentos inválida.', 2)
    # O documento de diagnóstico completo é útil mesmo quando há falhas.
    # Código 0 significa todos coerentes; escrita falhada prevalece (1).
    written = write_output(output)
    return written or result_code(report)


if __name__ == '__main__':
    exit_cli(main())
