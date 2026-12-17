"""Confrontar números declarados de um adaptador e de um inventário guardado.

Não recolhe hardware, seleciona dispositivos, admite tarefas nem verifica
compatibilidade. As diferenças são aritméticas, não reservas ou quotas.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

if __package__:
    from . import hardware_summary as hw
    from .cli_exit import exit_cli, report_error
    from .local_input import read_regular_file
    from .panel_contract import validate_adapter
else:
    import hardware_summary as hw
    from cli_exit import exit_cli, report_error
    from local_input import read_regular_file
    from panel_contract import validate_adapter

MAX_ADAPTER = 16 * 1024
MIB = 1024 ** 2


def decode(payload, limit):
    if len(payload) > limit:
        raise ValueError('Documento demasiado extenso.')
    return json.loads(payload.decode('utf-8'), object_pairs_hook=hw.unique_object,
                      parse_constant=hw.reject_constant, parse_float=hw.reject_constant)


def comparison(required, observed, unit):
    return {'required': required, 'observed': observed, 'unit': unit,
            'difference': None if observed is None else observed - required}


def build(adapter, inventory, *, inventory_kind='inventory'):
    """Calcular diferenças exatas sem modificar as entradas ou inferir capacidade."""
    validate_adapter(adapter)
    if inventory_kind == 'inventory':
        report = hw.validate_inventory(inventory)
    elif inventory_kind == 'summary':
        report = hw.validate_summary(inventory)
    else:
        raise ValueError('Tipo de inventário inválido.')
    req = adapter['requirements']
    cpu, memory, disk, graphics = (report[key] for key in
                                    ('cpu', 'memory', 'storage', 'graphics'))
    # A CPU total não substitui uma contagem observável ao processo.
    # A RAM total e disponível são medidas distintas; não preencher valores.
    values = {
        'cpu_process_logical': comparison(req['cpu_threads'], cpu['process_logical_count'],
                                          'threads'),
        'ram_total': comparison(req['memory_mib'] * MIB, memory['total_bytes'], 'bytes'),
        'ram_available': comparison(req['memory_mib'] * MIB, memory['available_bytes'], 'bytes'),
        'disk_available': comparison(req['disk_mib'] * MIB, disk['available_bytes'], 'bytes'),
    }
    # Apenas distribuição dos totais reportados; nem somar dispositivos
    # nem tratar um ordinal como identidade ou confirmar backend/VRAM livre.
    distribution = Counter(row['vram_total_bytes'] for row in graphics['records']
                           if row['vram_status'] == 'observed')
    vram = {
        'required_bytes': req['vram_mib'] * MIB,
        'requested': adapter['backend'] != 'cpu',
        'graphics_status': graphics['status'],
        'received_records': graphics['received_records'],
        'unknown_vram_records': (None if graphics['received_records'] is None else
                                 graphics['received_records'] - sum(distribution.values())),
        'distribution': [
            {'total_bytes': size, 'record_count': count,
             'difference': size - req['vram_mib'] * MIB if adapter['backend'] != 'cpu' else None}
            for size, count in sorted(distribution.items())
        ],
        'available_vram_verified': False,
    }
    return {
        'schema_version': 1,
        'scope': 'declared_numeric_comparison',
        'backend_declared': adapter['backend'],
        'timeout_s_declared': req['timeout_s'],
        'cpu_process_count_source': cpu['process_count_source'],
        'memory_status': memory['status'],
        'storage_status': disk['status'],
        'storage_scope': disk['scope'],
        'values': values,
        'vram': vram,
        'same_host_verified': False,
        'same_storage_verified': False,
        'backend_verified': False,
        'device_identity_verified': False,
        'compute_capabilities_verified': False,
        'artifact_verified': False,
        'resources_reserved': False,
        'execution_authorized': False,
        'review_verified': False,
    }


def render_text(report):
    labels = {'cpu_process_logical': 'CPU observável ao processo',
              'ram_total': 'RAM total', 'ram_available': 'RAM disponível',
              'disk_available': 'Disco disponível (diretório de trabalho)'}
    rows = ['BioLab — comparação aritmética de requisitos declarados',
            f'Backend declarado: {report["backend_declared"]}; não verificado.',
            f'Prazo declarado: {report["timeout_s_declared"]} s; não medido.',
            f'Fonte CPU: {hw.show(report["cpu_process_count_source"])}',
            f'RAM: {hw.state_label(report["memory_status"])}; '
            f'disco: {hw.state_label(report["storage_status"])}.']
    for key, label in labels.items():
        row = report['values'][key]
        rows.append(f'{label}: pedido {row["required"]}; observado '
                    f'{hw.show(row["observed"])}; diferença '
                    f'{hw.show(row["difference"])} {row["unit"]}.')
    vram = report['vram']
    rows.extend([f'VRAM total declarada: {vram["required_bytes"]} bytes; '
                 f'gráficos {hw.state_label(vram["graphics_status"])}.',
                 f'Registos recebidos: {hw.show(vram["received_records"])}; '
                 f'VRAM desconhecida: {hw.show(vram["unknown_vram_records"])}.'])
    for row in vram['distribution']:
        rows.append(f'  Total {row["total_bytes"]} bytes: {row["record_count"]} registos; '
                    f'diferença {hw.show(row["difference"])} bytes.')
    rows.extend(['CPU: sem pedido de VRAM.' if not vram['requested'] else
                 'VRAM total não é VRAM disponível; não somar registos.',
                 'Diferença = observado menos pedido, não capacidade efetiva.',
                 'Sem confirmação de mesma máquina, volume, backend ou identidade de dispositivo.',
                 'Sem seleção, reserva, admissão, autorização ou execução.'])
    return '\n'.join(rows) + '\n'


def parse_report(adapter_payload, inventory_payload, *, inventory_kind='inventory',
                 output_format='text'):
    try:
        report = build(decode(adapter_payload, MAX_ADAPTER),
                       decode(inventory_payload, hw.MAX_INPUT), inventory_kind=inventory_kind)
        if output_format == 'text':
            return render_text(report).encode('utf-8')
        if output_format == 'json':
            return (json.dumps(report, sort_keys=True, separators=(',', ':'),
                               allow_nan=False) + '\n').encode('utf-8')
        raise ValueError('Formato de saída inválido.')
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Documentos declarativos inválidos ou incoerentes.') from error


def main():
    from .workspace_output import publish

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adapter', required=True, type=Path)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--inventory-kind', choices=('inventory', 'summary'), default='inventory')
    parser.add_argument('--format', choices=('text', 'json'), default='text')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args()
    try:
        adapter = read_regular_file(args.adapter, MAX_ADAPTER)
        # Rejeitar descritor inválido antes de abrir o segundo documento.
        validate_adapter(decode(adapter, MAX_ADAPTER))
        payload = parse_report(adapter, read_regular_file(args.inventory, hw.MAX_INPUT),
                               inventory_kind=args.inventory_kind, output_format=args.format)
    except OSError:
        return report_error('Falha de leitura de documentos.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Documentos inválidos; diagnóstico não produzido.', 2)
    return publish(payload, args.output)


if __name__ == '__main__':
    exit_cli(main())
