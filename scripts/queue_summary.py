"""Resumo de uma descrição guardada da fila v1; sem abrir ou alterar a fila."""
import argparse
import json
from pathlib import Path

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
    from .hardware_summary import reject_constant, unique_object
    from .local_input import read_regular_file, read_stdin
    from .panel_contract import fields, identity, require
else:
    from cli_exit import exit_cli, report_error, write_output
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
STATES = ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'interrupted')
NEEDS_ATTEMPT = ('running', 'succeeded', 'failed', 'interrupted')
SNAPSHOT_FIELDS = {'schema_version', 'format_valid', 'jobs', 'counts',
                   'execution_authorized', 'review_verified'}
JOB_FIELDS = {'id', 'key', 'adapter_id', 'state', 'attempts'}


def _make_adapter_validator():
    """Memoizar só identidades exatas já validadas, durante um único snapshot."""
    validated = set()

    def validate(value):
        # Não consultar o índice para outros tipos, incluindo subclasses de str.
        if type(value) is str and value in validated:
            return
        identity(value)
        # Sem crescimento ilimitado quando cada tarefa tem um adaptador distinto.
        # Depois de saturar, os valores não memorizados continuam a ser validados.
        if len(validated) < MAX_VALIDATED_ADAPTERS:
            validated.add(value)

    return validate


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
    validate_adapter = _make_adapter_validator()
    previous_id = 0
    total_attempts = exhausted_queued = exhausted_interrupted = 0
    fifo_head_exhausted = None
    for job in jobs:
        fields(job, JOB_FIELDS)
        job_id, key = job['id'], job['key']
        require(type(job_id) is int and previous_id < job_id <= MAX_JOB_ID)
        previous_id = job_id
        identity(key)
        validate_adapter(job['adapter_id'])
        require(key not in keys)
        keys.add(key)
        state, attempts = job['state'], job['attempts']
        require(type(state) is str and state in STATES)
        require(type(attempts) is int and 0 <= attempts <= MAX_ATTEMPTS)
        require(state not in NEEDS_ATTEMPT or attempts > 0)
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
    args = parser.parse_args()
    try:
        payload = (read_regular_file(args.input, MAX_QUEUE_INPUT) if args.input is not None
                   else read_stdin(MAX_QUEUE_INPUT))
        summary = parse_summary(payload)
    except ValueError:
        return report_error('Descrição de fila inválida ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output((json.dumps(summary, sort_keys=True, separators=(',', ':'),
                                   allow_nan=False) + '\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
