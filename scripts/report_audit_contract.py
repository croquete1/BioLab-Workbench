"""Contrato comum ao produtor e aos consumidores de diagnósticos offline."""
import json

from . import (benchmark_evidence, benchmark_suite, hardware_compare_verify, hardware_summary, metadata_verify,
               nvidia_telemetry, queue_summary, queue_verify, workspace_notebook)
from .hardware_summary import reject_constant, unique_object
from .package_format import MAX_PACKAGE_BYTES
from .panel_contract import count, fields, require

MAX_ITEMS = 32
MAX_INPUT = 16_384
MAX_AUDIT_COMPARISON = 32768
V1_LIMITS = {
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
NATIVE_LIMITS = dict(metadata_verify.LIMITS)
V2_LIMITS = {**V1_LIMITS, **NATIVE_LIMITS}
TELEMETRY_LIMITS = {'nvidia-telemetry': nvidia_telemetry.MAX_OUTPUT,
                    'nvidia-telemetry-comparison': nvidia_telemetry.MAX_COMPARISON}
V3_LIMITS = {**V2_LIMITS, **TELEMETRY_LIMITS}
SOURCE_LIMITS = {
    'inventory-projection': hardware_summary.MAX_INPUT,
    'nvidia-inventory': hardware_summary.NVIDIA_MAX_INPUT,
    'queue-snapshot': queue_summary.MAX_QUEUE_INPUT,
}
V4_LIMITS = {**V3_LIMITS, **SOURCE_LIMITS}
COMPARISON_LIMITS = {'inventory-comparison': hardware_compare_verify.MAX_INPUT}
V5_LIMITS = {**V4_LIMITS, **COMPARISON_LIMITS}
DIAGNOSTIC_LIMITS = {'audit-diagnostic': MAX_INPUT}
V6_LIMITS = {**V5_LIMITS, **DIAGNOSTIC_LIMITS}
WORKSPACE_LIMITS = {'workspace-notebook': workspace_notebook.MAX_NOTEBOOK,
                    'workspace-zip': MAX_PACKAGE_BYTES,
                    'workspace-fixture': MAX_PACKAGE_BYTES}
V7_LIMITS = {**V6_LIMITS, **WORKSPACE_LIMITS}
AUDIT_COMPARISON_LIMITS = {'audit-comparison': MAX_AUDIT_COMPARISON}
LIMITS = {**V7_LIMITS, **AUDIT_COMPARISON_LIMITS}
VERSION_LIMITS = (V1_LIMITS, V2_LIMITS, V3_LIMITS, V4_LIMITS, V5_LIMITS, V6_LIMITS,
                  V7_LIMITS, LIMITS)
STATES = ('coherent', 'invalid', 'unreadable')
LABELS = {'coherent': 'coerente', 'invalid': 'inválido ou incoerente',
          'unreadable': 'falha de leitura'}


FLAGS = ('authenticity_verified', 'scientific_content_verified',
         'device_identity_verified', 'chronology_verified', 'execution_authorized')
KINDS = tuple(LIMITS)


def version_for_kinds(kinds):
    version = 1
    for kind in kinds:
        if kind in AUDIT_COMPARISON_LIMITS:
            return 8
        if kind in WORKSPACE_LIMITS:
            version = max(version, 7)
        elif kind in DIAGNOSTIC_LIMITS:
            version = max(version, 6)
        elif kind in COMPARISON_LIMITS:
            version = max(version, 5)
        elif kind in SOURCE_LIMITS:
            version = max(version, 4)
        elif kind in TELEMETRY_LIMITS:
            version = max(version, 3)
        elif kind in NATIVE_LIMITS:
            version = max(version, 2)
    return version


def validate_report(data):
    """Contrato fechado; validar posições e derivar as contagens da tabela."""
    fields(data, {'schema_version', 'scope', 'requested', 'counts', 'items', *FLAGS})
    version = data['schema_version']
    require(type(version) is int and 1 <= version <= len(VERSION_LIMITS))
    allowed = VERSION_LIMITS[version - 1]
    require(data['scope'] == 'explicit_local_documents')
    for flag in FLAGS:
        require(data[flag] is False)
    count(data['requested'], MAX_ITEMS)
    require(data['requested'] >= 1)
    counts, items = data['counts'], data['items']
    fields(counts, set(STATES))
    for value in counts.values():
        count(value, MAX_ITEMS)
    require(type(items) is list and len(items) == data['requested'])
    derived = dict.fromkeys(STATES, 0)
    for position, row in enumerate(items, 1):
        fields(row, {'position', 'kind', 'state'})
        require(type(row['position']) is int and row['position'] == position)
        require(type(row['kind']) is str and row['kind'] in allowed)
        require(type(row['state']) is str and row['state'] in STATES)
        derived[row['state']] += 1
    require(derived == counts)
    # Seleções antigas conservam exatamente a sua versão, mesmo com falhas.
    require(version == version_for_kinds(row['kind'] for row in items))
    return data


def decode_report(payload):
    if len(payload) > MAX_INPUT:
        raise ValueError('Diagnóstico demasiado extenso.')
    data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)
    return validate_report(data)


def counts_by_kind(data):
    return _counts_by_kind_validated(validate_report(data))


def _counts_by_kind_validated(data):
    groups = {kind: dict.fromkeys(STATES, 0) for kind in KINDS}
    for row in data['items']:
        groups[row['kind']][row['state']] += 1
    return {kind: counts for kind, counts in groups.items() if sum(counts.values())}


def result_code(report):
    """Dados inválidos prevalecem sobre falhas de transporte no lote."""
    return _result_code_validated(validate_report(report))


def _result_code_validated(report):
    if report['counts']['invalid']:
        return 2
    if report['counts']['unreadable']:
        return 1
    return 0


def render_text(report):
    return _render_validated_text(validate_report(report))


def _render_validated_text(report):
    counts = report['counts']
    lines = ['Conferência local de documentos — BioLab Workbench',
             f"Documentos: {report['requested']}; coerentes: {counts['coherent']}; "
             f"inválidos: {counts['invalid']}; falhas de leitura: {counts['unreadable']}.",
             '']
    for row in report['items']:
        lines.append(f"{row['position']}. {row['kind']}: {LABELS[row['state']]}")
    if any(row['kind'] == 'inventory-projection' for row in report['items']):
        lines.extend(('', 'Inventário v6: só são conferidos os campos consumidos pelo resumo.'))
    if any(row['kind'] == 'audit-diagnostic' for row in report['items']):
        lines.extend(('', 'Diagnóstico guardado: só se confere a estrutura declarada; '
                          'os originais não são relidos nem as falhas internas reclassificadas.'))
    if any(row['kind'] in WORKSPACE_LIMITS for row in report['items']):
        lines.extend(('', 'Caderno: formato apenas; ZIP: integridade interna; '
                          'fixture: correspondência com checkout local, não autenticidade.'))
    if any(row['kind'] in AUDIT_COMPARISON_LIMITS for row in report['items']):
        lines.extend(('', 'Comparação de diagnósticos: só se conferem marginais e conservação; '
                          'não se identificam documentos nem se relêem originais.'))
    lines.extend(('', 'A posição corresponde à ordem fornecida pelo operador.',
                  'Coerência com o contrato não prova autenticidade, conteúdo científico,',
                  'identidade de dispositivos ou cronologia. Não autoriza execução.'))
    return '\n'.join(lines) + '\n'



def encode_report(data):
    return _encode_validated_report(validate_report(data))


def _encode_validated_report(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
