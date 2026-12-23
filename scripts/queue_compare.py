"""Comparar duas descrições guardadas da fila, sem identidade real verificada."""
import argparse
import json
from bisect import bisect_left
from operator import itemgetter
from pathlib import Path

if __package__:
    from .workspace_output import publish
    from .cli_exit import exit_cli, report_error
    from .local_input import read_regular_file
    from .queue_summary import MAX_QUEUE_INPUT, STATES, decode_snapshot, summarize_queue
else:
    from workspace_output import publish
    from cli_exit import exit_cli, report_error
    from local_input import read_regular_file
    from queue_summary import MAX_QUEUE_INPUT, STATES, decode_snapshot, summarize_queue


_ID = itemgetter('id')


def compare_snapshots(previous, current):
    """Validar os dois contratos antes de comparar os registos declarados."""
    previous_summary = summarize_queue(previous)
    current_summary = summarize_queue(current)
    return _compare_validated(previous['jobs'], current['jobs'], previous_summary,
                              current_summary)


def _compare_validated(old_jobs, new_jobs, previous_summary, current_summary):
    """Comparação interna: ambos os contratos já foram validados integralmente."""
    pairs = {state: dict.fromkeys(STATES, 0) for state in STATES}
    conflicts_previous = dict.fromkeys(STATES, 0)
    conflicts_current = dict.fromkeys(STATES, 0)
    matched = increased = decreased = conflicts = 0

    # Intervalos disjuntos não têm qualquer ID comum. As contagens de
    # ambos os snapshots já foram verificadas, mesmo neste caso.
    old_len, new_len = len(old_jobs), len(new_jobs)
    if (old_len and new_len and old_jobs[0]['id'] <= new_jobs[-1]['id']
            and new_jobs[0]['id'] <= old_jobs[-1]['id']):
        i = j = 0
        # Os IDs já foram validados como estritamente crescentes.
        # Saltar apenas prefixos sem correspondência; o ciclo principal
        # continua linear, incluindo intervalos densos e intercalados.
        if old_jobs[0]['id'] < new_jobs[0]['id']:
            i = bisect_left(old_jobs, new_jobs[0]['id'], key=_ID)
        elif new_jobs[0]['id'] < old_jobs[0]['id']:
            j = bisect_left(new_jobs, old_jobs[0]['id'], key=_ID)
        while i < old_len and j < new_len:
            old, new = old_jobs[i], new_jobs[j]
            old_id, new_id = old['id'], new['id']
            if old_id < new_id:
                i += 1
                continue
            if new_id < old_id:
                j += 1
                continue
            i += 1
            j += 1
            old_state, new_state = old['state'], new['state']
            if old['key'] != new['key'] or old['adapter_id'] != new['adapter_id']:
                conflicts += 1
                conflicts_previous[old_state] += 1
                conflicts_current[new_state] += 1
                continue
            matched += 1
            pairs[old_state][new_state] += 1
            old_attempts, new_attempts = old['attempts'], new['attempts']
            if new_attempts > old_attempts:
                increased += 1
            elif new_attempts < old_attempts:
                decreased += 1

    # A conservação por estado permite obter exclusivos sem percorrer
    # registos adicionais nem manter contadores de exclusivos no ciclo.
    # O custo desta redução depende apenas dos seis estados fixos.
    only_previous = previous_summary['counts'].copy()
    only_current = current_summary['counts'].copy()
    state_unchanged = 0
    if matched + conflicts == 1:
        # Só houve um ID comum: os estados da última igualdade já estão
        # disponíveis. Evitar reduzir a matriz inteira no caso unitário.
        only_previous[old_state] -= 1
        only_current[new_state] -= 1
        state_unchanged = int(matched == 1 and old_state == new_state)
    elif matched or conflicts:
        for state, row in pairs.items():
            state_unchanged += row[state]
            only_previous[state] -= sum(row.values()) + conflicts_previous[state]
            only_current[state] -= conflicts_current[state]
            for target, total in row.items():
                only_current[target] -= total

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
        'state_changed': matched - state_unchanged,
        'state_unchanged': state_unchanged,
        'attempts_increased': increased,
        'attempts_decreased': decreased,
        'attempts_unchanged': matched - increased - decreased,
        'identity_conflicts': conflicts,
        'only_previous': only_previous,
        'only_current': only_current,
        'conflicts_previous': conflicts_previous,
        'conflicts_current': conflicts_current,
        'state_pairs': pairs,
    }


def parse_comparison(previous, current):
    try:
        old = decode_snapshot(previous)
        old_summary = summarize_queue(old)
        new = decode_snapshot(current)
        new_summary = summarize_queue(new)
        return _compare_validated(old['jobs'], new['jobs'], old_summary, new_summary)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Descrições de fila inválidas ou incoerentes.') from error


def read_comparison(previous_path, current_path):
    """Validar cada ficheiro uma vez, sem conservar os buffers JSON brutos.

    A validação anterior termina antes de abrir o segundo caminho. Só as
    estruturas decodificadas e os agregados entram na comparação.
    """
    old = decode_snapshot(read_regular_file(previous_path, MAX_QUEUE_INPUT))
    old_summary = summarize_queue(old)
    new = decode_snapshot(read_regular_file(current_path, MAX_QUEUE_INPUT))
    new_summary = summarize_queue(new)
    return _compare_validated(old['jobs'], new['jobs'], old_summary, new_summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True, metavar='FICHEIRO')
    parser.add_argument('--current', type=Path, required=True, metavar='FICHEIRO')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        comparison = read_comparison(args.previous, args.current)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Descrições de fila inválidas ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish((json.dumps(comparison, sort_keys=True, separators=(',', ':'),
                               allow_nan=False) + '\n').encode('utf-8'), args.output)


if __name__ == '__main__':
    exit_cli(main())
