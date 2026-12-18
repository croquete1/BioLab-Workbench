"""Conferir lotes explícitos de documentos locais guardados, sem executar tarefas."""
import argparse
import json
from pathlib import Path

from . import (a2_verify, benchmark_evidence, benchmark_suite, hardware_compare_verify, hardware_summary,
               metadata_verify, nvidia_summary, nvidia_telemetry, package_verify,
               queue_summary, queue_verify, report_audit_compare, workspace_notebook, workspace_package)
from .cli_exit import exit_cli, report_error
from .workspace_output import publish
from .local_input import read_regular_file

from .report_audit_contract import (MAX_ITEMS, LIMITS, NATIVE_LIMITS, STATES, LABELS, FLAGS,
                                    validate_report, encode_report, render_text, result_code,
                                    version_for_kinds, decode_report, KINDS, VERSION_LIMITS,
                                    _encode_validated_report,
                                    _render_validated_text, _result_code_validated)

def _json_validator(validator):
    def validate(payload):
        data = json.loads(payload.decode('utf-8'),
                          object_pairs_hook=hardware_summary.unique_object,
                          parse_constant=hardware_summary.reject_constant)
        validator(data)
    return validate


# Cada tipo declarado tem de possuir exatamente um percurso de validação.
# Nenhum tipo novo herda uma validação apenas sintática por omissão.
PAYLOAD_VALIDATORS = {
    **{kind: (lambda payload, kind=kind: metadata_verify.verify(payload, kind))
       for kind in NATIVE_LIMITS},
    'nvidia-telemetry': nvidia_telemetry.decode_report,
    'nvidia-telemetry-comparison': nvidia_telemetry.decode_comparison,
    'a1-zip': lambda payload: package_verify.verify_package(payload, 'demo'),
    'a2-json': a2_verify.verify_json,
    'a2-zip': a2_verify.verify_zip,
    'queue-summary': lambda payload: queue_verify.verify(payload, 'summary'),
    'queue-comparison': lambda payload: queue_verify.verify(payload, 'comparison'),
    'inventory-summary': _json_validator(hardware_summary.validate_summary),
    'nvidia-summary': _json_validator(nvidia_summary.validate_summary),
    'benchmark': _json_validator(benchmark_suite.validate_report),
    'benchmark-evidence': _json_validator(benchmark_evidence.validate_evidence),
    # Inventário v6: validar apenas a projeção consumida pelo resumo.
    'inventory-projection': _json_validator(hardware_summary.validate_inventory),
    'nvidia-inventory': nvidia_summary.decode_projection,
    'queue-snapshot': queue_summary.parse_summary,
    'inventory-comparison': hardware_compare_verify.decode_report,
    'audit-diagnostic': decode_report,
    'workspace-notebook': workspace_notebook.decode_notebook,
    'workspace-zip': lambda payload: package_verify.verify_package(payload, 'workspace'),
    'workspace-fixture': workspace_package.verify_checkout,
    'audit-comparison': report_audit_compare.decode_comparison,
}


def _check_dispatch():
    if (type(LIMITS) is not dict or type(PAYLOAD_VALIDATORS) is not dict
            or LIMITS.keys() != set(KINDS) or LIMITS != VERSION_LIMITS[-1]
            or PAYLOAD_VALIDATORS.keys() != LIMITS.keys()
            or any(type(limit) is not int or limit <= 0 for limit in LIMITS.values())
            or not all(callable(validator) for validator in PAYLOAD_VALIDATORS.values())):
        raise ValueError('Registo de validação de documentos incoerente.')


def validate_payload(kind, payload):
    """Delegar no contrato escolhido explicitamente, sem inferir formatos."""
    _check_dispatch()
    if type(kind) is not str or kind not in LIMITS or type(payload) is not bytes:
        raise ValueError('Tipo de documento não suportado.')
    if len(payload) > LIMITS[kind]:
        raise ValueError('Documento demasiado extenso.')
    PAYLOAD_VALIDATORS[kind](payload)


def audit(items):
    """Conferir até MAX_ITEMS documentos por ordem, sem conservar conteúdos."""
    # Verificar o despacho e a seleção antes de abrir o primeiro ficheiro.
    _check_dispatch()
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


def _output_conflicts_with_input(destination, items):
    """Distinguir caminhos selecionados, mesmo quando ainda não existem.

    Resolver aliases de caminhos numa pasta estável, sem prometer proteção
    contra mudanças concorrentes de diretório ou de ligações simbólicas.
    """
    target = destination.resolve(strict=False)
    return any(Path(path).resolve(strict=False) == target for _, path in items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--item', nargs=2, metavar=('TIPO', 'FICHEIRO'), action='append',
                        required=True, help='repetir até 32 vezes; tipo explícito')
    parser.add_argument('--format', choices=('json', 'text', 'html'), default='json')
    parser.epilog = 'Tipos: ' + ', '.join(LIMITS)
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        report = audit([(kind, Path(path)) for kind, path in args.item])
        if args.format == 'html':
            from .report_audit_view import _render_validated_html
            output = _render_validated_html(report, fresh=True).encode('utf-8')
        elif args.format == 'text':
            output = _render_validated_text(report).encode('utf-8')
        else:
            output = _encode_validated_report(report)
    except (ValueError, TypeError, RecursionError, OverflowError):
        return report_error('Seleção de documentos inválida.', 2)
    # O documento de diagnóstico completo é útil mesmo quando há falhas.
    # Código 0 significa todos coerentes; escrita falhada prevalece (1).
    # Um documento selecionado mas ausente também é uma entrada, não um
    # destino livre. Nunca criar o relatório no lugar dessa entrada.
    if args.output is not None:
        try:
            if _output_conflicts_with_input(args.output, args.item):
                return report_error('O destino coincide com um documento selecionado.', 1)
        except (OSError, RuntimeError, ValueError):
            return report_error('Não foi possível distinguir o destino das entradas.', 1)
    written = publish(output, args.output)
    return written or _result_code_validated(report)


if __name__ == '__main__':
    exit_cli(main())
