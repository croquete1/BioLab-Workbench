"""Leitura declarativa A2 de limites do grupo, sem atribuir capacidade ao processo."""
from __future__ import annotations

from copy import deepcopy
from math import gcd
from typing import TypedDict

if __package__:
    from . import hardware_summary as hardware
    from . import process_limits_summary as limits
else:
    import hardware_summary as hardware
    import process_limits_summary as limits


class Ratio(TypedDict):
    numerator: int
    denominator: int


KINDS = ('process', 'process-summary')
INVENTORY_KINDS = ('inventory', 'summary', *KINDS)
LINUX, WINDOWS = limits.GROUPS['Linux'], limits.GROUPS['Windows']
LABELS = {LINUX: 'cgroup v2 em Linux', WINDOWS: 'Job Object em Windows', None: 'origem não suportada'}
MEMORY_FIELDS = {LINUX: ('memory_max_bytes',), WINDOWS: ('process_memory_bytes', 'job_memory_bytes')}
METRICS = {
    'memory_max_bytes': 'Memória do cgroup (bytes)',
    'job_memory_bytes': 'Memória do Job Object (bytes)',
    'process_memory_bytes': 'Memória por processo (bytes)',
    'pids_max': 'Tarefas do cgroup',
    'active_process_limit': 'Processos ativos do Job Object',
    'cpu_rate_per_10000': 'Taxa de CPU do Job Object (por 10 000)',
}


def read_inventory(data: dict, kind: str) -> tuple[dict, dict | None]:
    """Conservar inventário e limites do mesmo documento, sem inferir a representação."""
    if kind == 'inventory':
        return hardware.validate_inventory(data), None
    if kind == 'summary':
        return hardware.validate_summary(data), None
    if kind not in KINDS:
        raise ValueError('Tipo de inventário inválido.')
    result = limits.project(data) if kind == 'process' else limits.validate_projection(data)
    return result['inventory_summary'], result['limits']


def _ratio(numerator: int, denominator: int) -> Ratio:
    divisor = gcd(numerator, denominator)
    return Ratio(numerator=numerator // divisor, denominator=denominator // divisor)


def _average(values: dict) -> Ratio | None:
    quota = values.get('cpu_quota_us')
    return _ratio(quota, values['cpu_period_us']) if type(quota) is int else None


def _difference(left: object, right: object) -> int | None:
    return left - right if type(left) is int and type(right) is int else None


def build(info: dict, resources: dict | None) -> dict:
    """Usar a RAM do descritor já conferido. Um teto não representa memória livre."""
    limits.validate_limits(info)
    return _build_validated(info, resources)


def _build_validated(info: dict, resources: dict | None) -> dict:
    # A matriz entrega comparações independentes. Não partilhar dicionários com a origem ou entre linhas.
    snapshot = dict(info, values=None if info['values'] is None else dict(info['values']))
    values = info['values'] or {}
    memory = None
    if resources is not None:
        required = resources['values']['ram_total']['required']
        differences = {key: _difference(values.get(key), required)
                       for key in MEMORY_FIELDS.get(info['source'], ())}
        memory = {'required_bytes': required, 'ceiling_minus_required_bytes': differences}
    return {'schema_version': 1, 'scope': 'declared_process_limits', 'limits': snapshot,
            'cpu_quota_per_period': _average(values), 'memory_comparison': memory,
            **{name: False for name in limits.GUARDS}}


def _change(previous: Ratio | None, current: Ratio | None) -> Ratio | None:
    if previous is None or current is None:
        return None
    a, b = previous['denominator'], current['denominator']
    return _ratio(current['numerator'] * a - previous['numerator'] * b, a * b)


def _deltas(left: dict, right: dict, keys: tuple[str, ...]) -> dict[str, int | None]:
    return {key: _difference(right.get(key), left.get(key)) for key in keys}


def _deltas_for_group(previous: dict | None, current: dict | None) -> dict | None:
    if previous is None or current is None:
        return None
    old, new = previous['limits'], current['limits']
    source = old['source']
    if (source is None or source != new['source'] or old['values'] is None or new['values'] is None):
        return None
    keys = MEMORY_FIELDS[source]
    extra = ('pids_max',) if source == LINUX else ('active_process_limit', 'cpu_rate_per_10000')
    # Não subtrair tempos de CPU com períodos diferentes nem combinar tarefas e processos.
    ceilings = _deltas(old['values'], new['values'], keys + extra)
    quota = _change(previous['cpu_quota_per_period'], current['cpu_quota_per_period'])
    before, after = previous['memory_comparison'], current['memory_comparison']
    memory = None
    if before is not None and after is not None:
        memory = _deltas(before['ceiling_minus_required_bytes'], after['ceiling_minus_required_bytes'], keys)
    return {'ceilings': ceilings, 'cpu_quota_per_period': quota, 'ceiling_minus_required_bytes': memory}


def compare(previous: dict | None, current: dict | None) -> dict:
    """Recebe duas secções já recalculadas pelo verificador A2."""
    # Cada lado é uma fotografia própria, inclusive ao comparar a mesma
    # observação consigo mesma; as diferenças devem conservar essa leitura.
    old, new = deepcopy(previous), deepcopy(current)
    return {'schema_version': 1, 'scope': 'declared_process_limit_changes',
            'previous': old, 'current': new, 'delta': _deltas_for_group(old, new),
            'same_group_verified': False, **{name: False for name in limits.GUARDS}}


def _fraction(ratio: Ratio) -> str:
    top, bottom = ratio['numerator'], ratio['denominator']
    return str(top) if bottom == 1 else f'{top}/{bottom}'


def _rows(data: dict) -> list[str]:
    info = data['limits']
    rows = [LABELS[info['source']], *limits.value_rows(info)]
    ratio = data['cpu_quota_per_period']
    if ratio is not None:
        rows.append(f'Orçamento médio de CPU por período  {_fraction(ratio)} CPU')
    memory = data['memory_comparison']
    if memory is not None:
        rows.append(f"Memória pedida pelo descritor  {memory['required_bytes']} bytes")
        # A ordenação das chaves do JSON canónico não deve alterar o HTML do ZIP.
        for key in MEMORY_FIELDS.get(info['source'], ()):
            delta = memory['ceiling_minus_required_bytes'][key]
            value = 'sem comparação numérica' if delta is None else f'{delta:+d}'
            rows.append(f'{METRICS[key]} — teto menos pedido  {value}')
    return rows


_WARNINGS = ('Os tetos do grupo não medem a memória livre nem o número de núcleos disponíveis.',
             *limits.LIMITATIONS)


def render(data: dict) -> str:
    return '\n'.join([*_rows(data), *_WARNINGS])


def render_changes(changes: dict) -> list[str]:
    rows = []
    for key, label in (('previous', 'Anterior'), ('current', 'Atual')):
        section = changes[key]
        rows.append(f'  {label} — limites do processo' if section else f'  {label} — sem observação')
        if section:
            rows.extend('    ' + line for line in _rows(section))
    delta = changes['delta']
    if delta is None:
        rows.append('  Sem duas observações com valores da mesma origem.')
    else:
        for key, label in METRICS.items():
            change = delta['ceilings'].get(key)
            if change is not None:
                rows.append(f'  Variação — {label}  {change:+d}')
            memory = (delta['ceiling_minus_required_bytes'] or {}).get(key)
            if memory is not None:
                rows.append(f'  Variação — {label} — teto menos pedido  {memory:+d}')
        if delta['cpu_quota_per_period'] is not None:
            rows.append('  Variação do orçamento médio de CPU  ' + _fraction(delta['cpu_quota_per_period']))
    rows.extend('  ' + line for line in ('A identidade do grupo não foi verificada.', *_WARNINGS))
    return rows
