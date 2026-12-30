"""Comparar exportações A2 próprias guardadas, sem recuperar dados originais."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import a2_process_limits as process
    from . import hardware_compare
    from .a2_resource_changes import (compare_resources, difference, metric_fields,
                                      render_changes, section_state)
    from .a2_verify import verify_json, verified_zip_model, MAX_PACKAGE_BYTES
    from .cli_exit import exit_cli, report_error
    from .workspace_output import publish
    from .local_input import read_regular_file
    from .queue_summary import STATES
else:
    import a2_process_limits as process
    import hardware_compare
    from a2_resource_changes import (compare_resources, difference, metric_fields,
                                     render_changes, section_state)
    from a2_verify import verify_json, verified_zip_model, MAX_PACKAGE_BYTES
    from cli_exit import exit_cli, report_error
    from workspace_output import publish
    from local_input import read_regular_file
    from queue_summary import STATES

OPTIONAL = ('adapter', 'queue_summary', 'queue_comparison', 'exchange_summary', 'nvidia_summary')
QUEUE_METRICS = ('job_count', 'total_attempts', 'exhausted_queued',
                 'exhausted_interrupted', 'fifo_head_exhausted')
EXCHANGE_METRICS = ('pair_count', 'ok', 'rejected', 'request_payload_bytes',
                    'response_payload_bytes')
NVIDIA_METRICS = ('status', 'received_records', 'vram_known_records', 'driver_known_records')


def read_model(path, kind):
    if kind not in ('json', 'zip'):
        raise ValueError('Formato A2 não suportado.')
    payload = read_regular_file(path, MAX_PACKAGE_BYTES)
    return verify_json(payload) if kind == 'json' else verified_zip_model(payload)


def manifest_difference(previous, current):
    old = {entry['identifier']: entry['sha256'] for entry in previous['references']}
    new = {entry['identifier']: entry['sha256'] for entry in current['references']}
    common = old.keys() & new.keys()
    unchanged = sum(old[key] == new[key] for key in common)
    return {'previous_count': len(old), 'current_count': len(new),
            'added': len(new.keys() - old.keys()), 'removed': len(old.keys() - new.keys()),
            'changed': len(common) - unchanged, 'unchanged': unchanged}


def nvidia_distribution(previous, current):
    # Uma consulta falhada não significa ausência de dispositivos. Os zeros
    # referem-se só à multiplicidade de valores conhecidos nos registos recebidos.
    def buckets(summary):
        if summary is None or summary['received_records'] is None:
            return None
        return {row['vram_total_bytes']: row['records'] for row in summary['vram_distribution']}

    old, new = buckets(previous), buckets(current)
    sizes = sorted((old or {}).keys() | (new or {}).keys())
    return [{'vram_total_bytes': size,
             **difference(old.get(size, 0) if old is not None else None,
                          new.get(size, 0) if new is not None else None)}
            for size in sizes]


def compare_verified(previous, current, *, include_vram_distribution=False,
                     include_resource_changes=False):
    """Usar exclusivamente modelos já conferidos; não inferir uma história real."""
    if type(include_vram_distribution) is not bool:
        raise ValueError('Opção de distribuição inválida.')
    if type(include_resource_changes) is not bool:
        raise ValueError('Opção de comparação de recursos inválida.')
    result = {
        'schema_version': 1, 'comparison_scope': 'declared_export_projections',
        'chronology_verified': False, 'same_host_verified': False,
        'same_queue_verified': False, 'device_identity_verified': False,
        'content_verified': False, 'review_verified': False,
        'compute_capabilities_verified': False, 'execution_authorized': False,
        'manifest': manifest_difference(previous['references'], current['references']),
        'inventory_text_state': section_state(previous['inventory_summary'], current['inventory_summary']),
        'embedded_manifest_comparison_state': section_state(previous['comparison'], current['comparison']),
        'sections': {},
    }
    left, right = previous.get('inventory_details'), current.get('inventory_details')
    if left is not None or right is not None:
        details = {'state': section_state(left, right), 'fields': None}
        if left is not None and right is not None:
            details['fields'] = hardware_compare.build_comparison(
                {'schema_version': 1, 'previous': left, 'current': right},
                input_kind='summary', include_vram_distribution=include_vram_distribution)
        result['inventory_details_comparison'] = details
    for key in OPTIONAL:
        old, new = previous.get(key), current.get(key)
        section = {'state': section_state(old, new)}
        if key == 'queue_summary':
            section['metrics'] = metric_fields(old, new, QUEUE_METRICS)
            section['counts'] = metric_fields(old['counts'] if old is not None else None,
                                              new['counts'] if new is not None else None, STATES)
        elif key == 'exchange_summary':
            section['metrics'] = metric_fields(old, new, EXCHANGE_METRICS)
        elif key == 'nvidia_summary':
            section['metrics'] = metric_fields(old, new, NVIDIA_METRICS)
            section['vram_distribution'] = nvidia_distribution(old, new)
        result['sections'][key] = section
    left, right = previous.get('resource_comparison'), current.get('resource_comparison')
    if include_resource_changes or left is not None or right is not None:
        result['sections']['resource_comparison'] = {'state': section_state(left, right)}
        if include_resource_changes:
            result['sections']['resource_comparison']['changes'] = compare_resources(left, right)
    left, right = previous.get('process_limits'), current.get('process_limits')
    if left is not None or right is not None:
        result['sections']['process_limits'] = {'state': section_state(left, right)}
        if include_resource_changes:
            result['sections']['process_limits']['changes'] = process.compare(left, right)
    return result


def compare_files(previous, current, *, previous_kind, current_kind,
                  include_vram_distribution=False, include_resource_changes=False):
    # Validar integralmente o anterior antes de abrir o atual. Não manter
    # os buffers de transporte após descodificar cada modelo.
    old = read_model(previous, previous_kind)
    new = read_model(current, current_kind)
    return compare_verified(old, new, include_vram_distribution=include_vram_distribution,
                            include_resource_changes=include_resource_changes)


LABELS = {'absent_both': 'ausente nos dois', 'added': 'projeção acrescentada',
          'removed': 'projeção omitida', 'unchanged': 'inalterado',
          'changed': 'alterado', 'unknown': 'desconhecido'}
SECTION_LABELS = {'adapter': 'Descritor de adaptador', 'queue_summary': 'Resumo da fila',
                  'queue_comparison': 'Comparação de fila incorporada',
                  'exchange_summary': 'Mensagens', 'nvidia_summary': 'NVIDIA'}
METRIC_LABELS = {
    'job_count': 'Tarefas', 'total_attempts': 'Tentativas',
    'exhausted_queued': 'Em espera, esgotadas', 'exhausted_interrupted': 'Interrompidas, esgotadas',
    'fifo_head_exhausted': 'Cabeça FIFO esgotada', 'queued': 'Em espera',
    'running': 'Em execução declarada', 'succeeded': 'Concluídas', 'failed': 'Falhadas',
    'cancelled': 'Canceladas', 'interrupted': 'Interrompidas',
    'pair_count': 'Pares', 'ok': 'Aceites', 'rejected': 'Rejeitados',
    'request_payload_bytes': 'Bytes de pedidos', 'response_payload_bytes': 'Bytes de respostas',
    'status': 'Estado da consulta', 'received_records': 'Registos recebidos',
    'vram_known_records': 'Registos com VRAM conhecida', 'driver_known_records': 'Registos com driver conhecido',
}
STATUS_LABELS = {'observed': 'observado', 'partial': 'parcial', 'unavailable': 'indisponível',
                 'unsupported': 'não suportado', 'invalid': 'inválido'}


def display(value):
    if value is None:
        return 'desconhecido'
    if type(value) is bool:
        return 'sim' if value else 'não'
    if type(value) is str:
        return STATUS_LABELS[value]
    return str(value)


def metric_line(label, values):
    suffix = f"; diferença {values['delta']:+d}" if values['delta'] is not None else ''
    return (f"  {label}: {display(values['previous'])} / {display(values['current'])} "
            f"[{LABELS[values['state']]}{suffix}]")


def render_text(report):
    manifest = report['manifest']
    lines = ['Comparação declarativa de exportações A2 — anterior / atual',
             'Manifesto: {previous_count} / {current_count}; acrescentadas {added}, '
             'omitidas {removed}, alteradas {changed}, inalteradas {unchanged}.'.format(**manifest),
             'Texto do inventário: ' + LABELS[report['inventory_text_state']],
             'Comparação de manifestos incorporada: ' + LABELS[report['embedded_manifest_comparison_state']]]
    if 'inventory_details_comparison' in report:
        details = report['inventory_details_comparison']
        lines.append('Inventário estruturado: ' + LABELS[details['state']])
        if details['fields'] is not None:
            lines.extend(hardware_compare.render_text(details['fields']).rstrip().splitlines())
        else:
            lines.append('  Comparação de campos indisponível: falta uma projeção estruturada.')
    for key in OPTIONAL:
        section = report['sections'][key]
        lines.append(SECTION_LABELS[key] + ': ' + LABELS[section['state']])
        for group in ('metrics', 'counts'):
            for metric in sorted(section.get(group, {})):
                lines.append(metric_line(METRIC_LABELS[metric], section[group][metric]))
        for row in section.get('vram_distribution', []):
            lines.append(metric_line(f"VRAM reportada {row['vram_total_bytes']} bytes (registos)", row))
    if 'resource_comparison' in report['sections']:
        lines.append('Comparação de recursos: ' +
                     LABELS[report['sections']['resource_comparison']['state']])
        if 'changes' in report['sections']['resource_comparison']:
            lines.extend(render_changes(report['sections']['resource_comparison']['changes']))
    if 'process_limits' in report['sections']:
        limits = report['sections']['process_limits']
        lines.append('Limites declarados do processo — ' + LABELS[limits['state']])
        if 'changes' in limits:
            lines.extend(process.render_changes(limits['changes']))
    lines.extend(('', 'A ordem é declarada pelo operador. Identidade, cronologia, hardware,',
                  'conteúdo, revisão e capacidade de cálculo não verificados.',
                  'Não reconstitui tarefas, dispositivos ou frames; não autoriza execução.'))
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--previous-kind', choices=('json', 'zip'), required=True)
    parser.add_argument('--current-kind', choices=('json', 'zip'), required=True)
    parser.add_argument('--format', choices=('json', 'text'), default='json')
    parser.add_argument('--include-vram-distribution', action='store_true',
                        help='comparar VRAM do inventário geral quando ambas as projeções existem')
    parser.add_argument('--resource-changes', dest='include_resource_changes', action='store_true',
                        help='detalhar variações de pedidos e observações já guardados em A2')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        model = compare_files(args.previous, args.current, previous_kind=args.previous_kind,
                              current_kind=args.current_kind,
                              include_vram_distribution=args.include_vram_distribution,
                              include_resource_changes=args.include_resource_changes)
        output = (render_text(model) if args.format == 'text' else
                  json.dumps(model, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Exportações A2 inválidas ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
