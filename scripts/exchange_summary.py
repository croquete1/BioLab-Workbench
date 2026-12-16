"""Validação de agregados guardados de check-exchange-log 1.

Não recebe frames nem verifica a origem do agregado. Só confirma que os
campos e as relações matemáticas são possíveis no contrato fixture-echo.
"""
import json

if __package__:
    from .hardware_summary import reject_constant, unique_object
    from .panel_contract import count, fields, require
else:
    from hardware_summary import reject_constant, unique_object
    from panel_contract import count, fields, require

MAX_SUMMARY_INPUT = 4096
MAX_PAIRS = 32
MAX_PAYLOAD_BYTES = 65536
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
