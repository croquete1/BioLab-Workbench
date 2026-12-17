"""Validar e fundir cadernos locais v1, sem execução ou alteração dos originais."""
import argparse
import json
from pathlib import Path
import re

from .cli_exit import exit_cli, report_error
from .workspace_output import publish
from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file

MAX_NOTEBOOK = 128 * 1024
MAX_RECORDS = 100
MAX_FILES = 32
STATES = {'rascunho': 'Rascunho', 'preparacao': 'Em preparação',
          'revisto': 'Revisto (apenas planeamento)'}
# Conjunto de espaços de String.trim() (ECMAScript), não str.strip().
JS_SPACE = (' \t\n\r\v\f\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005'
            '\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff')
CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')


def text_field(value, limit, required=False, single_line=False):
    if (type(value) is not str or (required and not value.strip(JS_SPACE))
            or CONTROL.search(value) or (single_line and '\n' in value)
            or len(value.encode('utf-16-le')) // 2 > limit):
        raise ValueError('Campo de planeamento inválido.')


def decode_notebook(payload):
    """Contrato v1 comum, leitura JSON estrita e texto representável no editor."""
    try:
        if len(payload) > MAX_NOTEBOOK:
            raise ValueError('Caderno demasiado extenso.')
        data = json.loads(payload.decode('utf-8-sig'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant, parse_float=reject_constant)
        if (type(data) is not dict or set(data) != {'schema_version', 'records'}
                or type(data['schema_version']) is not int or data['schema_version'] != 1
                or type(data['records']) is not list or len(data['records']) > MAX_RECORDS):
            raise ValueError('Caderno inválido.')
        ids = set()
        records = []
        for row in data['records']:
            if (type(row) is not dict
                    or set(row) != {'id', 'title', 'state', 'objective', 'notes'}
                    or type(row['id']) is not int or not 1 <= row['id'] <= 1_000_000_000
                    or row['id'] in ids or type(row['state']) is not str
                    or row['state'] not in STATES):
                raise ValueError('Registo inválido.')
            ids.add(row['id'])
            text_field(row['title'], 100, True, single_line=True)
            text_field(row['objective'], 500, True)
            text_field(row['notes'], 500)
            records.append({key: row[key] for key in ('id', 'title', 'state', 'objective', 'notes')})
        encode_records(records)
        return records
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Caderno inválido ou incoerente.') from error


def encode_records(records):
    """Serialização dos registos já validados, na ordem do exportador browser."""
    if len(records) > MAX_RECORDS:
        raise ValueError('Demasiados registos.')
    payload = json.dumps({'schema_version': 1, 'records': records}, ensure_ascii=False,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
    if len(payload) > MAX_NOTEBOOK:
        raise ValueError('Caderno excede o limite de 128 KiB.')
    return payload


def merge(payloads):
    """Preservar IDs do primeiro documento e remapear os seguintes, atomicamente."""
    records = []
    used = set()
    count = 0
    next_id = 1
    for payload in payloads:
        count += 1
        if count > MAX_FILES:
            raise ValueError('Demasiados cadernos.')
        candidate = decode_notebook(payload)
        if len(records) + len(candidate) > MAX_RECORDS:
            raise ValueError('Demasiados registos.')
        if count == 1:
            records.extend(candidate)
            used.update(row['id'] for row in candidate)
        else:
            for row in candidate:
                while next_id in used:
                    next_id += 1
                used.add(next_id)
                records.append(dict(row, id=next_id))
        # Verificar o limite após cada documento, sem emitir prefixos.
        encode_records(records)
    if count < 2:
        raise ValueError('Selecionar pelo menos dois cadernos.')
    return encode_records(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('validate', 'merge'))
    parser.add_argument('--input', action='append', type=Path, required=True)
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links no filesystem')
    args = parser.parse_args()
    if args.mode == 'validate' and len(args.input) != 1:
        parser.error('validate exige um único --input.')
    if args.mode == 'merge' and not 2 <= len(args.input) <= MAX_FILES:
        parser.error('merge exige entre dois e 32 --input.')
    try:
        if args.mode == 'validate':
            payload = encode_records(decode_notebook(read_regular_file(args.input[0], MAX_NOTEBOOK)))
        else:
            payload = merge(read_regular_file(path, MAX_NOTEBOOK) for path in args.input)
    except ValueError:
        return report_error('Caderno inválido ou limite excedido; nenhuma saída produzida.', 2)
    except OSError:
        return report_error('Falha de leitura; nenhuma saída produzida.', 1)
    return publish(payload, args.output)


if __name__ == '__main__':
    exit_cli(main())
