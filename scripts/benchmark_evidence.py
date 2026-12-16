"""Contextualizar benchmarks guardados com observações declaradas de hardware.

Não recolhe observações, inicia benchmarks ou confirma a cronologia.
"""
import argparse
import json
from pathlib import Path

from . import benchmark_suite, hardware_compare, hardware_summary, nvidia_summary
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


def decode(payload, limit):
    require(len(payload) <= limit)
    return json.loads(payload.decode('utf-8'), object_pairs_hook=hardware_summary.unique_object,
                      parse_constant=hardware_summary.reject_constant)


def read_document(path, limit):
    return decode(read_regular_file(path, limit), limit)


def read_observation(path, kind, nvidia_path):
    raw = read_document(path, hardware_summary.MAX_INPUT)
    if kind == 'inventory':
        inventory = hardware_summary.validate_inventory(raw)
    elif kind == 'summary':
        inventory = hardware_summary.validate_summary(raw)
    else:
        raise ValueError('Tipo de inventário não suportado.')
    nvidia = (nvidia_summary.project(read_document(nvidia_path, nvidia_summary.NVIDIA_MAX_INPUT))
              if nvidia_path is not None else None)
    return {'inventory': inventory, 'nvidia': nvidia}


def validate_observation(data):
    fields(data, OBSERVATION_FIELDS)
    hardware_summary.validate_summary(data['inventory'])
    if data['nvidia'] is not None:
        nvidia_summary.validate_summary(data['nvidia'])


def validate_evidence(data):
    fields(data, FIELDS)
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['scope'] == SCOPE)
    for flag in FLAGS:
        require(data[flag] is False)
    benchmark_suite.validate_report(data['benchmark'])
    validate_observation(data['before'])
    validate_observation(data['after'])
    require((data['before']['nvidia'] is None) == (data['after']['nvidia'] is None))
    return data


def assemble(benchmark, before, after, *, inventory_kind, nvidia_before=None, nvidia_after=None):
    require((nvidia_before is None) == (nvidia_after is None))
    measured = read_document(benchmark, benchmark_suite.MAX_REPORT)
    benchmark_suite.validate_report(measured)
    left = read_observation(before, inventory_kind, nvidia_before)
    right = read_observation(after, inventory_kind, nvidia_after)
    return validate_evidence({'schema_version': 1, 'scope': SCOPE, 'benchmark': measured,
                              'before': left, 'after': right, **dict.fromkeys(FLAGS, False)})


def read_evidence(path):
    return validate_evidence(read_document(path, MAX_EVIDENCE))


def compare_nvidia(previous, current):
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


def compare_observations(previous, current):
    inventory = hardware_compare.build_comparison(
        {'schema_version': 1, 'previous': previous['inventory'], 'current': current['inventory']},
        input_kind='summary')
    return {'inventory': inventory, 'nvidia': compare_nvidia(previous['nvidia'], current['nvidia'])}


def compare_evidence(previous, current):
    validate_evidence(previous)
    validate_evidence(current)
    measurements = benchmark_suite.compare_reports(previous['benchmark'], current['benchmark'])
    # Comparar os dois pares em separado. Não misturar fases nem inferir
    # que alterações de recursos explicam diferenças de desempenho.
    return {'schema_version': 1, 'scope': SCOPE, **dict.fromkeys(FLAGS, False),
            'measurements': measurements,
            'previous_session': compare_observations(previous['before'], previous['after']),
            'current_session': compare_observations(current['before'], current['after']),
            'between_before': compare_observations(previous['before'], current['before']),
            'between_after': compare_observations(previous['after'], current['after'])}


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
    verify = commands.add_parser('verify', help='conferir o documento guardado')
    verify.add_argument('input', type=Path)
    compare = commands.add_parser('compare', help='comparar duas sessões declaradas')
    compare.add_argument('previous', type=Path)
    compare.add_argument('current', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'assemble':
            output = encode(assemble(args.benchmark, args.before, args.after,
                                     inventory_kind=args.inventory_kind,
                                     nvidia_before=args.nvidia_before, nvidia_after=args.nvidia_after))
        elif args.command == 'verify':
            read_evidence(args.input)
            output = ('Evidência declarativa coerente; origem, cronologia, identidade e capacidade '
                      'não verificadas.\n').encode('utf-8')
        else:
            previous = read_evidence(args.previous)
            current = read_evidence(args.current)
            output = encode(compare_evidence(previous, current), MAX_COMPARISON)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Evidência de benchmark inválida ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(output)


if __name__ == '__main__':
    exit_cli(main())
