"""Contextualizar benchmarks guardados com observações declaradas de hardware.

Não recolhe observações, inicia benchmarks ou confirma a cronologia.
"""
import argparse
import json
from pathlib import Path

from . import benchmark_suite, hardware_compare, hardware_summary, nvidia_summary, nvidia_telemetry
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .panel_contract import fields, require

MAX_EVIDENCE = 256 * 1024
MAX_COMPARISON = 512 * 1024
SCOPE = 'operator_associated_observations'
FLAGS = ('same_host_verified', 'chronology_verified', 'revision_verified',
         'compute_capabilities_verified', 'measurement_causality_verified')
FIELDS = {'schema_version', 'scope', 'benchmark', 'before', 'after', *FLAGS}
OBSERVATION_FIELDS = {'inventory', 'nvidia'}
TELEMETRY_FIELDS = {'before', 'after'}


def decode(payload, limit):
    require(len(payload) <= limit)
    return json.loads(payload.decode('utf-8'), object_pairs_hook=hardware_summary.unique_object,
                      parse_constant=hardware_summary.reject_constant)


def read_document(path, limit):
    return decode(read_regular_file(path, limit), limit)


def _check_inventory_kind(kind):
    if type(kind) is not str or kind not in ('inventory', 'summary'):
        raise ValueError('Tipo de inventário não suportado.')


def _check_distribution_option(value):
    if type(value) is not bool:
        raise ValueError('Opção de distribuição inválida.')


def read_observation(path, kind, nvidia_path):
    _check_inventory_kind(kind)
    raw = read_document(path, hardware_summary.MAX_INPUT)
    if kind == 'inventory':
        inventory = hardware_summary.validate_inventory(raw)
    else:
        inventory = hardware_summary.validate_summary(raw)
    nvidia = (nvidia_summary.project(read_document(nvidia_path, nvidia_summary.NVIDIA_MAX_INPUT))
              if nvidia_path is not None else None)
    return {'inventory': inventory, 'nvidia': nvidia}


def validate_observation(data):
    fields(data, OBSERVATION_FIELDS)
    hardware_summary.validate_summary(data['inventory'])
    if data['nvidia'] is not None:
        nvidia_summary.validate_summary(data['nvidia'])


def validate_evidence(data):
    _validate_evidence(data)
    return data


def _validate_evidence(data):
    """Conservar a matriz validada para a comparação, sem alterar a API pública."""
    require(type(data) is dict)
    version = data.get('schema_version')
    require(type(version) is int and version in (1, 2))
    fields(data, FIELDS if version == 1 else FIELDS | {'telemetry'})
    require(data['scope'] == SCOPE)
    for flag in FLAGS:
        require(data[flag] is False)
    measured = benchmark_suite.validate_report(data['benchmark'])
    _validate_context(data, version)
    return measured


def _validate_context(data, version):
    """Conferir observações e telemetria após validar a matriz de benchmark."""
    validate_observation(data['before'])
    validate_observation(data['after'])
    require((data['before']['nvidia'] is None) == (data['after']['nvidia'] is None))
    if version == 2:
        fields(data['telemetry'], TELEMETRY_FIELDS)
        for phase in ('before', 'after'):
            nvidia_telemetry.validate_report(data['telemetry'][phase])


def assemble(benchmark, before, after, *, inventory_kind, nvidia_before=None, nvidia_after=None,
             telemetry_before=None, telemetry_after=None):
    _check_inventory_kind(inventory_kind)
    require((nvidia_before is None) == (nvidia_after is None))
    require((telemetry_before is None) == (telemetry_after is None))
    measured = read_document(benchmark, benchmark_suite.MAX_REPORT)
    benchmark_suite.validate_report(measured)
    left = read_observation(before, inventory_kind, nvidia_before)
    validate_observation(left)
    right = read_observation(after, inventory_kind, nvidia_after)
    validate_observation(right)
    require((left['nvidia'] is None) == (right['nvidia'] is None))
    data = {'schema_version': 1, 'scope': SCOPE, 'benchmark': measured,
            'before': left, 'after': right, **dict.fromkeys(FLAGS, False)}
    if telemetry_before is not None:
        # Validar o contrato anterior antes de abrir o segundo ficheiro.
        # Um JSON sintaticamente válido pode declarar uma observação inválida.
        previous = nvidia_telemetry.validate_report(
            read_document(telemetry_before, nvidia_telemetry.MAX_OUTPUT))
        current = nvidia_telemetry.validate_report(
            read_document(telemetry_after, nvidia_telemetry.MAX_OUTPUT))
        data['schema_version'] = 2
        data['telemetry'] = {'before': previous, 'after': current}
        fields(data['telemetry'], TELEMETRY_FIELDS)
    # O envelope foi construído aqui; matriz, observações e par opcional
    # já foram conferidos. A fronteira pública de leitura mantém-se integral.
    return data


def read_evidence(path):
    return validate_evidence(read_document(path, MAX_EVIDENCE))


def compare_nvidia(previous, current):
    """Comparar projeções declaradas só após validar ambos os contratos."""
    for observation in (previous, current):
        if observation is not None:
            nvidia_summary.validate_summary(observation)
    return _compare_validated_nvidia(previous, current)


def _compare_validated_nvidia(previous, current):
    if previous is None or current is None:
        presence = ('absent_both' if previous is None and current is None
                    else 'added' if previous is None else 'removed')
    else:
        presence = 'present_both'
    metrics = {key: hardware_compare.compare_value(
        previous[key] if previous is not None else None,
        current[key] if current is not None else None)
        for key in ('status', *nvidia_summary.COUNTS)}

    def buckets(summary):
        if summary is None or summary['received_records'] is None:
            return None
        return {entry['vram_total_bytes']: entry['records']
                for entry in summary['vram_distribution']}

    old, new = buckets(previous), buckets(current)
    distribution = [{'vram_total_bytes': size,
                     **hardware_compare.compare_value(old.get(size, 0) if old is not None else None,
                                                      new.get(size, 0) if new is not None else None)}
                    for size in sorted((old or {}).keys() | (new or {}).keys())]
    return {'presence': presence, 'metrics': metrics, 'vram_distribution': distribution}


def compare_observations(previous, current, *, include_vram_distribution=False):
    """Fronteira pública: conferir envelopes, inventários e projeções NVIDIA."""
    _check_distribution_option(include_vram_distribution)
    fields(previous, OBSERVATION_FIELDS)
    fields(current, OBSERVATION_FIELDS)
    inventory = hardware_compare.build_comparison(
        {'schema_version': 1, 'previous': previous['inventory'], 'current': current['inventory']},
        input_kind='summary', include_vram_distribution=include_vram_distribution)
    return {'inventory': inventory, 'nvidia': compare_nvidia(previous['nvidia'], current['nvidia'])}


def _compare_validated_observations(previous, current, *, include_vram_distribution):
    """Reutilizar os inventários validados no mesmo percurso de apresentação."""
    if type(include_vram_distribution) is not bool:
        raise ValueError('Opção de distribuição inválida.')
    old = hardware_compare._project_validated_inventory(
        previous['inventory'], include_vram_distribution=include_vram_distribution)
    new = hardware_compare._project_validated_inventory(
        current['inventory'], include_vram_distribution=include_vram_distribution)
    inventory = hardware_compare._compare_projected(
        old, new, include_vram_distribution=include_vram_distribution)
    return {'inventory': inventory, 'nvidia': _compare_validated_nvidia(previous['nvidia'], current['nvidia'])}


def telemetry_summary(report):
    """Fronteira pública: conferir o relatório antes da projeção marginal."""
    return _telemetry_summary_validated(nvidia_telemetry.validate_report(report))


def _telemetry_summary_validated(report):
    """Contagens e extremos com espaço auxiliar fixo, sem histogramas."""
    count = report['received_records']
    metrics = {}
    for key in nvidia_telemetry.METRICS:
        known = None if count is None else 0
        low = high = None
        if count is not None:
            for row in report['records']:
                value = row[key]
                if value is None:
                    continue
                known += 1
                if low is None or value < low:
                    low = value
                if high is None or value > high:
                    high = value
        metrics[key] = {'known_records': known,
                        'unknown_records': count - known if count is not None else None,
                        'minimum': low, 'maximum': high}
    return {'status': report['status'], 'received_records': count, 'metrics': metrics}


def compare_telemetry(previous, current):
    presence = ('absent_both' if previous is None and current is None else
                'added' if previous is None else 'removed' if current is None else 'present_both')
    return {'presence': presence, 'previous': previous, 'current': current}


def _prepare_evidence(data, *, include_vram_distribution):
    """Validar integralmente e conservar só os componentes da comparação."""
    measured = _validate_evidence(data)
    # Não conservar os registos gráficos brutos das duas sessões na CLI.
    # A projeção de cada observação é consumida por exatamente dois pares.
    observations = tuple(
        (hardware_compare._project_validated_inventory(
            data[phase]['inventory'], include_vram_distribution=include_vram_distribution is True),
         data[phase]['nvidia'])
        for phase in ('before', 'after'))
    if data['schema_version'] == 2:
        observations = tuple((*observation, _telemetry_summary_validated(data['telemetry'][phase]))
                             for phase, observation in zip(('before', 'after'), observations))
    return data['benchmark'], measured, observations


def compare_evidence(previous, current, *, include_vram_distribution=False):
    _check_distribution_option(include_vram_distribution)
    left = _prepare_evidence(previous, include_vram_distribution=include_vram_distribution)
    right = _prepare_evidence(current, include_vram_distribution=include_vram_distribution)
    return _compare_prepared(left, right, include_vram_distribution=include_vram_distribution)


def _compare_prepared(left, right, *, include_vram_distribution):
    previous, old_cases, old_observations = left
    current, new_cases, new_observations = right
    measurements = benchmark_suite._compare_validated_reports(
        previous, current, old_cases, new_cases)
    if type(include_vram_distribution) is not bool:
        raise ValueError('Opção de distribuição inválida.')
    observations = old_observations + new_observations
    has_telemetry = any(len(observation) == 3 for observation in observations)

    def compare(i, j):
        old_inventory, old_nvidia = observations[i][:2]
        new_inventory, new_nvidia = observations[j][:2]
        result = {'inventory': hardware_compare._compare_projected(
                      old_inventory, new_inventory, include_vram_distribution=include_vram_distribution),
                  'nvidia': _compare_validated_nvidia(old_nvidia, new_nvidia)}
        if has_telemetry:
            result['telemetry'] = compare_telemetry(
                observations[i][2] if len(observations[i]) == 3 else None,
                observations[j][2] if len(observations[j]) == 3 else None)
        return result

    # Comparar os quatro pares sem misturar fases nem inferir causalidade.
    return {'schema_version': 2 if has_telemetry else 1, 'scope': SCOPE,
            **dict.fromkeys(FLAGS, False),
            'measurements': measurements, 'previous_session': compare(0, 1),
            'current_session': compare(2, 3), 'between_before': compare(0, 2),
            'between_after': compare(1, 3)}


def read_comparison(previous_path, current_path, *, include_vram_distribution=False):
    """Preparar o primeiro documento antes de ler o segundo, uma vez por lado."""
    _check_distribution_option(include_vram_distribution)
    left = _prepare_evidence(read_document(previous_path, MAX_EVIDENCE),
                             include_vram_distribution=include_vram_distribution)
    right = _prepare_evidence(read_document(current_path, MAX_EVIDENCE),
                              include_vram_distribution=include_vram_distribution)
    return _compare_prepared(left, right, include_vram_distribution=include_vram_distribution)


BENCHMARK_LABELS = {
    'input': 'Leitura limitada', 'exchange': 'Empacotamento de mensagens',
    'queue_compare': 'Comparação de filas', 'queue_validation': 'Validação de filas',
    'a2_export': 'Exportação A2', 'queue_matching': 'Correspondência de filas',
    'queue_pipeline': 'Percurso completo de comparação de filas',
    'a2_verify': 'Conferência integral A2',
}
OPERATION_LABELS = {
    'current': 'atual', 'retained': 'retenção original', 'pairwise': 'por par',
    'single_validation': 'validação única', 'uncached': 'sem cache',
    'cached': 'com cache', 'projected': 'projeção',
    'baseline': 'referência anterior', 'conservation': 'conservação de contagens',
    'borrowed': 'membros verificados reutilizados',
}
WORKLOAD_LABELS = {
    'size_bytes': 'entrada (bytes)', 'fragment_bytes': 'fragmento (bytes)',
    'calls_per_sample': 'chamadas por amostra', 'pairs': 'pares',
    'frame_bytes': 'frame (bytes)', 'envelope_bytes': 'envelope (bytes)',
    'jobs_per_snapshot': 'tarefas por snapshot', 'previous_bytes': 'anterior (bytes)',
    'current_bytes': 'atual (bytes)', 'jobs': 'tarefas',
    'distinct_adapters': 'adaptadores distintos', 'package_bytes': 'ZIP (bytes)',
    'samples': 'amostras', 'scenario': 'cenário',
    'previous_jobs': 'tarefas anteriores', 'current_jobs': 'tarefas atuais',
    'references_per_manifest': 'referências por manifesto', 'union_entries': 'entradas da união',
}
NVIDIA_LABELS = {'status': 'Estado', 'received_records': 'Registos recebidos',
                 'vram_known_records': 'Registos com VRAM conhecida',
                 'driver_known_records': 'Registos com driver conhecido'}
PRESENCE_LABELS = {'absent_both': 'ausente nos dois', 'added': 'acrescentada',
                   'removed': 'omitida', 'present_both': 'presente nos dois'}
PHASE_LABELS = {'previous_session': 'Sessão anterior: antes / depois',
                'current_session': 'Sessão atual: antes / depois',
                'between_before': 'Entre sessões: observações anteriores',
                'between_after': 'Entre sessões: observações posteriores'}


SCENARIO_LABELS = {
    'identical': 'idêntico', 'partial': 'sobreposição parcial', 'conflicts': 'conflitos',
    'disjoint': 'intervalos disjuntos', 'interleaved': 'IDs intercalados',
    'empty': 'segundo lado vazio',
}


def workload_text(workload):
    return '; '.join(f'{WORKLOAD_LABELS[key]}: ' +
                     (SCENARIO_LABELS[value] if key == 'scenario' else
                      str(value) if value is not None else 'sem fragmentação')
                     for key, value in sorted(workload.items()))


def measurement_text(values):
    parts = [f"mediana {values['median_ns']} ns"]
    if 'p95_ns' in values:
        parts.append(f"p95 {values['p95_ns']} ns")
    parts.append(f"pico rastreado {values['peak_traced_bytes']} bytes")
    return '; '.join(parts)


def context_text(context):
    env = context['environment']
    return (f"SHA declarado {context['revision_declared']}; "
            f"{env['implementation']} {env['python']}; {env['os']}; {env['machine']}")


TELEMETRY_LABELS = {
    'vram_total_bytes': 'VRAM total (bytes)',
    'vram_used_bytes': 'VRAM utilizada (bytes)',
    'vram_free_bytes': 'VRAM livre (bytes)',
    'temperature_celsius': 'Temperatura (°C)',
    'power_milliwatts': 'Potência reportada (mW)',
}


def telemetry_lines(comparison):
    lines = ['', 'Telemetria NVIDIA — ' + PRESENCE_LABELS[comparison['presence']]]
    for phase, label in (('previous', 'Anterior'), ('current', 'Atual')):
        data = comparison[phase]
        if data is None:
            lines.append(label + ': observação omitida.')
            continue
        def show(value):
            return 'desconhecido' if value is None else str(value)
        lines.append(label + ': ' + hardware_compare.display_value('status', data['status']) +
                     '; registos recebidos: ' + show(data['received_records']))
        for key in nvidia_telemetry.METRICS:
            metric = data['metrics'][key]
            lines.append('  ' + TELEMETRY_LABELS[key] +
                         ': conhecidos ' + show(metric['known_records']) +
                         '; desconhecidos ' + show(metric['unknown_records']) +
                         '; mínimo ' + show(metric['minimum']) +
                         '; máximo ' + show(metric['maximum']))
    lines.append('Extremos marginais; sem associação de dispositivos, energia ou causalidade.')
    return lines


def observation_lines(comparison):
    # Reutilizar os mesmos rótulos e estados do consumidor de inventários.
    lines = hardware_compare.render_text(comparison['inventory']).rstrip().splitlines()
    nvidia = comparison['nvidia']
    lines.extend(('', 'Consulta NVIDIA — ' + PRESENCE_LABELS[nvidia['presence']]))
    for key in ('status', *nvidia_summary.COUNTS):
        row = nvidia['metrics'][key]
        lines.append('  ' + NVIDIA_LABELS[key] + ': ' +
                     hardware_compare.display_value(key, row['previous']) + ' / ' +
                     hardware_compare.display_value(key, row['current']) +
                     ' [' + hardware_compare.CHANGE_LABELS[row['state']] + ']')
    for row in nvidia['vram_distribution']:
        lines.append(f"  VRAM reportada {row['vram_total_bytes']} bytes (registos): " +
                     hardware_compare.display_value('records', row['previous']) + ' / ' +
                     hardware_compare.display_value('records', row['current']) +
                     ' [' + hardware_compare.CHANGE_LABELS[row['state']] + ']')
    if 'telemetry' in comparison:
        lines.extend(telemetry_lines(comparison['telemetry']))
    return lines


def render_session(data, *, include_vram_distribution=False):
    _check_distribution_option(include_vram_distribution)
    cases = _validate_evidence(data)
    lines = ['Sessão de benchmark declarada — BioLab Workbench',
             context_text(data['benchmark']),
             'Associação pelo operador; cronologia, identidade e capacidade não verificadas.',
             'Picos de alocações rastreadas, não RSS; sem prova científica.', '']
    if data['benchmark']['suite'] != benchmark_suite.SUITE:
        lines.insert(1, 'Matriz: ' + data['benchmark']['suite'])
    for index, (workload, measured) in enumerate(cases, 1):
        name = data['benchmark']['cases'][index - 1]['benchmark']
        lines.append(f'{index}. {BENCHMARK_LABELS[name]} — {workload_text(workload)}')
        for operation, values in sorted(measured.items()):
            lines.append(f'  {OPERATION_LABELS[operation]}: {measurement_text(values)}')
    observations = _compare_validated_observations(
        data['before'], data['after'], include_vram_distribution=include_vram_distribution)
    if data['schema_version'] == 2:
        observations['telemetry'] = compare_telemetry(
            _telemetry_summary_validated(data['telemetry']['before']),
            _telemetry_summary_validated(data['telemetry']['after']))
    lines.extend(('', 'Observações antes / depois', *observation_lines(observations)))
    lines.extend(('', 'As observações não comprovam estabilidade durante a carga nem causalidade.'))
    return '\n'.join(lines) + '\n'


def render_comparison(data):
    measured = data['measurements']
    lines = ['Comparação de sessões declaradas — BioLab Workbench',
             'Anterior: ' + context_text(measured['previous']),
             'Atual: ' + context_text(measured['current']),
             'Rótulos de ambiente iguais: ' + ('sim' if measured['environment_labels_equal'] else 'não'),
             'Identidade, cronologia, revisão, causalidade e capacidade não verificadas.',
             'Não calcular uma aceleração global. Picos rastreados não são RSS.', '']
    if measured['suite'] != benchmark_suite.SUITE:
        lines.insert(1, 'Matriz: ' + measured['suite'])
    for index, case in enumerate(measured['cases'], 1):
        lines.append(f"{index}. {BENCHMARK_LABELS[case['benchmark']]} — {workload_text(case['workload'])}")
        for operation, values in sorted(case['operations'].items()):
            ratio = values['median_speedup']
            ratio_text = 'desconhecida' if ratio is None else f'{ratio:.6g}×'
            lines.append(f'  {OPERATION_LABELS[operation]}:')
            lines.append('    anterior: ' + measurement_text(values['previous']))
            lines.append('    atual: ' + measurement_text(values['current']))
            lines.append(f"    razão de medianas: {ratio_text}; "
                         f"diferença de pico {values['peak_change_bytes']:+d} bytes")
    for phase, label in PHASE_LABELS.items():
        lines.extend(('', label, *observation_lines(data[phase])))
    lines.extend(('', 'As diferenças de recursos não demonstram a causa das diferenças de desempenho.'))
    return '\n'.join(lines) + '\n'


def encode(data, limit=MAX_EVIDENCE):
    payload = (json.dumps(data, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    require(len(payload) <= limit)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pack = commands.add_parser('assemble', help='associar três documentos guardados')
    for name in ('benchmark', 'before', 'after'):
        pack.add_argument('--' + name, type=Path, required=True)
    pack.add_argument('--inventory-kind', choices=('inventory', 'summary'), required=True)
    pack.add_argument('--nvidia-before', type=Path)
    pack.add_argument('--nvidia-after', type=Path)
    pack.add_argument('--telemetry-before', type=Path)
    pack.add_argument('--telemetry-after', type=Path)
    verify = commands.add_parser('verify', help='conferir o documento guardado')
    verify.add_argument('input', type=Path)
    describe = commands.add_parser('describe', help='apresentar uma sessão validada em texto')
    describe.add_argument('input', type=Path)
    compare = commands.add_parser('compare', help='comparar duas sessões declaradas')
    compare.add_argument('previous', type=Path)
    compare.add_argument('current', type=Path)
    compare.add_argument('--format', choices=('json', 'text'), default='json')
    for command in (describe, compare):
        command.add_argument('--include-vram-distribution', action='store_true',
                             help='incluir distribuição VRAM do inventário geral')
    args = parser.parse_args()
    try:
        if args.command == 'assemble':
            output = encode(assemble(args.benchmark, args.before, args.after,
                                     inventory_kind=args.inventory_kind,
                                     nvidia_before=args.nvidia_before, nvidia_after=args.nvidia_after,
                                     telemetry_before=args.telemetry_before,
                                     telemetry_after=args.telemetry_after))
        elif args.command == 'verify':
            read_evidence(args.input)
            output = ('Evidência declarativa coerente; origem, cronologia, identidade e capacidade '
                      'não verificadas.\n').encode('utf-8')
        elif args.command == 'describe':
            output = render_session(read_document(args.input, MAX_EVIDENCE),
                                    include_vram_distribution=args.include_vram_distribution).encode('utf-8')
            require(len(output) <= MAX_COMPARISON)
        else:
            comparison = read_comparison(args.previous, args.current,
                                          include_vram_distribution=args.include_vram_distribution)
            output = (render_comparison(comparison).encode('utf-8') if args.format == 'text'
                      else encode(comparison, MAX_COMPARISON))
            require(len(output) <= MAX_COMPARISON)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Evidência de benchmark inválida ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(output)


if __name__ == '__main__':
    exit_cli(main())
