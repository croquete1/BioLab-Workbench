"""Confrontar números declarados de um adaptador e de um inventário guardado.

Não recolhe hardware, seleciona dispositivos, admite tarefas nem verifica
compatibilidade. As diferenças são aritméticas, não reservas ou quotas.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from typing import NamedTuple

if __package__:
    from . import a2_process_limits as process
    from . import hardware_summary as hw
    from .cli_exit import exit_cli, report_error
    from .local_input import read_regular_file
    from .panel_contract import validate_adapter
    from . import nvidia_summary as nv
    from . import nvidia_telemetry as nt
    from .workspace_output import publish
else:
    import a2_process_limits as process
    import hardware_summary as hw
    from cli_exit import exit_cli, report_error
    from local_input import read_regular_file
    from panel_contract import validate_adapter
    import nvidia_summary as nv
    import nvidia_telemetry as nt
    from workspace_output import publish

MAX_ADAPTER = 16 * 1024
MIB = 1024 ** 2
RESOURCE_LABELS = {
    'cpu_process_logical': 'CPU observável ao processo',
    'ram_total': 'RAM total',
    'ram_available': 'RAM disponível',
    'disk_available': 'Disco disponível (diretório de trabalho)',
}


class _Observations(NamedTuple):
    inventory: dict
    distribution: tuple[tuple[tuple[int, int], ...], int | None]
    limits: dict | None
    nvidia: dict | None
    free_vram: dict | None


def decode(payload, limit):
    if len(payload) > limit:
        raise ValueError('Documento demasiado extenso.')
    return json.loads(payload.decode('utf-8'), object_pairs_hook=hw.unique_object,
                      parse_constant=hw.reject_constant, parse_float=hw.reject_constant)


def comparison(required, observed, unit):
    return {'required': required, 'observed': observed, 'unit': unit,
            'difference': None if observed is None else observed - required}


def build(adapter, inventory, *, inventory_kind='inventory', nvidia=None, free_vram=None):
    """Calcular diferenças exatas sem modificar as entradas ou inferir capacidade."""
    validate_adapter(adapter)
    return _build_validated(adapter, _prepare(inventory, inventory_kind, nvidia, free_vram))


def _prepare(inventory: dict, kind: str, nvidia: dict | None, free_vram: dict | None) -> _Observations:
    report, limits = process.read_inventory(inventory, kind)
    if nvidia is not None:
        nv.validate_summary(nvidia)
    if free_vram is not None:
        nt.validate_free_vram_projection(free_vram)
    return _Observations(report, _graphics_distribution(report['graphics']), limits, nvidia, free_vram)


def _graphics_distribution(graphics):
    """Distribuição imutável, apenas para uma projeção já validada."""
    counts = Counter(row['vram_total_bytes'] for row in graphics['records']
                     if row['vram_status'] == 'observed')
    unknown = (None if graphics['received_records'] is None else
               graphics['received_records'] - sum(counts.values()))
    return tuple(sorted(counts.items())), unknown


def _build_validated(adapter: dict, observations: _Observations) -> dict:
    """Caminho interno: descritor e projeção integralmente validados pelo chamador."""
    report, distribution, limits, nvidia, free_vram = observations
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
    sizes, unknown = distribution
    vram = {
        'required_bytes': req['vram_mib'] * MIB,
        'requested': adapter['backend'] != 'cpu',
        'graphics_status': graphics['status'],
        'received_records': graphics['received_records'],
        'unknown_vram_records': unknown,
        'distribution': [
            {'total_bytes': size, 'record_count': count,
             'difference': size - req['vram_mib'] * MIB if adapter['backend'] != 'cpu' else None}
            for size, count in sizes
        ],
        'available_vram_verified': False,
    }
    result = {
        'schema_version': 3 if free_vram is not None else 1 if nvidia is None else 2,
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
    if nvidia is not None:
        received = nvidia['received_records']
        known = nvidia['vram_known_records']
        required = vram['required_bytes']
        result['nvidia_vram'] = {
            'source': nvidia['source'],
            'status': nvidia['status'],
            'received_records': received,
            'unknown_vram_records': None if received is None else received - known,
            'required_bytes': required,
            'requested': vram['requested'],
            'distribution': [
                {'total_bytes': row['vram_total_bytes'], 'record_count': row['records'],
                 'difference': row['vram_total_bytes'] - required if vram['requested'] else None}
                for row in nvidia['vram_distribution']
            ],
            'same_host_verified': False,
            'device_identity_verified': False,
            'available_vram_verified': False,
            'backend_verified': False,
        }
    if free_vram is not None:
        received = free_vram['received_records']
        known = free_vram['known_records']
        required = vram['required_bytes']
        result['telemetry_vram'] = {
            'source': free_vram['source'], 'status': free_vram['status'],
            'received_records': received,
            'unknown_vram_records': None if received is None else received - known,
            'required_bytes': required, 'requested': vram['requested'],
            'distribution': [
                {'free_bytes': row['free_bytes'], 'record_count': row['records'],
                 'difference': row['free_bytes'] - required if vram['requested'] else None}
                for row in free_vram['distribution']
            ],
            'same_host_verified': False, 'device_identity_verified': False,
            'current_availability_verified': False, 'backend_verified': False,
            'chronology_verified': False,
        }
    if limits is not None:
        result['schema_version'] = 4
        result['process_limits'] = process._build_validated(limits, result)
    return result


def render_text(report):
    rows = ['BioLab — comparação aritmética de requisitos declarados',
            f'Backend declarado: {report["backend_declared"]}; não verificado.',
            f'Prazo declarado: {report["timeout_s_declared"]} s; não medido.',
            f'Fonte CPU: {hw.show(report["cpu_process_count_source"])}',
            f'RAM: {hw.state_label(report["memory_status"])}; '
            f'disco: {hw.state_label(report["storage_status"])}.']
    for key, label in RESOURCE_LABELS.items():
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
    if 'process_limits' in report:
        rows.extend(['Limites declarados do processo', process.render(report['process_limits'])])
    nvidia = report.get('nvidia_vram')
    if nvidia is not None:
        rows.extend(['NVIDIA (consulta guardada, independente do inventário geral):',
                     f'  Estado: {hw.state_label(nvidia["status"])}; '
                     f'registos: {hw.show(nvidia["received_records"])}; '
                     f'VRAM desconhecida: {hw.show(nvidia["unknown_vram_records"])}.'])
        for row in nvidia['distribution']:
            rows.append(f'  Total {row["total_bytes"]} bytes: {row["record_count"]} registos; '
                        f'diferença {hw.show(row["difference"])} bytes.')
        rows.append('Não cruzar, somar ou substituir registos das duas consultas.')
    telemetry = report.get('telemetry_vram')
    if telemetry is not None:
        rows.extend(['VRAM livre NVIDIA (observação guardada, fonte independente):',
                     f'  Estado: {hw.state_label(telemetry["status"])}; '
                     f'registos: {hw.show(telemetry["received_records"])}; '
                     f'VRAM livre desconhecida: {hw.show(telemetry["unknown_vram_records"])}.'])
        for row in telemetry['distribution']:
            rows.append(f'  Livre {row["free_bytes"]} bytes: {row["record_count"]} registos; '
                        f'diferença {hw.show(row["difference"])} bytes.')
        rows.append('Sem garantia de disponibilidade atual; não associar a outros registos.')
    rows.extend(['CPU: sem pedido de VRAM.' if not vram['requested'] else
                 'VRAM total não é VRAM disponível; não somar registos.',
                 'Diferença = observado menos pedido, não capacidade efetiva.',
                 'Sem confirmação de mesma máquina, volume, backend ou identidade de dispositivo.',
                 'Sem seleção, reserva, admissão, autorização ou execução.'])
    return '\n'.join(rows) + '\n'


def parse_report(adapter_payload, inventory_payload, *, inventory_kind='inventory',
                 output_format='text', nvidia_payload=None, telemetry_payload=None):
    try:
        report = build(decode(adapter_payload, MAX_ADAPTER),
                       decode(inventory_payload, hw.MAX_INPUT), inventory_kind=inventory_kind,
                       nvidia=nv.decode_projection(nvidia_payload) if nvidia_payload is not None else None,
                       free_vram=nt.decode_free_vram(telemetry_payload)
                       if telemetry_payload is not None else None)
        if output_format == 'text':
            return render_text(report).encode('utf-8')
        if output_format == 'json':
            return (json.dumps(report, sort_keys=True, separators=(',', ':'),
                               allow_nan=False) + '\n').encode('utf-8')
        raise ValueError('Formato de saída inválido.')
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Documentos declarativos inválidos ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adapter', required=True, type=Path)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--inventory-kind', choices=process.INVENTORY_KINDS, default='inventory')
    parser.add_argument('--nvidia', type=Path, metavar='FICHEIRO',
                        help='consulta guardada NVIDIA; distribuição separada')
    parser.add_argument('--telemetry', type=Path, metavar='FICHEIRO',
                        help='observação guardada de VRAM livre NVIDIA')
    parser.add_argument('--format', choices=('text', 'json'), default='text')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args()
    try:
        adapter = read_regular_file(args.adapter, MAX_ADAPTER)
        # Rejeitar descritor inválido antes de abrir o segundo documento.
        validate_adapter(decode(adapter, MAX_ADAPTER))
        inventory = read_regular_file(args.inventory, hw.MAX_INPUT)
        nvidia = (read_regular_file(args.nvidia, nv.NVIDIA_MAX_INPUT)
                  if args.nvidia is not None else None)
        telemetry = (read_regular_file(args.telemetry, nt.MAX_OUTPUT)
                     if args.telemetry is not None else None)
        payload = parse_report(adapter, inventory, inventory_kind=args.inventory_kind,
                               output_format=args.format, nvidia_payload=nvidia,
                               telemetry_payload=telemetry)
    except OSError:
        return report_error('Falha de leitura de documentos.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Documentos inválidos; diagnóstico não produzido.', 2)
    return publish(payload, args.output)


if __name__ == '__main__':
    exit_cli(main())
