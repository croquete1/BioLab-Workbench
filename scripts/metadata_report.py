"""Consolida metadados declarados num relatório local; não executa tarefas."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import a2_process_limits as process
    from . import process_limits_summary as limits
    from .cli_exit import exit_cli, report_error
    from .workspace_output import publish
    from .hardware_summary import (MAX_INPUT, reject_constant, render_summary, validate_inventory,
                                   unique_object, validate_summary)
    from .local_input import read_regular_file, read_stdin
    from .exchange_summary import MAX_SUMMARY_INPUT, decode_summary, validate_summary as validate_exchange
    from .nvidia_summary import NVIDIA_MAX_INPUT, decode_projection, validate_summary as validate_nvidia_summary
    from .adapter_resources import build as compare_resources
    from . import nvidia_telemetry as nt
    from .metadata_html import render_report
    from .metadata_package import build_package
    from .panel_contract import validate_adapter, validate_manifest_pair
    from .queue_summary import MAX_QUEUE_INPUT, decode_snapshot, summarize_queue
    from .queue_compare import compare_snapshots
else:
    import a2_process_limits as process
    import process_limits_summary as limits
    from cli_exit import exit_cli, report_error
    from workspace_output import publish
    from hardware_summary import (MAX_INPUT, reject_constant, render_summary, validate_inventory,
                                   unique_object, validate_summary)
    from local_input import read_regular_file, read_stdin
    from exchange_summary import MAX_SUMMARY_INPUT, decode_summary, validate_summary as validate_exchange
    from nvidia_summary import NVIDIA_MAX_INPUT, decode_projection, validate_summary as validate_nvidia_summary
    from adapter_resources import build as compare_resources
    import nvidia_telemetry as nt
    from metadata_html import render_report
    from metadata_package import build_package
    from panel_contract import validate_adapter, validate_manifest_pair
    from queue_summary import MAX_QUEUE_INPUT, decode_snapshot, summarize_queue
    from queue_compare import compare_snapshots

FIELDS = {'schema_version', 'references', 'comparison', 'inventory'}
# Sentinela: distingue a opção --adapter omitida de um payload recebido,
# incluindo JSON null, que tem de ser validado e rejeitado.
NO_ADAPTER = object()
NO_QUEUE = object()
NO_EXCHANGE = object()
NO_NVIDIA = object()
NO_TELEMETRY = object()
INVALID_QUEUE = object()


def build_report(data, *, inventory_kind='inventory', adapter=NO_ADAPTER, queue=NO_QUEUE,
                 previous_queue=NO_QUEUE, exchange=NO_EXCHANGE, nvidia=NO_NVIDIA,
                 structured_inventory=False, resource_comparison=False, free_vram=NO_TELEMETRY):
    """Confrontar as descrições antes de publicar o relatório completo."""
    if (type(data) is not dict or data.keys() != FIELDS
            or type(data['schema_version']) is not int or data['schema_version'] != 1):
        raise ValueError('Contrato de relatório não suportado.')
    references, comparison = data['references'], data['comparison']
    validate_manifest_pair(references, comparison)
    # O operador escolhe a representação de entrada; nunca inferir pelo JSON.
    # O texto e os detalhes usam sempre a mesma projeção validada.
    if type(structured_inventory) is not bool or type(resource_comparison) is not bool:
        raise ValueError('Opção de projeção inválida.')
    if resource_comparison and (not structured_inventory or adapter is NO_ADAPTER):
        raise ValueError('Comparação de recursos exige descritor e inventário estruturado.')
    if free_vram is not NO_TELEMETRY and not resource_comparison:
        raise ValueError('Telemetria exige comparação de recursos.')
    observed_limits = None
    if inventory_kind == 'inventory':
        projection = validate_inventory(data['inventory'])
    elif inventory_kind == 'summary':
        projection = validate_summary(data['inventory'])
    elif inventory_kind in process.KINDS:
        if not structured_inventory:
            raise ValueError('Os limites exigem inventário estruturado.')
        reader = limits.project if inventory_kind == 'process' else limits.validate_projection
        observation = reader(data['inventory'])
        projection = observation['inventory_summary']
        observed_limits = observation['limits']
    else:
        raise ValueError('Tipo de inventário não suportado.')
    inventory = render_summary(projection)
    # Nunca republicar os campos não consumidos do inventário.
    report = {
        'schema_version': 1,
        'references': references,
        'comparison': comparison,
        'inventory_summary': inventory,
        'content_verified': False,
        'review_verified': False,
        'compute_capabilities_verified': False,
    }
    if structured_inventory:
        report['inventory_details'] = projection
    # O descritor é opcional; sem ele o relatório mantém exatamente os campos anteriores.
    # A comparação quantitativa é opt-in e não representa compatibilidade,
    # seleção de backend nem autorização.
    if adapter is not NO_ADAPTER:
        validate_adapter(adapter)
        report['adapter'] = adapter
    if previous_queue is not NO_QUEUE:
        if queue is NO_QUEUE:
            raise ValueError('A fila anterior exige uma fila atual.')
        queue_comparison = compare_snapshots(previous_queue, queue)
        report['queue_summary'] = queue_comparison['current']
        report['queue_comparison'] = queue_comparison
    elif queue is not NO_QUEUE:
        report['queue_summary'] = summarize_queue(queue)
    if exchange is not NO_EXCHANGE:
        report['exchange_summary'] = validate_exchange(exchange)
    if nvidia is not NO_NVIDIA:
        validate_nvidia_summary(nvidia)
        report['nvidia_summary'] = nvidia
    if free_vram is not NO_TELEMETRY:
        report['nvidia_free_vram'] = nt.validate_free_vram_projection(free_vram)
    if resource_comparison:
        report['resource_comparison'] = compare_resources(
            adapter, projection, inventory_kind='summary',
            nvidia=nvidia if nvidia is not NO_NVIDIA else None,
            free_vram=free_vram if free_vram is not NO_TELEMETRY else None)
    if observed_limits is not None:
        report['process_limits'] = process.build(observed_limits, report.get('resource_comparison'))
    return report


def _parse_model(payload, *, inventory_payload=None, inventory_kind='inventory',
                 adapter_payload=None, queue=NO_QUEUE, previous_queue=NO_QUEUE,
                 exchange_payload=None, nvidia_payload=None, structured_inventory=False,
                 resource_comparison=False, telemetry_payload=None):
    """Construir apenas a projeção validada; não conservar os snapshots no modelo."""
    extra = sum(len(part) for part in (inventory_payload, adapter_payload) if part is not None)
    if len(payload) + extra > MAX_INPUT:
        raise ValueError('Relatório demasiado extenso.')
    if queue is INVALID_QUEUE or previous_queue is INVALID_QUEUE:
        raise ValueError('Descrição de fila inválida.')
    data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)
    if inventory_payload is not None:
        # Não substituir silenciosamente inventário presente no envelope.
        if type(data) is not dict or data.keys() != FIELDS - {'inventory'}:
            raise ValueError('Descrição conjunta inválida.')
        data['inventory'] = json.loads(inventory_payload.decode('utf-8'),
                                       object_pairs_hook=unique_object,
                                       parse_constant=reject_constant)
    adapter = (json.loads(adapter_payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
               if adapter_payload is not None else NO_ADAPTER)
    exchange = (decode_summary(exchange_payload)
                if exchange_payload is not None else NO_EXCHANGE)
    nvidia = (decode_projection(nvidia_payload) if nvidia_payload is not None else NO_NVIDIA)
    free_vram = (nt.decode_free_vram(telemetry_payload)
                 if telemetry_payload is not None else NO_TELEMETRY)
    return build_report(data, inventory_kind=inventory_kind, adapter=adapter, queue=queue,
                        previous_queue=previous_queue, exchange=exchange, nvidia=nvidia,
                        structured_inventory=structured_inventory,
                        resource_comparison=resource_comparison, free_vram=free_vram)


def _encode_report(report, output_format):
    if output_format == 'html':
        return render_report(report).encode('utf-8')
    if output_format not in ('json', 'zip'):
        raise ValueError('Formato de saída não suportado.')
    json_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    if output_format == 'zip':
        return build_package(json_bytes, render_report(report).encode('utf-8'))
    return json_bytes


def parse_report(payload, *, output_format='json', inventory_payload=None,
                 inventory_kind='inventory', adapter_payload=None, queue_payload=None,
                 previous_queue_payload=None, exchange_payload=None, nvidia_payload=None,
                 structured_inventory=False, resource_comparison=False, telemetry_payload=None):
    extra = sum(len(part) for part in (inventory_payload, adapter_payload) if part is not None)
    if len(payload) + extra > MAX_INPUT:
        raise ValueError('Relatório demasiado extenso.')
    if previous_queue_payload is not None and queue_payload is None:
        raise ValueError('A fila anterior exige uma fila atual.')
    if any(part is not None and len(part) > MAX_QUEUE_INPUT
           for part in (queue_payload, previous_queue_payload)):
        raise ValueError('Descrição de fila demasiado extensa.')
    try:
        queue = decode_snapshot(queue_payload) if queue_payload is not None else NO_QUEUE
        previous_queue = (decode_snapshot(previous_queue_payload)
                          if previous_queue_payload is not None else NO_QUEUE)
        report = _parse_model(payload, inventory_payload=inventory_payload,
                              inventory_kind=inventory_kind, adapter_payload=adapter_payload,
                              queue=queue, previous_queue=previous_queue,
                              exchange_payload=exchange_payload, nvidia_payload=nvidia_payload,
                              structured_inventory=structured_inventory,
                              resource_comparison=resource_comparison, telemetry_payload=telemetry_payload)
        del queue, previous_queue
        return _encode_report(report, output_format)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        # Não apresentar texto arbitrário do documento nos diagnósticos.
        raise ValueError('Metadados inválidos ou incoerentes.') from error


def _read_queue_document(path, *, early_limit=False):
    """Descodificar um ficheiro limitado e libertar os bytes antes do seguinte.

    A CLI anterior lia todos os ficheiros antes de validar JSON. Preservar a
    precedência de falhas de transporte, sem reter uma exceção com traceback
    que possa manter os bytes ou objetos parcialmente descodificados vivos.
    """
    if path is None:
        return NO_QUEUE
    payload = read_regular_file(path, MAX_QUEUE_INPUT)
    if early_limit and len(payload) > MAX_QUEUE_INPUT:
        raise ValueError('Descrição de fila demasiado extensa.')
    try:
        return decode_snapshot(payload)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return INVALID_QUEUE


def _read_report(args):
    """Ler e construir a saída completa sem publicar; partilhado pelo benchmark."""
    if args.previous_queue is not None and args.queue is None:
        raise ValueError('A fila anterior exige uma fila atual.')
    # A opção explícita seleciona o transporte, nunca os dados recebidos.
    payload = (read_regular_file(args.input, MAX_INPUT) if args.input is not None
               else read_stdin(MAX_INPUT))
    if len(payload) > MAX_INPUT:
        raise ValueError('Relatório demasiado extenso.')
    inventory = (read_regular_file(args.inventory, MAX_INPUT - len(payload))
                 if args.inventory is not None else None)
    used = len(payload) + (len(inventory) if inventory is not None else 0)
    if used > MAX_INPUT:
        raise ValueError('Relatório demasiado extenso.')
    adapter = (read_regular_file(args.adapter, MAX_INPUT - used)
               if args.adapter is not None else None)
    if adapter is not None and used + len(adapter) > MAX_INPUT:
        raise ValueError('Relatório demasiado extenso.')
    # A descrição JSON da fila tem um limite independente, para cobrir a
    # fila máxima; só os agregados entram na saída e no pacote existente.
    queue = _read_queue_document(args.queue, early_limit=True)
    previous_queue = _read_queue_document(args.previous_queue)
    exchange = (read_regular_file(args.exchange_summary, MAX_SUMMARY_INPUT)
                if args.exchange_summary is not None else None)
    nvidia = (read_regular_file(args.nvidia, NVIDIA_MAX_INPUT)
              if args.nvidia is not None else None)
    telemetry_path = getattr(args, 'telemetry', None)
    telemetry = (read_regular_file(telemetry_path, nt.MAX_OUTPUT)
                 if telemetry_path is not None else None)
    report = _parse_model(payload, inventory_payload=inventory,
                          inventory_kind=args.inventory_kind, adapter_payload=adapter,
                          queue=queue, previous_queue=previous_queue,
                          exchange_payload=exchange, nvidia_payload=nvidia,
                          structured_inventory=args.structured_inventory,
                          resource_comparison=getattr(args, 'resource_comparison', False),
                          telemetry_payload=telemetry)
    # O relatório contém apenas agregados. Libertar os dois snapshots
    # e os restantes bytes antes de criar HTML, JSON ou ZIP.
    del queue, previous_queue, payload, inventory, adapter, exchange, nvidia, telemetry
    return _encode_report(report, args.format)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--format', choices=('json', 'html', 'zip'), default='json',
                        help='formato de saída (por defeito: JSON)')
    parser.add_argument('--input', type=Path, metavar='FICHEIRO',
                        help='envelope ou describe-pair guardado; não consultar stdin')
    parser.add_argument('--inventory', type=Path, metavar='FICHEIRO',
                        help='inventário ou resumo guardado; a entrada contém apenas describe-pair')
    parser.add_argument('--inventory-kind', choices=('inventory', 'summary', *process.KINDS), default='inventory',
                        help='inventário v6, resumo ou observação de grupo com --structured-inventory')
    parser.add_argument('--adapter', type=Path, metavar='FICHEIRO',
                        help='resposta guardada de describe-adapter 1 (opcional, declarativa)')
    parser.add_argument('--queue', type=Path, metavar='FICHEIRO',
                        help='resposta guardada de describe-queue 1 (resumo agregado opcional)')
    parser.add_argument('--previous-queue', type=Path, metavar='FICHEIRO',
                        help='descrição anterior; exige --queue com a descrição atual')
    parser.add_argument('--exchange-summary', type=Path, metavar='FICHEIRO',
                        help='agregado JSON guardado de check-exchange-log 1 (opcional)')
    parser.add_argument('--nvidia', type=Path, metavar='FICHEIRO',
                        help='consulta NVIDIA guardada (distribuição declarada, opcional)')
    parser.add_argument('--telemetry', type=Path, metavar='FICHEIRO',
                        help='VRAM livre guardada; exige --resource-comparison')
    parser.add_argument('--structured-inventory', action='store_true',
                        help='incluir projeção JSON v1 do inventário, sem campos brutos')
    parser.add_argument('--resource-comparison', action='store_true',
                        help='comparar números; exige --adapter e --structured-inventory')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    if args.inventory_kind in process.KINDS and not args.structured_inventory:
        parser.error('Os limites do processo exigem --structured-inventory.')
    if args.telemetry is not None and not args.resource_comparison:
        parser.error('--telemetry exige --resource-comparison.')
    if args.resource_comparison and (args.adapter is None or not args.structured_inventory):
        parser.error('--resource-comparison exige --adapter e --structured-inventory.')
    try:
        result = _read_report(args)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Metadados inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish(result, args.output)


if __name__ == '__main__':
    exit_cli(main())
