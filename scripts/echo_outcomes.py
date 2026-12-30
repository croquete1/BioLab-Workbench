"""Conferir resultados declarados do eco limitado da fila transitória v2."""
from pathlib import Path

from . import adapter_resources as resources
from .a2_process_limits import METRICS
from .exchange_summary import ATTEMPT_FLAGS, MAX_PAIRS, MAX_PAYLOAD_BYTES, attempt_identity
from .local_input import read_regular_file
from .panel_contract import count, fields, require, validate_adapter
from .queue_summary import MAX_JOBS

DESCRIPTOR = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures' / 'adapter-bounded-v1.tsv'
PROFILE_LIMIT = 4096
NANOSECONDS = 1_000_000_000
CANCELLED = 25
AFTER_LOSS = 'observed_after_loss'
SOURCES = {
    'saved_pairs': 'Pares guardados. Saída do supervisor, duração e captura por confirmar.',
    'observed_delivery': 'Observações declaradas pelo supervisor da entrega. O intervalo termina antes da publicação.',
    AFTER_LOSS: 'Perda da abertura após continuar. Só a interrupção observada é descrita. Sem captura ou reenvio.',
}
OUTCOME_FIELDS = {'job_id', 'attempt', 'request_id', 'state', 'reply', 'request_payload_bytes',
                  'response_payload_bytes', 'supervisor_exit', 'observation_ns', 'captured_bytes'}
REPLIES = {'ok': 'eco', 'rejected': 'recusa', 'invalid': 'resposta inválida',
           'not_expected': 'sem resposta prevista'}
DIRECT_STATES = {'succeeded': 'concluída', 'failed': 'falhou', 'cancelled': 'cancelada'}
STATES = {**DIRECT_STATES, 'interrupted': 'interrompida'}
MARGIN_LABELS = {**resources.RESOURCE_LABELS, **METRICS,
                 'process_memory_ceiling': 'Teto de memória do processo ou grupo'}


def _check_profile(descriptor: dict) -> None:
    """Usar a mesma referência local que o núcleo inclui na compilação."""
    validate_adapter(descriptor)
    required = descriptor['requirements']
    entries = [(key, descriptor[key]) for key in ('adapter_id', 'adapter_version', 'backend')]
    entries.extend((key, required[key]) for key in
                   ('cpu_threads', 'memory_mib', 'vram_mib', 'disk_mib', 'timeout_s'))
    entries.extend((key, descriptor[key]) for key in ('network', 'artifact_sha256'))
    declared = ''.join(f'{key}\t{value}\n' for key, value in entries).encode('ascii')
    reference = read_regular_file(DESCRIPTOR, PROFILE_LIMIT)
    require(len(reference) <= PROFILE_LIMIT and reference.replace(b'\r\n', b'\n') == declared)


def _expected(value: object, expected: int | None) -> None:
    if expected is None:
        require(value is None)
    else:
        require(type(value) is int and value == expected)


def _check_observation(row: dict, shared: bool, source: str, timeout_ns: int) -> None:
    observed = source != 'saved_pairs'
    status, state = row['reply'], row['state']
    require(type(status) is str and status in REPLIES)
    require(type(state) is str and state in STATES)
    _expected(row['request_payload_bytes'], MAX_PAYLOAD_BYTES)
    payload = {'ok': MAX_PAYLOAD_BYTES, 'rejected': 0, 'invalid': None, 'not_expected': None}
    _expected(row['response_payload_bytes'], payload[status])
    recheck = row.get('tree_recheck_ns')
    if observed:
        count(row['observation_ns'], timeout_ns - 1)
        _expected(row['supervisor_exit'], CANCELLED if status == 'not_expected' else 0)
        _expected(row['captured_bytes'], MAX_PAYLOAD_BYTES if state == 'succeeded' else None)
        if recheck is not None:
            count(recheck, timeout_ns - 1)
            require(recheck >= row['observation_ns'])
        if source == AFTER_LOSS:
            require(status == 'ok' and state == 'interrupted')
            return
        if recheck is not None:
            require(state == ('cancelled' if status == 'not_expected' else 'interrupted'))
            return
    else:
        for name in ('observation_ns', 'supervisor_exit', 'captured_bytes'):
            require(row[name] is None)
    if status == 'ok':
        require(state == 'succeeded' or (not shared and state == 'failed'))
    elif status == 'rejected':
        require(state == 'failed')
    else:
        require(observed and state == ('failed' if status == 'invalid' else 'cancelled'))


def validate(data: dict) -> None:
    fields(data, {'schema_version', 'scope', 'source', 'shared', 'descriptor', 'count',
                  'outcomes', *ATTEMPT_FLAGS})
    version = data['schema_version']
    require(type(version) is int and version in (1, 2))
    require(data['scope'] == 'declared_echo_outcomes')
    source = data['source']
    require(type(source) is str and source in SOURCES)
    observed = source != 'saved_pairs'
    require(type(data['shared']) is bool and (not observed or data['shared']))
    require(version == 1 or observed)
    require(all(data[flag] is False for flag in ATTEMPT_FLAGS))
    rows = data['outcomes']
    count(data['count'], MAX_PAIRS)
    require(type(rows) is list and 1 <= len(rows) == data['count'])
    if source == AFTER_LOSS:
        require(version == 2 and len(rows) == 1)
    _check_profile(data['descriptor'])
    timeout = data['descriptor']['requirements']['timeout_s'] * NANOSECONDS
    jobs: set[int] = set()
    expected = OUTCOME_FIELDS if version == 1 else OUTCOME_FIELDS | {'tree_recheck_ns'}
    for row in rows:
        fields(row, expected)
        attempt_identity(row, jobs)
        require(row['job_id'] <= MAX_JOBS)
        _check_observation(row, data['shared'], source, timeout)
    if version == 2 and source != AFTER_LOSS:
        require(any(row['tree_recheck_ns'] is not None for row in rows))


def _margins(comparison: dict) -> tuple[dict[str, int | None], list[str]]:
    margins = {name: row['difference'] for name, row in comparison['values'].items()}
    no_ceiling = []
    limits = comparison.get('process_limits')
    if limits is None or limits['limits']['source'] is None:
        margins['process_memory_ceiling'] = None
    else:
        values = limits['limits']['values'] or {}
        for key, difference in limits['memory_comparison']['ceiling_minus_required_bytes'].items():
            if values.get(key) == 'max':
                no_ceiling.append(key)
            else:
                margins[key] = difference
    return margins, no_ceiling


def _time_margins(rows: list[dict], field: str, timeout: int) -> list[dict]:
    return [
        {'request_id': row['request_id'],
         'difference': None if row[field] is None else timeout - row[field]}
        for row in rows
    ]


def details(data: dict, comparison: dict) -> dict:
    """As margens comparam uma instância com uma leitura separada."""
    rows = data['outcomes']
    timeout = data['descriptor']['requirements']['timeout_s'] * NANOSECONDS
    margins, no_ceiling = _margins(comparison)
    extended = data['schema_version'] == 2
    states = STATES if extended else DIRECT_STATES
    result = {
        'states': {state: sum(item['state'] == state for item in rows) for state in states},
        'below_request': sorted(name for name, delta in margins.items() if delta is not None and delta < 0),
        'unknown_margins': sorted(name for name, delta in margins.items() if delta is None),
        'no_local_ceiling': sorted(no_ceiling),
        'deadline_minus_observation_ns': _time_margins(rows, 'observation_ns', timeout),
        'chronology_verified': False,
        'effective_capacity_verified': False,
    }
    if extended:
        result['deadline_minus_tree_recheck_ns'] = _time_margins(rows, 'tree_recheck_ns', timeout)
    return result


def _show(value: int | None) -> str:
    return '—' if value is None else str(value)


def _warnings(report: dict) -> list[str]:
    detail = report['details']
    margins, _ = _margins(report['comparison'])
    lines = []
    for key in detail['below_request']:
        amount = f"{abs(margins[key]):,}".replace(',', ' ')
        unit = 'threads' if key == 'cpu_process_logical' else 'bytes'
        lines.append(f'{MARGIN_LABELS[key]} — {amount} {unit} abaixo do pedido.')
    for key in detail['unknown_margins']:
        lines.append(f'{MARGIN_LABELS[key]} — margem desconhecida.')
    for key in detail['no_local_ceiling']:
        lines.append(f'{MARGIN_LABELS[key]} — sem teto neste grupo. Limites superiores por confirmar.')
    return lines


def render(report: dict, *, local: bool) -> str:
    data = report['deliveries']
    item = data['descriptor']
    counts = report['details']['states']
    extended = data['schema_version'] == 2
    extra_counts = f" · Interrompidas {counts['interrupted']}" if extended else ''
    extra_column = ' | Reconfirmação da árvore (ns)' if extended else ''
    lines = [
        'BioLab Workbench — entregas do eco limitado',
        f"{item['adapter_id']} v{item['adapter_version']} · posição {report['catalog_position']} "
        f"de {report['descriptor_count']} no catálogo",
        f"SHA-256 declarado do artefacto · {item['artifact_sha256']}",
        'Fila partilhada' if data['shared'] else 'Fila de eco simples',
        SOURCES[data['source']],
        f"Concluídas {counts['succeeded']} · Falharam {counts['failed']} · Canceladas {counts['cancelled']}{extra_counts}",
        'Tarefa | Tentativa | Pedido | Fila | Resposta | Saída do supervisor | Observação (ns) | Captura (bytes)' + extra_column,
    ]
    for row in data['outcomes']:
        extra = f" | {_show(row['tree_recheck_ns'])}" if extended else ''
        lines.append(f"{row['job_id']} | {row['attempt']} | {row['request_id']} | "
                     f"{STATES[row['state']]} | {REPLIES[row['reply']]} | {_show(row['supervisor_exit'])} | "
                     f"{_show(row['observation_ns'])} | {_show(row['captured_bytes'])}{extra}")
    if extended and any(row['tree_recheck_ns'] is not None for row in data['outcomes']):
        lines.append('Os dois intervalos começam na ligação. Uma interrupção não conserva a resposta '
                     'nem autoriza outra entrega.')
    if local:
        lines.append('Inventário atual e limites do processo de diagnóstico. A leitura pode ser posterior.')
    lines.extend(('', 'Requisitos de uma instância. As entregas não são somadas.', *_warnings(report),
                  resources.render_text(report['comparison']).rstrip(),
                  'O relatório não autentica a origem, os processos ou a execução.'))
    return '\n'.join(lines) + '\n'
