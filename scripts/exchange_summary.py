"""Validação de agregados e descrições guardadas do contrato de mensagens v1.

Não recebe frames nem verifica a origem do agregado. Só confirma que os
campos e as relações matemáticas são possíveis no contrato fixture-echo.
"""
import json

if __package__:
    from .hardware_summary import reject_constant, unique_object
    from .panel_contract import count, fields, require, validate_adapter
else:
    from hardware_summary import reject_constant, unique_object
    from panel_contract import count, fields, require, validate_adapter

MAX_SUMMARY_INPUT = 4096
MAX_DESCRIPTION_INPUT = 16 * 1024
MAX_ATTEMPTS = 1000
ATTEMPT_FLAGS = ('original_verified', 'native_exit_verified', 'ownership_verified',
                 'cleanup_authorized', 'execution_authorized')
MAX_PAIRS = 32
MAX_PAYLOAD_BYTES = 65536
MAX_REQUEST_ID = 4_294_967_295
FALSE_FLAGS = ('transport_verified', 'artifact_verified', 'execution_authorized',
               'review_verified')
FIELDS = {'schema_version', 'format_valid', 'pair_count', 'ok', 'rejected',
          'request_payload_bytes', 'response_payload_bytes', *FALSE_FLAGS}


def validate_summary(data):
    fields(data, FIELDS)
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['format_valid'] is True)
    for flag in FALSE_FLAGS:
        require(data[flag] is False)
    pairs, ok, rejected = (data[key] for key in ('pair_count', 'ok', 'rejected'))
    count(pairs, MAX_PAIRS)
    require(pairs > 0)
    count(ok, pairs)
    count(rejected, pairs)
    require(ok + rejected == pairs)
    request, response = (data[key] for key in
                         ('request_payload_bytes', 'response_payload_bytes'))
    count(request, pairs * MAX_PAYLOAD_BYTES)
    count(response, ok * MAX_PAYLOAD_BYTES)
    # Cada ok tem eco integral; cada rejected devolve zero bytes.
    require(0 <= request - response <= rejected * MAX_PAYLOAD_BYTES)
    return dict(data)


def decode_summary(payload):
    if len(payload) > MAX_SUMMARY_INPUT:
        raise ValueError('Agregado de mensagens demasiado extenso.')
    return json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def validate_description(data: dict) -> None:
    """Recalcular todos os totais antes de associar a descrição a um catálogo."""
    fields(data, {'schema_version', 'descriptor', 'summary', 'pairs'})
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    validate_adapter(data['descriptor'])
    summary = validate_summary(data['summary'])
    pairs = data['pairs']
    require(type(pairs) is list and len(pairs) == summary['pair_count'])
    ids: set[int] = set()
    request_bytes = response_bytes = ok = 0
    for pair in pairs:
        fields(pair, {'request_id', 'operation', 'status',
                      'request_payload_bytes', 'response_payload_bytes'})
        request_id = pair['request_id']
        count(request_id, MAX_REQUEST_ID)
        require(request_id > 0 and request_id not in ids)
        ids.add(request_id)
        require(pair['operation'] == 'fixture-echo')
        require(pair['status'] in ('ok', 'rejected'))
        request, response = pair['request_payload_bytes'], pair['response_payload_bytes']
        count(request, MAX_PAYLOAD_BYTES)
        count(response, MAX_PAYLOAD_BYTES)
        echoed = pair['status'] == 'ok'
        require(response == (request if echoed else 0))
        request_bytes += request
        response_bytes += response
        ok += int(echoed)
    require(ok == summary['ok'] and request_bytes == summary['request_payload_bytes']
            and response_bytes == summary['response_payload_bytes'])


def attempt_identity(row: dict, jobs: set[int]) -> None:
    job, number, request = row['job_id'], row['attempt'], row['request_id']
    count(job, MAX_REQUEST_ID // MAX_ATTEMPTS)
    count(number, MAX_ATTEMPTS)
    count(request, MAX_REQUEST_ID)
    require(job > 0 and number > 0 and job not in jobs)
    require(request == (job - 1) * MAX_ATTEMPTS + number)
    jobs.add(job)


def validate_attempts(data: dict) -> None:
    """Rever uma projeção sem confiar nos totais, na ordem ou em permissões."""
    fields(data, {'schema_version', 'scope', 'source', 'exchange', 'attempts', *ATTEMPT_FLAGS})
    require(data['source'] in ('local_simulation', 'saved_log'))
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['scope'] == 'declared_fixture_attempts')
    require(all(data[flag] is False for flag in ATTEMPT_FLAGS))
    validate_description(data['exchange'])
    pairs, attempts = data['exchange']['pairs'], data['attempts']
    require(type(attempts) is list and len(attempts) == len(pairs))
    jobs: set[int] = set()
    for pair, row in zip(pairs, attempts, strict=True):
        fields(row, {'job_id', 'attempt', 'request_id', 'state', 'area_registered'})
        attempt_identity(row, jobs)
        require(row['request_id'] == pair['request_id'])
        require(type(row['area_registered']) is bool)
        require(row['state'] == 'failed' or
                (row['state'] == 'succeeded' and pair['status'] == 'ok'))
