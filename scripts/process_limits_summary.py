"""Projeção de limites guardados. Não abre grupos, processos, dispositivos ou ficheiros."""
from __future__ import annotations

if __package__:
    from .hardware_summary import STATUS_LABELS, number, validate_inventory, validate_summary
else:
    from hardware_summary import STATUS_LABELS, number, validate_inventory, validate_summary

GUARDS = ('parent_limits_verified', 'effective_capacity_verified', 'resources_reserved', 'execution_authorized')
GROUPS = {'Linux': 'cgroup_v2_current', 'Windows': 'windows_job_current'}
STATUSES = {**STATUS_LABELS, 'no_job': 'sem Job Object associado'}
LINUX_FIELDS = {'cpu_quota_us', 'cpu_period_us', 'memory_max_bytes', 'pids_max'}
WINDOWS_FIELDS = {'cpu_mode', 'cpu_rate_per_10000', 'process_memory_bytes', 'job_memory_bytes',
                  'active_process_limit'}


def _linux(values: dict, status: str) -> None:
    if values.keys() != LINUX_FIELDS:
        raise ValueError('campos de cgroup inválidos')
    for key in ('cpu_quota_us', 'memory_max_bytes', 'pids_max'):
        if values[key] != 'max':
            number(values[key], positive=key == 'cpu_quota_us')
    period = number(values['cpu_period_us'], positive=True)
    if (period is None) != (values['cpu_quota_us'] is None):
        raise ValueError('quota incompleta')
    if all(value is None for value in values.values()) or (None in values.values()) != (status == 'partial'):
        raise ValueError('estado de cgroup incoerente')


def _windows(values: dict, status: str) -> None:
    if values.keys() != WINDOWS_FIELDS:
        raise ValueError('campos de Job Object inválidos')
    number(values['process_memory_bytes'])
    number(values['job_memory_bytes'])
    active = number(values['active_process_limit'])
    if active is not None and active > 0xFFFFFFFF:
        raise ValueError('limite de processos inválido')
    mode = values['cpu_mode']
    rate = number(values['cpu_rate_per_10000'], positive=True)
    if (mode not in ('hard_cap', 'disabled', 'other') or (mode == 'other') != (status == 'partial')
            or (mode == 'hard_cap') != (rate is not None) or rate is not None and rate > 10_000):
        raise ValueError('taxa de CPU incoerente')


def validate_limits(info: dict) -> None:
    if (type(info) is not dict or info.keys() != {'source', 'status', 'values'}
            or info['source'] not in (None, *GROUPS.values())
            or type(info['status']) is not str or info['status'] not in STATUSES):
        raise ValueError('origem de limites inválida')
    source, status, values = info['source'], info['status'], info['values']
    if status in ('observed', 'partial'):
        if type(values) is not dict or source is None:
            raise ValueError('limites em falta')
        (_linux if source == GROUPS['Linux'] else _windows)(values, status)
    elif (values is not None or status == 'no_job' and source != GROUPS['Windows']
          or source is None and status != 'unsupported'):
        raise ValueError('estado de limites incoerente')


def _validate_envelope(data: dict, scope: str, field: str) -> None:
    if (type(data) is not dict or data.keys() != {'schema_version', 'scope', field, 'limits', *GUARDS}
            or type(data['schema_version']) is not int or data['schema_version'] != 1
            or data['scope'] != scope or any(data[key] is not False for key in GUARDS)):
        raise ValueError('observação de grupo inválida')
    validate_limits(data['limits'])


def copy_limits(info: dict) -> dict:
    """Copiar os dois níveis mutáveis de limites já validados."""
    values = info['values']
    return dict(info, values=None if values is None else values.copy())


def _projection(inventory: dict, info: dict) -> dict:
    return dict(schema_version=1, scope='declared_process_summary', inventory_summary=inventory,
                limits=copy_limits(info), **{key: False for key in GUARDS})


def project(data: dict) -> dict:
    _validate_envelope(data, 'local_process_observation', 'inventory')
    inventory = validate_inventory(data['inventory'])
    system = data['inventory']['os']
    if type(system) is not str or data['limits']['source'] != GROUPS.get(system):
        raise ValueError('origem de limites inválida')
    return _projection(inventory, data['limits'])


def validate_projection(data: dict) -> dict:
    """Um resumo v1 não inclui o nome do SO. A origem do limite continua declarativa."""
    _validate_envelope(data, 'declared_process_summary', 'inventory_summary')
    return _projection(validate_summary(data['inventory_summary']), data['limits'])


def _ceiling(value: int | str | None, unit: str = '') -> str:
    if value is None:
        return 'sem valor reportado'
    if value == 'max':
        return 'sem teto neste grupo'
    return f'{value}{unit}'


LIMITATIONS = ('Os limites superiores da hierarquia e a capacidade efetiva ficam por verificar.',
               'Os valores não reservam recursos nem autorizam execução.')


def value_rows(info: dict) -> list[str]:
    values = info['values']
    rows = [f"Estado  {STATUSES[info['status']]}"]
    if info['source'] == 'cgroup_v2_current' and values is not None:
        cpu = _ceiling(values['cpu_quota_us'], ' µs')
        if type(values['cpu_quota_us']) is int:
            cpu += f" por período de {values['cpu_period_us']} µs"
        rows += [f'Quota CPU do cgroup v2  {cpu}',
                 f"Memória do grupo  {_ceiling(values['memory_max_bytes'], ' bytes')}",
                 f"Tarefas do grupo  {_ceiling(values['pids_max'])}"]
    if info['source'] == 'windows_job_current' and values is not None:
        rate = values['cpu_rate_per_10000']
        cpu = ('outro modo de controlo' if values['cpu_mode'] == 'other' else 'controlo desativado')
        if rate is not None:
            cpu = f'{rate // 100},{rate % 100:02d}%'
        rows += [f'Teto CPU do Job Object  {cpu}',
                 f"Memória do processo  {_ceiling(values['process_memory_bytes'], ' bytes')}",
                 f"Memória do grupo  {_ceiling(values['job_memory_bytes'], ' bytes')}",
                 f"Processos ativos  {_ceiling(values['active_process_limit'])}"]
    return rows


def render(info: dict) -> str:
    rows = ['', 'Limites declarados do grupo do processo', *value_rows(info), *LIMITATIONS]
    return '\n'.join(rows) + '\n'
