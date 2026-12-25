"""Diferenças numéricas entre projeções de recursos A2 já verificadas."""
from collections.abc import Iterable
from typing import Literal, TypedDict

if __package__:
    from .hardware_summary import CPU_SOURCE_LABELS, STATUS_LABELS
else:
    from hardware_summary import CPU_SOURCE_LABELS, STATUS_LABELS

Scalar = int | bool | str | None


class Difference(TypedDict):
    previous: Scalar
    current: Scalar
    state: Literal['unknown', 'unchanged', 'changed']
    delta: int | None


METRICS = {
    'cpu_process_logical': ('Processadores lógicos visíveis ao processo', 'threads'),
    'ram_total': ('RAM total', 'bytes'),
    'ram_available': ('RAM disponível reportada pelo sistema', 'bytes'),
    'disk_available': ('Armazenamento disponível na pasta de trabalho', 'bytes'),
}
SOURCES = {
    'vram': ('VRAM total do inventário gráfico', 'graphics_status', 'total_bytes'),
    'nvidia_vram': ('VRAM total da consulta NVIDIA', 'status', 'total_bytes'),
    'telemetry_vram': ('VRAM livre da telemetria NVIDIA', 'status', 'free_bytes'),
}
ATTRIBUTES = {
    'backend_declared': 'Backend declarado',
    'timeout_s_declared': 'Tempo limite declarado (s)',
    'cpu_process_count_source': 'Origem da contagem de CPU',
    'memory_status': 'Estado da RAM',
    'storage_status': 'Estado do armazenamento',
}
SOURCE_METRICS = ('received_records', 'unknown_vram_records')
ROW_FIELDS = ('required', 'observed', 'difference')


def difference(previous: Scalar, current: Scalar) -> Difference:
    if previous is None or current is None:
        state = 'unknown'
    else:
        state = 'unchanged' if previous == current else 'changed'
    return {'previous': previous, 'current': current, 'state': state,
            'delta': current - previous if type(previous) is int and type(current) is int else None}


def section_state(previous: object, current: object) -> str:
    # A omissão de uma projeção não é uma observação de zero recursos ou tarefas.
    if previous is None:
        return 'absent_both' if current is None else 'added'
    if current is None:
        return 'removed'
    return 'unchanged' if previous == current else 'changed'


def metric_fields(previous: dict | None, current: dict | None, keys: Iterable[str]) -> dict[str, Difference]:
    return {key: difference(previous.get(key) if previous is not None else None,
                            current.get(key) if current is not None else None)
            for key in keys}


def _buckets(source: dict | None, size_key: str) -> dict[int, dict] | None:
    if source is None or source['received_records'] is None:
        return None
    return {row[size_key]: row for row in source['distribution']}


def _count(buckets: dict | None, size: int) -> int | None:
    # Zero é a multiplicidade entre os valores conhecidos, inclusive em leituras parciais.
    if buckets is None:
        return None
    return buckets[size]['record_count'] if size in buckets else 0


def _vram(previous: dict | None, current: dict | None, status_key: str, size_key: str) -> dict:
    left, right = _buckets(previous, size_key), _buckets(current, size_key)
    rows = []
    for size in sorted((left or {}).keys() | (right or {}).keys()):
        before = left.get(size) if left is not None else None
        after = right.get(size) if right is not None else None
        rows.append({
            size_key: size,
            'record_count': difference(_count(left, size), _count(right, size)),
            # Sem observação desse tamanho ou sem pedido de GPU não existe diferença calculável.
            'difference': difference(before['difference'] if before is not None else None,
                                     after['difference'] if after is not None else None),
        })
    return {
        'state': section_state(previous, current),
        **metric_fields(previous, current, (status_key, *SOURCE_METRICS)),
        'distribution': rows,
    }


def compare_resources(previous: dict | None, current: dict | None) -> dict:
    """Manter as fontes separadas e as unidades do contrato verificado por a2_verify."""
    left, right = previous or {}, current or {}
    old_values, new_values = left.get('values', {}), right.get('values', {})
    return {
        'schema_version': 1,
        'scope': 'declared_resource_projections',
        'previous_version': left.get('schema_version'),
        'current_version': right.get('schema_version'),
        **metric_fields(left, right, ATTRIBUTES),
        'values': {
            key: {'unit': unit,
                  **metric_fields(old_values.get(key), new_values.get(key), ROW_FIELDS)}
            for key, (_, unit) in METRICS.items()
        },
        'vram_request': metric_fields(left.get('vram'), right.get('vram'), ('requested', 'required_bytes')),
        'sources': {
            key: _vram(left.get(key), right.get(key), status, size)
            for key, (_, status, size) in SOURCES.items()
        },
        'same_storage_verified': False,
        'device_identity_verified': False,
        'current_availability_verified': False,
        'backend_verified': False,
        'resources_reserved': False,
        'execution_authorized': False,
    }


def _show(value: Scalar) -> str:
    if value is None:
        return 'desconhecido'
    if type(value) is bool:
        return 'sim' if value else 'não'
    if isinstance(value, str):
        if value in STATUS_LABELS:
            return STATUS_LABELS[value]
        if value in CPU_SOURCE_LABELS:
            return CPU_SOURCE_LABELS[value]
        return value.upper()  # Backend limitado pelo contrato do descritor.
    return str(value)


def _pair(change: Difference) -> str:
    delta = change['delta']
    suffix = f' (variação {delta:+d})' if delta is not None else ''
    return f"{_show(change['previous'])} → {_show(change['current'])}{suffix}"


def render_changes(changes: dict) -> list[str]:
    lines = ['Recursos declarados, do relatório anterior para o atual',
             'A diferença corresponde ao valor observado menos o pedido.']
    for version, label in (('previous_version', 'anterior'), ('current_version', 'atual')):
        if changes[version] is None:
            lines.append(f'O relatório {label} não inclui a comparação de recursos.')
    if changes['previous_version'] is None and changes['current_version'] is None:
        return lines
    for key, label in ATTRIBUTES.items():
        lines.append(f'  {label}  {_pair(changes[key])}')
    for key, (label, unit) in METRICS.items():
        row = changes['values'][key]
        lines.extend([f'  {label} ({unit})',
                      f"    Pedido  {_pair(row['required'])}",
                      f"    Observado  {_pair(row['observed'])}",
                      f"    Diferença  {_pair(row['difference'])}"])
    request = changes['vram_request']
    lines.extend([f"  Pedido de VRAM  {_pair(request['requested'])}",
                  f"  VRAM pedida (bytes)  {_pair(request['required_bytes'])}"])
    for key, (label, status, size) in SOURCES.items():
        source = changes['sources'][key]
        if source['state'] == 'absent_both':
            continue
        lines.append(f'  {label}  {_pair(source[status])}')
        lines.append(f"    Registos recebidos  {_pair(source['received_records'])}")
        lines.append(f"    Registos com valor desconhecido  {_pair(source['unknown_vram_records'])}")
        for row in source['distribution']:
            lines.append(f"    {row[size]} bytes, registos  {_pair(row['record_count'])}")
            lines.append(f"      Diferença face ao pedido (bytes)  {_pair(row['difference'])}")
    lines.extend(['A afinidade e a RAM do sistema podem exceder as quotas do grupo do processo.',
                  'As distribuições contam apenas os valores conhecidos de cada fonte.',
                  'Não identificam dispositivos nem garantem disponibilidade atual.',
                  'Os valores não reservam recursos nem demonstram compatibilidade.'])
    return lines
