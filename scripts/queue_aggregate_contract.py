"""Limites necessários das tentativas de comparações agregadas de filas.

Centraliza os contratos de resumo e comparação. Não reconstitui snapshots,
não prova que existe uma atribuição de tentativas que satisfaça todos os dados.
"""
if __package__:
    from .panel_contract import count, fields, require
    from .queue_summary import MAX_ATTEMPTS, MAX_JOBS, NEEDS_ATTEMPT, STATES
else:
    from panel_contract import count, fields, require
    from queue_summary import MAX_ATTEMPTS, MAX_JOBS, NEEDS_ATTEMPT, STATES


SUMMARY_FLAGS = ('snapshot_verified', 'execution_authorized', 'review_verified')
SUMMARY_FIELDS = {'schema_version', 'job_count', 'counts', 'total_attempts',
                  'exhausted_queued', 'exhausted_interrupted', 'fifo_head_exhausted',
                  *SUMMARY_FLAGS}
COMPARISON_FLAGS = ('same_queue_verified', 'chronology_verified',
                    'execution_authorized', 'review_verified')
COMPARISON_COUNTS = ('matched', 'state_changed', 'state_unchanged', 'attempts_increased',
                     'attempts_decreased', 'attempts_unchanged', 'identity_conflicts')
STATE_MAPS = ('only_previous', 'only_current', 'conflicts_previous', 'conflicts_current')
COMPARISON_FIELDS = {'schema_version', 'comparison_scope', 'previous', 'current',
                     'state_pairs', *COMPARISON_FLAGS, *COMPARISON_COUNTS, *STATE_MAPS}


def version_and_flags(data, flags):
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    for flag in flags:
        require(data[flag] is False)


def state_counts(data, maximum):
    fields(data, set(STATES))
    for value in data.values():
        count(value, maximum)


def validate_queue_summary(data):
    fields(data, SUMMARY_FIELDS)
    version_and_flags(data, SUMMARY_FLAGS)
    jobs = data['job_count']
    count(jobs, MAX_JOBS)
    counts = data['counts']
    state_counts(counts, jobs)
    require(sum(counts.values()) == jobs)
    eq, ei = data['exhausted_queued'], data['exhausted_interrupted']
    count(eq, counts['queued'])
    count(ei, counts['interrupted'])
    head = data['fifo_head_exhausted']
    if not counts['queued']:
        require(head is None)
    else:
        require(type(head) is bool)
        require(not head or eq > 0)
        require(head or eq < counts['queued'])
    total = data['total_attempts']
    count(total, jobs * MAX_ATTEMPTS)
    # Os interrompidos esgotados já pertencem a NEEDS_ATTEMPT.
    minimum = sum(counts[state] for state in NEEDS_ATTEMPT)
    minimum += eq * MAX_ATTEMPTS + ei * (MAX_ATTEMPTS - 1)
    # Os queued/interrupted não esgotados têm no máximo MAX_ATTEMPTS-1.
    maximum = jobs * MAX_ATTEMPTS - counts['queued'] + eq - counts['interrupted'] + ei
    require(minimum <= total <= maximum)


def validate_comparison_structure(data):
    fields(data, COMPARISON_FIELDS)
    version_and_flags(data, COMPARISON_FLAGS)
    require(data['comparison_scope'] == 'declared_id_key_adapter')
    previous, current = data['previous'], data['current']
    validate_queue_summary(previous)
    validate_queue_summary(current)
    maximum = min(previous['job_count'], current['job_count'])
    for name in COMPARISON_COUNTS:
        count(data[name], maximum)
    for name in STATE_MAPS:
        state_counts(data[name], MAX_JOBS)
    matrix = data['state_pairs']
    fields(matrix, set(STATES))
    for row in matrix.values():
        state_counts(row, maximum)
    matched = sum(sum(row.values()) for row in matrix.values())
    unchanged = sum(matrix[state][state] for state in STATES)
    require(data['matched'] == matched and data['state_unchanged'] == unchanged)
    require(data['state_changed'] == matched - unchanged)
    require(sum(data[name] for name in ('attempts_increased', 'attempts_decreased',
                                        'attempts_unchanged')) == matched)
    for side in ('previous', 'current'):
        require(sum(data['conflicts_' + side].values()) == data['identity_conflicts'])
        for state in STATES:
            paired = (sum(matrix[state].values()) if side == 'previous'
                      else sum(row[state] for row in matrix.values()))
            require(paired + data['only_' + side][state] + data['conflicts_' + side][state]
                    == data[side]['counts'][state])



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


def _untracked_exhaustion_bounds(summary):
    # Só queued/interrupted têm contadores explícitos da exaustão.
    # Nos demais estados, limitar quantas tarefas podem ter MAX_ATTEMPTS
    # a partir do total, sem inventar a distribuição individual.
    counts = summary['counts']
    known = summary['exhausted_queued'] + summary['exhausted_interrupted']
    minimum = sum(group_bounds(summary, state, size)[0]
                  for state, size in counts.items())
    spare = summary['total_attempts'] - minimum
    positive = sum(counts[state] for state in ('running', 'succeeded', 'failed'))
    # As tarefas com mínimo 1 custam menos uma tentativa para esgotar.
    full_positive = min(positive, spare // (MAX_ATTEMPTS - 1))
    remaining = spare - full_positive * (MAX_ATTEMPTS - 1)
    maximum = full_positive + min(counts['cancelled'], remaining // MAX_ATTEMPTS)
    # Cada esgotado não indicado acrescenta uma unidade ao máximo
    # que todos os não esgotados poderiam contribuir.
    minimum = max(0, summary['total_attempts']
                  - summary['job_count'] * (MAX_ATTEMPTS - 1) - known)
    return minimum, maximum


def _matched_exhaustion_bounds(comparison, side):
    summary = comparison[side]
    low = high = unknown_matched = unknown_unmatched = 0
    for state, size in summary['counts'].items():
        unmatched = comparison['only_' + side][state] + comparison['conflicts_' + side][state]
        matched = size - unmatched
        if state in ('queued', 'interrupted'):
            exhausted = summary['exhausted_' + state]
            low += max(0, exhausted - unmatched)
            high += min(exhausted, matched)
        else:
            unknown_matched += matched
            unknown_unmatched += unmatched
    lower, upper = _untracked_exhaustion_bounds(summary)
    return low + max(0, lower - unknown_unmatched), high + min(upper, unknown_matched)


def _reachable_exhaustion_loss(comparison, side):
    # Uma tarefa esgotada só pode conservar MAX_ATTEMPTS num estado
    # de destino a que exista um par na matriz. Os estados sem contador
    # explícito têm uma capacidade conjunta limitada pelo total.
    other = 'current' if side == 'previous' else 'previous'
    source, target = comparison[side], comparison[other]
    tracked = ('queued', 'interrupted')
    minimum = {state: max(0, source['exhausted_' + state]
                          - comparison['only_' + side][state]
                          - comparison['conflicts_' + side][state])
               for state in tracked}
    if not any(minimum.values()):
        return 0
    matrix = comparison['state_pairs']
    unknown_upper = _untracked_exhaustion_bounds(target)[1]
    result = 0
    # Os dois conjuntos isolados e a sua união: não permitir que duas
    # origens contem a mesma capacidade de destino ou a mesma perda.
    for group in ((tracked[0],), (tracked[1],), tracked):
        needed = sum(minimum[state] for state in group)
        if needed == 0:
            continue
        reachable = {state: sum(matrix[s][state] if side == 'previous' else matrix[state][s]
                                for s in group) for state in STATES}
        capacity = sum(min(reachable[state], target['exhausted_' + state])
                       for state in tracked)
        capacity += min(unknown_upper, sum(reachable[state] for state in STATES
                                           if state not in tracked))
        result = max(result, needed - capacity)
    return result


def validate_exhaustion_consistency(comparison):
    # Entre correspondências, perder a exaustão exige uma diminuição;
    # ganhá-la exige um aumento. A mudança de estado não muda tentativas.
    old_min, old_max = _matched_exhaustion_bounds(comparison, 'previous')
    new_min, new_max = _matched_exhaustion_bounds(comparison, 'current')
    inc, dec = comparison['attempts_increased'], comparison['attempts_decreased']
    require(new_min - old_max <= inc and old_min - new_max <= dec)
    require(_reachable_exhaustion_loss(comparison, 'previous') <= dec)
    require(_reachable_exhaustion_loss(comparison, 'current') <= inc)
    # Se todas as correspondências conservam tentativas e sobra no máximo
    # um registo de cada lado, totais iguais fixam também as tentativas dos
    # exclusivos/conflitos (zero se um lado está vazio). Não existe outra
    # tarefa que possa compensar uma passagem pelo teto.
    old, new = comparison['previous'], comparison['current']
    matched = comparison['matched']
    # Quem já estava no teto não pode subir. O inverso vale para descidas.
    require(inc <= matched - old_min and dec <= matched - new_min)
    # Grupos disjuntos com a mesma pertença exigem mudanças distintas.
    # Separar a cabeça evita que uma troca de exaustão fique oculta no saldo.
    changes = []
    # As descrições ordenam as tarefas por ID. Se todas as queued
    # correspondem entre si, nenhuma entrou, saiu ou trocou de identidade:
    # a cabeça é a mesma, mesmo que outros estados tenham mudado.
    queued_pairs = comparison['state_pairs']['queued']['queued']
    if queued_pairs and queued_pairs == old['counts']['queued'] == new['counts']['queued']:
        old_head, new_head = old['fifo_head_exhausted'], new['fifo_head_exhausted']
        head = int(new_head) - int(old_head)
        changes.extend((head, new['exhausted_queued'] - old['exhausted_queued'] - head))
    interrupted = comparison['state_pairs']['interrupted']['interrupted']
    if interrupted == old['counts']['interrupted'] == new['counts']['interrupted']:
        changes.append(new['exhausted_interrupted'] - old['exhausted_interrupted'])
    require(inc >= sum(max(0, delta) for delta in changes))
    require(dec >= sum(max(0, -delta) for delta in changes))
    if (inc == dec == 0 and old['job_count'] - matched <= 1
            and new['job_count'] - matched <= 1
            and old['total_attempts'] == new['total_attempts']):
        old_low, old_high = _untracked_exhaustion_bounds(old)
        new_low, new_high = _untracked_exhaustion_bounds(new)
        old_known = old['exhausted_queued'] + old['exhausted_interrupted']
        new_known = new['exhausted_queued'] + new['exhausted_interrupted']
        require(max(old_known + old_low, new_known + new_low)
                <= min(old_known + old_high, new_known + new_high))


def minimum_extra(groups, amount, cost):
    """Menor custo de escolher amount pares; relaxa as outras direções."""
    buckets = [0, 0, 0]
    for old_floor, new_floor, size in groups:
        buckets[cost(old_floor, new_floor)] += size
    extra = 0
    for value, size in enumerate(buckets):
        chosen = min(amount, size)
        extra += chosen * value
        amount -= chosen
    return extra


def direction_bounds(comparison):
    """Condições necessárias dos pares, sem reconstruir tentativas individuais."""
    groups = [(int(old in NEEDS_ATTEMPT), int(new in NEEDS_ATTEMPT), size)
              for old, row in comparison['state_pairs'].items()
              for new, size in row.items() if size]
    inc = comparison['attempts_increased']
    dec = comparison['attempts_decreased']
    same = comparison['attempts_unchanged']
    old_floor = sum(old * size for old, new, size in groups)
    new_floor = sum(new * size for old, new, size in groups)

    # Uma diminuição exige old >= new + 1; uma igualdade exige
    # ambos >= max(old_floor, new_floor). Limites análogos para aumentos.
    # Minimizar cada parcela separadamente relaxa a escolha conjunta:
    # somá-las é seguro, mas não demonstra a existência de uma atribuição.
    old_min = (old_floor
               + minimum_extra(groups, dec, lambda old, new: max(0, new + 1 - old))
               + minimum_extra(groups, same, lambda old, new: max(0, new - old)))
    new_min = (new_floor
               + minimum_extra(groups, inc, lambda old, new: max(0, old + 1 - new))
               + minimum_extra(groups, same, lambda old, new: max(0, old - new)))

    # Magnitude máxima por par depende do mínimo do estado de origem
    # (aumento) ou destino (diminuição). Cada sentido usa pelo menos 1.
    gain = inc * MAX_ATTEMPTS - minimum_extra(groups, inc, lambda old, new: old)
    loss = dec * MAX_ATTEMPTS - minimum_extra(groups, dec, lambda old, new: new)
    return old_min, new_min, inc - loss, gain - dec


def state_attempt_intervals(summary):
    """Limites necessários por registo, incluindo o total e a exaustão."""
    counts = summary['counts']
    bounds = {state: group_bounds(summary, state, size)
              for state, size in counts.items()}
    total_min = sum(low for low, _ in bounds.values())
    total_max = sum(high for _, high in bounds.values())
    total = summary['total_attempts']
    intervals = {}
    for state, size in counts.items():
        if not size:
            continue
        low, high = group_bounds(summary, state, 1)
        rest_low, rest_high = group_bounds(summary, state, size - 1)
        state_low, state_high = bounds[state]
        other_min = total_min - state_low + rest_low
        other_max = total_max - state_high + rest_high
        intervals[state] = (max(low, total - other_max), min(high, total - other_min))
    return intervals


def validate_direction_capacity(comparison):
    """Conferir capacidades conjuntas das três direções na matriz 6×6."""
    old_bounds = state_attempt_intervals(comparison['previous'])
    new_bounds = state_attempt_intervals(comparison['current'])
    capacities = [0] * 8
    for old, row in comparison['state_pairs'].items():
        for new, size in row.items():
            if not size:
                continue
            old_low, old_high = old_bounds[old]
            new_low, new_high = new_bounds[new]
            # Bits: aumento, diminuição, igualdade. Intervalos relaxados;
            # uma direção permitida aqui não prova viabilidade individual.
            mask = (int(new_high > old_low)
                    | (int(old_high > new_low) << 1)
                    | (int(max(old_low, new_low) <= min(old_high, new_high)) << 2))
            capacities[mask] += size
    demands = (comparison['attempts_increased'], comparison['attempts_decreased'],
               comparison['attempts_unchanged'])
    # Cada par só pode contribuir para uma direção. Conferir todas as sete
    # uniões não vazias, evitando contar duas vezes um par flexível.
    for subset in range(1, 8):
        needed = sum(amount for index, amount in enumerate(demands) if subset & (1 << index))
        available = sum(size for mask, size in enumerate(capacities) if subset & mask)
        require(needed <= available)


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
    validate_exhaustion_consistency(comparison)
    validate_direction_capacity(comparison)
    directional_old, directional_new, min_delta, max_delta = direction_bounds(comparison)
    old_min, new_min = max(old_min, directional_old), max(new_min, directional_new)
    require(old_min <= old_max and new_min <= new_max)

    # Cada aumento contribui +1..MAX_ATTEMPTS; cada diminuição -MAX_ATTEMPTS..-1.
    # A diferença observada nos totais inclui também registos não correspondentes,
    # pelo que primeiro os isolámos através dos limites por estado/exaustão.
    delta_min = max(new_min - old_max, min_delta)
    delta_max = min(new_max - old_min, max_delta)
    require(delta_min <= delta_max)


def validate_queue_comparison(data):
    """Contrato comum aos consumidores A2 e de agregados autónomos."""
    validate_comparison_structure(data)
    validate_attempt_consistency(data)
