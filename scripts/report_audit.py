"""Conferir lotes explícitos de documentos locais guardados, sem executar tarefas."""
import argparse
import json
from pathlib import Path

from . import (a2_verify, benchmark_evidence, benchmark_suite, hardware_summary,
               metadata_verify, nvidia_summary, nvidia_telemetry, package_verify, queue_verify)
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file

from .report_audit_contract import (MAX_ITEMS, LIMITS, NATIVE_LIMITS, STATES, LABELS, FLAGS,
                                    validate_report, encode_report, render_text, result_code,
                                    version_for_kinds)

def validate_payload(kind, payload):
    """Delegar no contrato escolhido explicitamente, sem inferir formatos."""
    if type(kind) is not str or kind not in LIMITS or type(payload) is not bytes:
        raise ValueError('Tipo de documento não suportado.')
    if len(payload) > LIMITS[kind]:
        raise ValueError('Documento demasiado extenso.')
    if kind in NATIVE_LIMITS:
        metadata_verify.verify(payload, kind)
    elif kind == 'nvidia-telemetry':
        nvidia_telemetry.decode_report(payload)
    elif kind == 'nvidia-telemetry-comparison':
        nvidia_telemetry.decode_comparison(payload)
    elif kind == 'a1-zip':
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
            except OSError:
                # A correspondência A1 pode falhar ao ler a licença local.
                state = 'unreadable'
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
    version = version_for_kinds(row['kind'] for row in rows)
    return validate_report({'schema_version': version, 'scope': 'explicit_local_documents',
                            **dict.fromkeys(FLAGS, False), 'requested': len(items),
                            'counts': counts, 'items': rows})




def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--item', nargs=2, metavar=('TIPO', 'FICHEIRO'), action='append',
                        required=True, help='repetir até 32 vezes; tipo explícito')
    parser.add_argument('--format', choices=('json', 'text', 'html'), default='json')
    parser.epilog = 'Tipos: ' + ', '.join(LIMITS)
    args = parser.parse_args()
    try:
        report = audit([(kind, Path(path)) for kind, path in args.item])
        if args.format == 'html':
            from .report_audit_view import render_html
            output = render_html(report, fresh=True).encode('utf-8')
        elif args.format == 'text':
            output = render_text(report).encode('utf-8')
        else:
            output = encode_report(report)
    except (ValueError, TypeError, RecursionError, OverflowError):
        return report_error('Seleção de documentos inválida.', 2)
    # O documento de diagnóstico completo é útil mesmo quando há falhas.
    # Código 0 significa todos coerentes; escrita falhada prevalece (1).
    written = write_output(output)
    return written or result_code(report)


if __name__ == '__main__':
    exit_cli(main())
