"""Prever a reabertura da fila v1 e conferir descrições locais sem abrir a fila."""
import argparse
import json
from pathlib import Path

from . import queue_compare, queue_summary
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .queue_aggregate_contract import validate_queue_summary
from .workspace_output import publish

MAX_REPORT_BYTES = 65_536
DIVERGENT = 3
GUARDS = ('snapshot_verified', 'same_queue_verified', 'chronology_verified',
          'recovery_verified', 'review_verified', 'execution_authorized')


def _expected(before: dict, jobs: list[dict]) -> dict:
    """A abertura preserva a fila de espera e os números de tentativa."""
    counts = before['counts'].copy()
    counts['interrupted'] += counts['running']
    counts['running'] = 0
    newly_exhausted = sum(job['state'] == 'running' and job['attempts'] == queue_summary.MAX_ATTEMPTS
                          for job in jobs)
    expected = dict(before, counts=counts,
                    exhausted_interrupted=before['exhausted_interrupted'] + newly_exhausted)
    validate_queue_summary(expected)
    return expected


def _differences(comparison: dict) -> dict:
    """Conservar divergências por tarefa, mesmo se as contagens totais coincidirem."""
    transitions = []
    for source, row in comparison['state_pairs'].items():
        target = 'interrupted' if source == 'running' else source
        for observed, count in row.items():
            if count and observed != target:
                transitions.append(dict(previous=source, expected=target,
                                        observed=observed, count=count))
    return {
        'missing': sum(comparison['only_previous'].values()),
        'added': sum(comparison['only_current'].values()),
        'identity_conflicts': comparison['identity_conflicts'],
        'attempts_increased': comparison['attempts_increased'],
        'attempts_decreased': comparison['attempts_decreased'],
        'unexpected_states': sum(item['count'] for item in transitions),
        'unexpected_transitions': transitions,
    }


def diagnose(before: dict, after: dict | None = None, *, synthetic: bool = False) -> dict:
    """Só aceitar descrições v1 completas. Nunca devolver os identificadores originais."""
    return _diagnose(before, queue_summary.summarize_queue(before), after, synthetic)


def _diagnose(before: dict, previous: dict, after: dict | None, synthetic: bool,
              recorded: dict | None = None) -> dict:
    if type(synthetic) is not bool:
        raise ValueError('Indicador sintético inválido.')
    observed = differences = None
    outcome = 'projection'
    if after is not None:
        observed = queue_summary.summarize_queue(after)
        comparison = queue_compare._compare_validated(before['jobs'], after['jobs'],
                                                      previous, observed)
        if recorded is not None:
            # Exigir igualdade tipada de todos os pares e contadores do relatório A2.
            if _canonical(comparison) != _canonical(recorded):
                raise ValueError('Comparação agregada incompatível.')
        differences = _differences(comparison)
        outcome = 'divergent' if any(differences.values()) else 'consistent'
    expected = _expected(previous, before['jobs'])
    if outcome == 'consistent' and observed != expected:
        raise ValueError('Projeção de fila incoerente.')
    return {
        'schema_version': 1, 'scope': 'declared_queue_reopening', 'synthetic': synthetic,
        'outcome': outcome, 'before': previous, 'expected': expected, 'observed': observed,
        'differences': differences, **dict.fromkeys(GUARDS, False),
    }


def _read(path: Path) -> dict:
    value = queue_summary.decode_snapshot(read_regular_file(path, queue_summary.MAX_QUEUE_INPUT))
    # Um segundo documento JSON nulo não representa a ausência de --after.
    if type(value) is not dict:
        raise ValueError('Descrição de fila inválida.')
    return value


def read_diagnosis(before_path: Path, after_path: Path | None, *, synthetic: bool,
                   recorded: dict | None = None) -> dict:
    if recorded is not None and after_path is None:
        raise ValueError('A comparação A2 exige as duas descrições.')
    before = _read(before_path)
    previous = queue_summary.summarize_queue(before)
    after = _read(after_path) if after_path is not None else None
    return _diagnose(before, previous, after, synthetic, recorded)


def _canonical(data: dict) -> str:
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':'))


def render(result: dict, kind: str) -> bytes:
    if kind == 'html':
        from .queue_recovery_html import render_html
        output = render_html(result)
    elif kind == 'json':
        output = _canonical(result) + '\n'
    else:
        raise ValueError('Formato desconhecido.')
    payload = output.encode('utf-8')
    if len(payload) > MAX_REPORT_BYTES:
        raise ValueError('Relatório demasiado extenso.')
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--before', required=True, type=Path, help='descrição v1 antes de reabrir')
    parser.add_argument('--after', type=Path, help='descrição v1 imediatamente após reabrir')
    parser.add_argument('--format', choices=('json', 'html'), default='json')
    parser.add_argument('--synthetic', action='store_true', help='identificar exemplo fictício')
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    destination.add_argument('--verify', type=Path, metavar='RELATÓRIO',
                             help='recalcular e comparar o mesmo formato, sem abrir o HTML')
    args = parser.parse_args(argv)
    try:
        result = read_diagnosis(args.before, args.after, synthetic=args.synthetic)
        payload = render(result, args.format)
        if args.verify is not None:
            if read_regular_file(args.verify, MAX_REPORT_BYTES) != payload:
                return report_error('O relatório difere do cálculo com estas entradas.', 2)
            message = {'projection': 'Projeção reproduzida, sem leitura posterior.',
                       'consistent': 'Relatório reproduzido. Descrições compatíveis com a previsão.',
                       'divergent': 'Relatório reproduzido. Há divergências face à previsão.'}
            status = write_output((message[result['outcome']] + '\n').encode('utf-8'))
        else:
            status = publish(payload, args.output)
    except OSError:
        return report_error('Falha de leitura local.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Descrição ou relatório inválido.', 2)
    if status:
        return status
    return DIVERGENT if result['outcome'] == 'divergent' else 0


if __name__ == '__main__':
    exit_cli(main())
