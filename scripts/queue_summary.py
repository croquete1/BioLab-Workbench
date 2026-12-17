"""Resumo de uma descrição guardada da fila v1; sem abrir ou alterar a fila."""
import argparse
import json
from pathlib import Path

if __package__:
    from .workspace_output import publish
    from .cli_exit import exit_cli, report_error
    from .hardware_summary import reject_constant, unique_object
    from .local_input import read_regular_file, read_stdin
    from .panel_contract import fields, identity, require
else:
    from workspace_output import publish
    from cli_exit import exit_cli, report_error
    from hardware_summary import reject_constant, unique_object
    from local_input import read_regular_file, read_stdin
    from panel_contract import fields, identity, require

# O JSON do produtor é maior do que o TSV. 3 MiB cobrem 10 000 registos
# canónicos no limite, sem alterar os limites da fila Rust ou do pacote A2.
MAX_QUEUE_INPUT = 3 * 1024 * 1024
MAX_JOBS = 10_000
MAX_JOB_ID = (1 << 53) - 1
MAX_ATTEMPTS = 1000
MAX_VALIDATED_ADAPTERS = 128
MIN_CACHE_JOBS = 32
STATES = ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'interrupted')
NEEDS_ATTEMPT = ('running', 'succeeded', 'failed', 'interrupted')
SNAPSHOT_FIELDS = {'schema_version', 'format_valid', 'jobs', 'counts',
                   'execution_authorized', 'review_verified'}
JOB_FIELDS = {'id', 'key', 'adapter_id', 'state', 'attempts'}


def summarize_queue(snapshot):
    """Validar todos os registos e devolver apenas agregados declarativos."""
    fields(snapshot, SNAPSHOT_FIELDS)
    require(type(snapshot['schema_version']) is int and snapshot['schema_version'] == 1)
    require(snapshot['format_valid'] is True)
    require(snapshot['execution_authorized'] is False and snapshot['review_verified'] is False)
    jobs = snapshot['jobs']
    require(type(jobs) is list and len(jobs) <= MAX_JOBS)
    fields(snapshot['counts'], set(STATES))
    counts = dict.fromkeys(STATES, 0)
    keys = set()
    adapters = set() if len(jobs) >= MIN_CACHE_JOBS else None
    previous_id = 0
    total_attempts = exhausted_queued = exhausted_interrupted = 0
    fifo_head_exhausted = None
    for job in jobs:
        # O percurso válido não precisa de chamadas auxiliares só para
        # confirmar predicados. Manter a mesma ordem e diagnóstico na falha.
        if type(job) is not dict or job.keys() != JOB_FIELDS:
            require(False)
        job_id, key = job['id'], job['key']
        if type(job_id) is not int or not previous_id < job_id <= MAX_JOB_ID:
            require(False)
        previous_id = job_id
        identity(key)
        adapter = job['adapter_id']
        if adapters is None:
            identity(adapter)
        elif type(adapter) is not str or adapter not in adapters:
            identity(adapter)
            # Abandonar a cache quando a diversidade excede o limite.
            # Todos os identificadores seguintes voltam à validação direta.
            if len(adapters) == MAX_VALIDATED_ADAPTERS:
                adapters = None
            else:
                adapters.add(adapter)
        if key in keys:
            require(False)
        keys.add(key)
        state, attempts = job['state'], job['attempts']
        if (type(state) is not str or state not in counts
                or type(attempts) is not int or not 0 <= attempts <= MAX_ATTEMPTS
                or (attempts == 0 and state in NEEDS_ATTEMPT)):
            require(False)
        counts[state] += 1
        total_attempts += attempts
        exhausted = attempts == MAX_ATTEMPTS
        if state == 'queued':
            if fifo_head_exhausted is None:
                fifo_head_exhausted = exhausted
            exhausted_queued += int(exhausted)
        elif state == 'interrupted':
            exhausted_interrupted += int(exhausted)
    for state, total in counts.items():
        declared = snapshot['counts'][state]
        require(type(declared) is int and declared == total)
    # Não publicar IDs, chaves ou nomes dos adaptadores; não relacionar
    # a fila com referências/inventário ou interpretar estados como processos vivos.
    return {'schema_version': 1, 'job_count': len(jobs), 'counts': counts,
            'total_attempts': total_attempts, 'exhausted_queued': exhausted_queued,
            'exhausted_interrupted': exhausted_interrupted,
            'fifo_head_exhausted': fifo_head_exhausted,
            'snapshot_verified': False, 'execution_authorized': False,
            'review_verified': False}


def decode_snapshot(payload):
    if len(payload) > MAX_QUEUE_INPUT:
        raise ValueError('Descrição de fila demasiado extensa.')
    return json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def parse_summary(payload):
    try:
        return summarize_queue(decode_snapshot(payload))
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Descrição de fila inválida ou incoerente.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, metavar='FICHEIRO',
                        help='resposta guardada de describe-queue 1; não consultar stdin')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        payload = (read_regular_file(args.input, MAX_QUEUE_INPUT) if args.input is not None
                   else read_stdin(MAX_QUEUE_INPUT))
        summary = parse_summary(payload)
    except ValueError:
        return report_error('Descrição de fila inválida ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish((json.dumps(summary, sort_keys=True, separators=(',', ':'),
                               allow_nan=False) + '\n').encode('utf-8'), args.output)


if __name__ == '__main__':
    exit_cli(main())
