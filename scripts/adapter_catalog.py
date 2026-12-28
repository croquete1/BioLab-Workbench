"""Catálogo de descritores declarados e matriz numérica offline, sem seleção."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from . import a2_process_limits as process, adapter_resources as resources, echo_outcomes, hardware_summary as hw
from . import nvidia_summary as nv, nvidia_telemetry as nt
from .cli_exit import exit_cli, report_error
from .exchange_summary import ATTEMPT_FLAGS, MAX_DESCRIPTION_INPUT, validate_attempts, validate_description
from .local_input import read_regular_file, read_stdin
from .panel_contract import count, fields, require, validate_adapter
from .workspace_output import publish

MAX_ENTRIES = 32
MAX_CATALOG = 128 * 1024
FLAGS = ('artifact_verified', 'resources_reserved', 'execution_authorized', 'review_verified')


def key(descriptor):
    return descriptor['adapter_id'], tuple(map(int, descriptor['adapter_version'].split('.')))


def validate_catalog(data):
    fields(data, {'schema_version', 'format_valid', 'descriptor_count', 'descriptors', *FLAGS})
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['format_valid'] is True and all(data[flag] is False for flag in FLAGS))
    entries = data['descriptors']
    count(data['descriptor_count'], MAX_ENTRIES)
    require(type(entries) is list and 1 <= len(entries) == data['descriptor_count'])
    last = None
    for descriptor in entries:
        validate_adapter(descriptor)
        identity = key(descriptor)
        require(last is None or identity > last)
        last = identity
    return data


def decode_catalog(payload):
    return validate_catalog(resources.decode(payload, MAX_CATALOG))


def build(catalog, inventory, *, inventory_kind='inventory', nvidia=None, free_vram=None):
    """Comparar cada descritor isoladamente com a mesma projeção declarada."""
    validate_catalog(catalog)
    return _matrix(catalog, inventory, inventory_kind, nvidia, free_vram)


def _matrix(catalog, inventory, inventory_kind, nvidia, free_vram):
    observations = resources._prepare(inventory, inventory_kind, nvidia, free_vram)
    entries = [
        {'adapter_id': item['adapter_id'], 'adapter_version': item['adapter_version'],
         'comparison': resources._build_validated(item, observations)}
        for item in catalog['descriptors']
    ]
    extended = observations.limits is not None or nvidia is not None or free_vram is not None
    return {'schema_version': 2 if extended else 1, 'scope': 'declared_adapter_catalog_resources',
            'descriptor_count': len(entries), 'entries': entries,
            'same_host_verified': False, 'backend_verified': False,
            'device_identity_verified': False, **dict.fromkeys(FLAGS, False)}


def _select_exchange(catalog: dict, data: dict, *, attempts: bool) -> dict:
    if attempts:
        validate_attempts(data)
        exchange = data['exchange']
    else:
        validate_description(data)
        exchange = data
    # Conferir todos os requisitos antes de solicitar uma observação local.
    descriptor = exchange['descriptor']
    require(descriptor in catalog['descriptors'])
    selected = {
        'schema_version': 1, 'scope': 'declared_adapter_exchange_resources',
        'descriptor_count': catalog['descriptor_count'],
        'catalog_position': catalog['descriptors'].index(descriptor) + 1,
        # A projeção não deve partilhar objetos mutáveis com a declaração.
        'exchange': deepcopy(exchange),
        'transport_verified': False, 'same_host_verified': False,
        'device_identity_verified': False, 'backend_verified': False,
        **dict.fromkeys(FLAGS, False),
    }
    if attempts:
        selected.update(scope='declared_fixture_attempt_resources', source=data['source'],
                        attempts=deepcopy(data['attempts']), **dict.fromkeys(ATTEMPT_FLAGS, False))
    return selected


def _select_deliveries(catalog: dict, data: dict) -> dict:
    echo_outcomes.validate(data)
    require(data['descriptor'] in catalog['descriptors'])
    return {
        'schema_version': data['schema_version'], 'scope': 'declared_echo_resources',
        'descriptor_count': catalog['descriptor_count'],
        'catalog_position': catalog['descriptors'].index(data['descriptor']) + 1,
        'deliveries': deepcopy(data),
        'transport_verified': False, 'same_host_verified': False,
        'device_identity_verified': False, 'backend_verified': False,
        **dict.fromkeys((*ATTEMPT_FLAGS, *FLAGS), False),
    }


def _compare_selected(selected, inventory, inventory_kind, nvidia, free_vram):
    observations = resources._prepare(inventory, inventory_kind, nvidia, free_vram)
    if 'deliveries' in selected:
        data = selected['deliveries']
        compared = resources._build_validated(data['descriptor'], observations)
        return {**selected, 'comparison': compared, 'details': echo_outcomes.details(data, compared)}
    descriptor = selected['exchange']['descriptor']
    return {**selected, 'comparison': resources._build_validated(descriptor, observations)}


def compare_exchange(catalog: dict, exchange: dict, inventory: dict, *,
                     inventory_kind: str = 'inventory', nvidia: dict | None = None,
                     free_vram: dict | None = None) -> dict:
    """Comparar uma declaração por lote. Os pares não implicam simultaneidade."""
    validate_catalog(catalog)
    selected = _select_exchange(catalog, exchange, attempts=False)
    return _compare_selected(selected, inventory, inventory_kind, nvidia, free_vram)


def compare_attempts(catalog: dict, attempts: dict, inventory: dict, *,
                     inventory_kind: str = 'inventory', nvidia: dict | None = None,
                     free_vram: dict | None = None) -> dict:
    validate_catalog(catalog)
    selected = _select_exchange(catalog, attempts, attempts=True)
    return _compare_selected(selected, inventory, inventory_kind, nvidia, free_vram)


def compare_deliveries(catalog: dict, deliveries: dict, inventory: dict, *,
                       inventory_kind: str = 'inventory', nvidia: dict | None = None,
                       free_vram: dict | None = None) -> dict:
    """Confrontar entregas do eco transitório com uma leitura declarada."""
    validate_catalog(catalog)
    selected = _select_deliveries(catalog, deliveries)
    return _compare_selected(selected, inventory, inventory_kind, nvidia, free_vram)


def render_exchange(report: dict, *, local: bool = False) -> str:
    exchange = report['exchange']
    descriptor, summary = exchange['descriptor'], exchange['summary']
    rows = [
        'BioLab Workbench — contrato de mensagens e recursos',
        f"{descriptor['adapter_id']} v{descriptor['adapter_version']} · "
        f"posição {report['catalog_position']} de {report['descriptor_count']} no catálogo",
        f"SHA-256 declarado do artefacto · {descriptor['artifact_sha256']}",
        f"Pares · {summary['pair_count']}   Ecos · {summary['ok']}   Recusas · {summary['rejected']}",
        'Pedido | Operação | Estado | Entrada (bytes) | Resposta (bytes)',
    ]
    for pair in exchange['pairs']:
        rows.append(f"{pair['request_id']} | {pair['operation']} | {pair['status']} | "
                    f"{pair['request_payload_bytes']} | {pair['response_payload_bytes']}")
    if 'attempts' in report:
        if report['source'] == 'local_simulation':
            rows.append('Simulação local com estados de saída fictícios.')
        rows.extend(('', 'Tarefa | Tentativa | Pedido | Estado na fila | Área registada'))
        for pair, item in zip(exchange['pairs'], report['attempts'], strict=True):
            state = 'concluída' if item['state'] == 'succeeded' else 'falhou'
            if item['state'] == 'failed' and pair['status'] == 'ok':
                state = 'falhou apesar do eco'
            area = 'sim' if item['area_registered'] else 'não'
            rows.append(f"{item['job_id']} | {item['attempt']} | {item['request_id']} | "
                        f"{state} | {area}")
        rows.append('A fila não confirma os bytes originais, o estado de saída do processo '
                    'ou a remoção física das áreas.')
    if local:
        rows.append('Inventário atual e limites do processo de diagnóstico. '
                    'A leitura pode ser posterior às tentativas.')
    rows.extend(('', 'Requisitos de uma instância. A simultaneidade é desconhecida.',
                 resources.render_text(report['comparison']).rstrip(),
                 'A descrição do lote não comprova a origem nem a execução.'))
    return '\n'.join(rows) + '\n'


def render_text(report, *, local: bool = False):
    if report['scope'] == 'declared_echo_resources':
        return echo_outcomes.render(report, local=local)
    if report['scope'] in ('declared_adapter_exchange_resources', 'declared_fixture_attempt_resources'):
        return render_exchange(report, local=local)
    rows = ['BioLab Workbench — matriz declarativa de recursos',
            f"Descritores: {report['descriptor_count']}. Ordem de identidade, não preferência.",
            ('Cada linha usa o mesmo inventário atual e os limites do processo de diagnóstico.'
             if local else 'Cada linha usa a mesma observação guardada, sem acumular pedidos.')]
    for entry in report['entries']:
        rows.extend(('', f"{entry['adapter_id']} v{entry['adapter_version']}",
                     resources.render_text(entry['comparison']).rstrip()))
    rows.extend(('', 'Sem seleção, ranking, capacidade efetiva, reserva ou execução.'))
    return '\n'.join(rows) + '\n'


def _read_selection(args: argparse.Namespace, catalog: dict) -> dict | None:
    origin = args.deliveries or args.attempts or args.exchange
    if origin is None:
        return None
    payload = (read_stdin(MAX_DESCRIPTION_INPUT) if origin == Path('-')
               else read_regular_file(origin, MAX_DESCRIPTION_INPUT))
    data = resources.decode(payload, MAX_DESCRIPTION_INPUT)
    if args.deliveries is not None:
        return _select_deliveries(catalog, data)
    return _select_exchange(catalog, data, attempts=args.attempts is not None)


def _observe(args: argparse.Namespace) -> tuple[dict, str]:
    if args.observe_local:
        from . import hardware_inventory, process_limits

        return process_limits.collect(hardware_inventory.inventory), 'process'
    data = read_regular_file(args.inventory, hw.MAX_INPUT)
    return resources.decode(data, hw.MAX_INPUT), args.inventory_kind or 'inventory'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--catalog', required=True, type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--exchange', type=Path, metavar='FICHEIRO',
                        help='JSON de describe-exchange-log 1. Usar - para stdin')
    source.add_argument('--attempts', type=Path, metavar='FICHEIRO',
                        help='JSON de check-fixture-log 1 ou da simulação. Usar - para stdin')
    source.add_argument('--deliveries', type=Path, metavar='FICHEIRO',
                        help='JSON de check-echo-log 1 ou do supervisor do eco. Usar - para stdin')
    readings = parser.add_mutually_exclusive_group(required=True)
    readings.add_argument('--inventory', type=Path, metavar='FICHEIRO',
                          help='inventário ou resumo guardado')
    readings.add_argument('--observe-local', action='store_true',
                          help='medir agora o inventário e os limites deste processo de diagnóstico')
    parser.add_argument('--inventory-kind', choices=process.INVENTORY_KINDS,
                        help='formato de --inventory, por defeito inventory')
    parser.add_argument('--nvidia', type=Path, metavar='FICHEIRO',
                        help='consulta guardada NVIDIA, separada do inventário')
    parser.add_argument('--telemetry', type=Path, metavar='FICHEIRO',
                        help='observação guardada de VRAM livre NVIDIA')
    parser.add_argument('--format', choices=('json', 'text'), default='text')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args(argv)
    if args.observe_local and args.inventory_kind is not None:
        parser.error('--inventory-kind só se aplica a --inventory')
    try:
        catalog = decode_catalog(read_regular_file(args.catalog, MAX_CATALOG))
        selected = _read_selection(args, catalog)
        nvidia = (nv.decode_projection(read_regular_file(args.nvidia, nv.NVIDIA_MAX_INPUT))
                  if args.nvidia is not None else None)
        free = (nt.decode_free_vram(read_regular_file(args.telemetry, nt.MAX_OUTPUT))
                if args.telemetry is not None else None)
        inventory, kind = _observe(args)
        if selected is None:
            report = _matrix(catalog, inventory, kind, nvidia, free)
        else:
            report = _compare_selected(selected, inventory, kind, nvidia, free)
        output = (render_text(report, local=args.observe_local) if args.format == 'text' else
                  json.dumps(report, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    except OSError:
        return report_error('Falha de leitura ou de observação local.' if args.observe_local
                            else 'Falha de leitura de documentos.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        if args.exchange is not None or args.attempts is not None or args.deliveries is not None:
            return report_error('Lote, catálogo ou inventário inválido ou incompatível.', 2)
        return report_error('Catálogo ou inventário inválido; diagnóstico não produzido.', 2)
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
