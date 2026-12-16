"""Limites necessários das tentativas de comparações agregadas de filas.

Recebe uma comparação já validada estruturalmente. Não reconstitui snapshots,
não prova que existe uma atribuição de tentativas que satisfaça todos os dados.
"""
if __package__:
    from .panel_contract import require
    from .queue_summary import MAX_ATTEMPTS, NEEDS_ATTEMPT, STATES
else:
    from panel_contract import require
    from queue_summary import MAX_ATTEMPTS, NEEDS_ATTEMPT, STATES


def group_bounds(summary, state, size):
    """Limites da soma de tentativas de um subconjunto de registos do estado."""
    total = summary['counts'][state]
    minimum = int(state in NEEDS_ATTEMPT)
    if state not in ('queued', 'interrupted'):
        return size * minimum, size * MAX_ATTEMPTS
    exhausted = summary['exhausted_' + state]
    # Sem identidades não sabemos quais dos esgotados estão no subconjunto.
    least = max(0, exhausted - (total - size))
    most = min(exhausted, size)
    return (size * minimum + least * (MAX_ATTEMPTS - minimum),
            size * (MAX_ATTEMPTS - 1) + most)


def matched_bounds(comparison, side):
    summary = comparison[side]
    matched_min = matched_max = unmatched_min = unmatched_max = 0
    for state in STATES:
        unmatched = (comparison['only_' + side][state]
                     + comparison['conflicts_' + side][state])
        matched = summary['counts'][state] - unmatched
        low, high = group_bounds(summary, state, matched)
        matched_min += low
        matched_max += high
        low, high = group_bounds(summary, state, unmatched)
        unmatched_min += low
        unmatched_max += high
    total = summary['total_attempts']
    return max(matched_min, total - unmatched_max), min(matched_max, total - unmatched_min)


def validate_attempt_consistency(comparison):
    """Rejeitar contradições adicionais após a validação de estrutura/conservação."""
    old_min, old_max = matched_bounds(comparison, 'previous')
    new_min, new_max = matched_bounds(comparison, 'current')
    inc = comparison['attempts_increased']
    dec = comparison['attempts_decreased']
    ceiling = comparison['matched'] * MAX_ATTEMPTS
    # Cada aumento necessita de pelo menos uma tentativa no lado atual
    # e de pelo menos uma unidade livre no anterior; inverso para diminuição.
    old_min, old_max = max(old_min, dec), min(old_max, ceiling - inc)
    new_min, new_max = max(new_min, inc), min(new_max, ceiling - dec)
    require(old_min <= old_max and new_min <= new_max)

    # Cada aumento contribui +1..MAX_ATTEMPTS; cada diminuição -MAX_ATTEMPTS..-1.
    # A diferença observada nos totais inclui também registos não correspondentes,
    # pelo que primeiro os isolámos através dos limites por estado/exaustão.
    delta_min = max(new_min - old_max, inc - dec * MAX_ATTEMPTS)
    delta_max = min(new_max - old_min, inc * MAX_ATTEMPTS - dec)
    require(delta_min <= delta_max)
