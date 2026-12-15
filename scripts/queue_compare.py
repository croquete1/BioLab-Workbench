"""Comparar duas descrições guardadas da fila, sem identidade real verificada."""
import argparse
import json
from pathlib import Path

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
    from .local_input import read_regular_file
    from .queue_summary import MAX_QUEUE_INPUT, STATES, decode_snapshot, summarize_queue
else:
    from cli_exit import exit_cli, report_error, write_output
    from local_input import read_regular_file
    from queue_summary import MAX_QUEUE_INPUT, STATES, decode_snapshot, summarize_queue


def compare_snapshots(previous, current):
    """Validar os dois contratos antes de comparar os registos declarados."""
    previous_summary = summarize_queue(previous)
    current_summary = summarize_queue(current)
    old_jobs, new_jobs = previous['jobs'], current['jobs']
    pairs = {state: dict.fromkeys(STATES, 0) for state in STATES}
    only_previous = dict.fromkeys(STATES, 0)
    only_current = dict.fromkeys(STATES, 0)
    conflicts_previous = dict.fromkeys(STATES, 0)
    conflicts_current = dict.fromkeys(STATES, 0)
    matched = state_changed = increased = decreased = unchanged = conflicts = 0

    # Ambos os lados estão validados e ordenados por ID. Comparação linear,
    # sem índice adicional e sem interpretar estados como transições reais.
    i = j = 0
    while i < len(old_jobs) and j < len(new_jobs):
        old, new = old_jobs[i], new_jobs[j]
        if old['id'] < new['id']:
            only_previous[old['state']] += 1
            i += 1
            continue
        if new['id'] < old['id']:
            only_current[new['state']] += 1
            j += 1
            continue
        i += 1
        j += 1
        if old['key'] != new['key'] or old['adapter_id'] != new['adapter_id']:
            conflicts += 1
            conflicts_previous[old['state']] += 1
            conflicts_current[new['state']] += 1
            continue
        matched += 1
        pairs[old['state']][new['state']] += 1
        state_changed += int(old['state'] != new['state'])
        if new['attempts'] > old['attempts']:
            increased += 1
        elif new['attempts'] < old['attempts']:
            decreased += 1
        else:
            unchanged += 1
    for index in range(i, len(old_jobs)):
        only_previous[old_jobs[index]['state']] += 1
    for index in range(j, len(new_jobs)):
        only_current[new_jobs[index]['state']] += 1

    return {
        'schema_version': 1,
        'comparison_scope': 'declared_id_key_adapter',
        'same_queue_verified': False,
        'chronology_verified': False,
        'execution_authorized': False,
        'review_verified': False,
        'previous': previous_summary,
        'current': current_summary,
        'matched': matched,
        'state_changed': state_changed,
        'state_unchanged': matched - state_changed,
        'attempts_increased': increased,
        'attempts_decreased': decreased,
        'attempts_unchanged': unchanged,
        'identity_conflicts': conflicts,
        'only_previous': only_previous,
        'only_current': only_current,
        'conflicts_previous': conflicts_previous,
        'conflicts_current': conflicts_current,
        'state_pairs': pairs,
    }


def parse_comparison(previous, current):
    try:
        return compare_snapshots(decode_snapshot(previous), decode_snapshot(current))
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Descrições de fila inválidas ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True, metavar='FICHEIRO')
    parser.add_argument('--current', type=Path, required=True, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        previous = read_regular_file(args.previous, MAX_QUEUE_INPUT)
        # Rejeitar um lado inválido antes de aceder ao segundo ficheiro.
        old = decode_snapshot(previous)
        summarize_queue(old)
        current = read_regular_file(args.current, MAX_QUEUE_INPUT)
        comparison = compare_snapshots(old, decode_snapshot(current))
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Descrições de fila inválidas ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output((json.dumps(comparison, sort_keys=True, separators=(',', ':'),
                                   allow_nan=False) + '\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
