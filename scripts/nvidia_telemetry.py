"""Observação NVIDIA de leitura, separada do inventário e de qualquer carga."""
import argparse
import csv
from collections import Counter
import json
from pathlib import Path
import platform
import re
import subprocess

if __package__:
    from . import nvidia_inventory
    from .cli_exit import exit_cli, report_error, write_output
    from .hardware_summary import reject_constant, unique_object
    from .local_input import read_regular_file
    from .probe_capture import capture_probe
else:
    import nvidia_inventory
    from cli_exit import exit_cli, report_error, write_output
    from hardware_summary import reject_constant, unique_object
    from local_input import read_regular_file
    from probe_capture import capture_probe

MAX_OUTPUT = 65_536
MAX_DEVICES = 256
MAX_COMPARISON = 512 * 1024
MAX_UINT64 = (1 << 64) - 1
MIB = 1024 ** 2
QUERY = ('--query-gpu=pci.bus_id,memory.total,memory.used,memory.free,temperature.gpu,power.draw',
         '--format=csv,noheader,nounits')
METRICS = ('vram_total_bytes', 'vram_used_bytes', 'vram_free_bytes',
           'temperature_celsius', 'power_milliwatts')
STATES = ('observed', 'partial', 'unavailable', 'unsupported', 'invalid')
UNKNOWN = nvidia_inventory.UNKNOWN
FLAGS = ('compute_capabilities_verified', 'device_identity_verified',
         'energy_consumption_verified', 'measurement_causality_verified')
FIELDS = {'schema_version', 'source', 'status', 'received_records', 'records', *FLAGS}
COMPARISON_FLAGS = (*FLAGS, 'same_host_verified', 'chronology_verified')
COMPARISON_FIELDS = {'schema_version', 'source', 'scope', 'previous', 'current', 'metrics',
                     *COMPARISON_FLAGS}


def require(condition):
    if not condition:
        raise ValueError('Observação NVIDIA inválida.')


def pci_identity(value):
    match = re.fullmatch(r'([0-9a-fA-F]{4}|[0-9a-fA-F]{8}):([0-9a-fA-F]{2}):([01][0-9a-fA-F])\.([0-7])', value)
    require(match is not None)
    return int(match[1], 16), int(match[2], 16), int(match[3], 16), int(match[4])


def memory_bytes(value, *, positive=False):
    if value in UNKNOWN:
        return None
    require(re.fullmatch(r'[0-9]{1,20}', value) is not None)
    number = int(value) * MIB
    require(int(positive) <= number <= MAX_UINT64)
    return number


def temperature(value):
    if value in UNKNOWN:
        return None
    require(re.fullmatch(r'-?[0-9]{1,4}', value) is not None)
    number = int(value)
    # Limite de representação do contrato, não limiar térmico operacional.
    require(-273 <= number <= 1000)
    return number


def power_milliwatts(value):
    if value in UNKNOWN:
        return None
    match = re.fullmatch(r'([0-9]{1,20})(?:\.([0-9]{1,3}))?', value)
    require(match is not None)
    whole, fraction = match.groups()
    number = int(whole) * 1000 + int((fraction or '').ljust(3, '0'))
    require(0 <= number <= MAX_UINT64)
    return number


def row_order(row):
    # Ordem de valores, não ordem de dispositivos. Preservar multiplicidades.
    return tuple((row[key] is None, row[key] or 0) for key in METRICS)


def result(status, records=None):
    rows = [] if records is None else sorted(records, key=row_order)
    return {'schema_version': 1, 'source': 'nvidia-smi', 'status': status,
            'received_records': len(rows) if status in ('observed', 'partial') else None,
            'records': rows, **dict.fromkeys(FLAGS, False)}


def validate_metric_value(key, value):
    """Unidades e limites partilhados entre observação e distribuição."""
    require(type(value) is int)
    if key == 'temperature_celsius':
        require(-273 <= value <= 1000)
    else:
        require(int(key == 'vram_total_bytes') <= value <= MAX_UINT64)
        if key.startswith('vram_'):
            require(value % MIB == 0)


def validate_report(data):
    """Contrato fechado; estados, tipos, unidades e ordem verificáveis offline."""
    require(type(data) is dict and data.keys() == FIELDS)
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['source'] == 'nvidia-smi')
    for flag in FLAGS:
        require(data[flag] is False)
    state, count, rows = data['status'], data['received_records'], data['records']
    require(type(state) is str and state in STATES)
    require(type(rows) is list and len(rows) <= MAX_DEVICES)
    if state not in ('observed', 'partial'):
        require(count is None and not rows)
        return data
    require(type(count) is int and count == len(rows))
    missing = False
    last = None
    for row in rows:
        require(type(row) is dict and row.keys() == set(METRICS))
        for key in METRICS:
            value = row[key]
            if value is None:
                missing = True
                continue
            validate_metric_value(key, value)
        # Não exigir soma total=usada+livre: memória reservada e arredondamento
        # podem intervir. Os valores são observações distintas, nunca quotas.
        order = row_order(row)
        require(last is None or last <= order)
        last = order
    require((state == 'partial') == missing)
    return data


def parse_telemetry(payload):
    require(type(payload) is bytes and len(payload) <= MAX_OUTPUT)
    text = payload.decode('ascii').replace('\r\n', '\n')
    require(re.search(r'[^\x20-\x7e\t\n]', text) is None)
    lines = text.split('\n')
    if lines[-1] == '':
        lines.pop()
    rows, seen = [], set()
    try:
        for line in lines:
            fields = next(csv.reader([line], strict=True))
            require(len(fields) == 6 and len(rows) < MAX_DEVICES)
            address, total, used, free, temp, power = (field.strip(' \t') for field in fields)
            identity = pci_identity(address)
            require(identity not in seen)
            seen.add(identity)
            rows.append({'vram_total_bytes': memory_bytes(total, positive=True),
                         'vram_used_bytes': memory_bytes(used),
                         'vram_free_bytes': memory_bytes(free),
                         'temperature_celsius': temperature(temp),
                         'power_milliwatts': power_milliwatts(power)})
    except csv.Error as error:
        raise ValueError('Observação NVIDIA inválida.') from error
    state = 'partial' if any(value is None for row in rows for value in row.values()) else 'observed'
    return validate_report(result(state, rows))


def capture():
    """Uma única consulta fixa de leitura; sem loops, alterações ou carga."""
    try:
        executable = nvidia_inventory.system_executable(platform.system())
        if executable is None:
            return result('unsupported')
        if not executable.is_absolute() or not executable.is_file():
            return result('unavailable')
        payload = capture_probe([str(executable), *QUERY], cwd=executable.parent,
                                timeout=10, max_bytes=MAX_OUTPUT)
        return parse_telemetry(payload)
    except (OSError, AttributeError, subprocess.SubprocessError):
        return result('unavailable')
    except ValueError:
        return result('invalid')


def encode_report(data):
    validate_report(data)
    payload = (json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
               + '\n').encode('utf-8')
    require(len(payload) <= MAX_OUTPUT)
    return payload


def decode_report(payload):
    require(len(payload) <= MAX_OUTPUT)
    return validate_report(json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                                      parse_constant=reject_constant))


def validate_free_vram_projection(data):
    """Validar apenas a distribuição marginal de memória livre guardada."""
    require(type(data) is dict and data.keys() ==
            {'schema_version', 'source', 'status', 'received_records',
             'known_records', 'distribution', 'device_identity_verified',
             'current_availability_verified'})
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['source'] == 'nvidia-smi')
    require(data['device_identity_verified'] is False
            and data['current_availability_verified'] is False)
    state, count, known = data['status'], data['received_records'], data['known_records']
    require(type(state) is str and state in STATES)
    rows = data['distribution']
    require(type(rows) is list and len(rows) <= MAX_DEVICES)
    if state not in ('observed', 'partial'):
        require(count is None and known is None and not rows)
        return data
    require(type(count) is int and 0 <= count <= MAX_DEVICES)
    require(type(known) is int and 0 <= known <= count)
    if state == 'observed':
        require(known == count)
    else:
        # A parcialidade pode provir de outras métricas, não só da VRAM livre.
        require(count > 0)
    last, total = None, 0
    for row in rows:
        require(type(row) is dict and row.keys() == {'free_bytes', 'records'})
        size, frequency = row['free_bytes'], row['records']
        validate_metric_value('vram_free_bytes', size)
        require(last is None or size > last)
        require(type(frequency) is int and 1 <= frequency <= count)
        last = size
        total += frequency
    require(total == known)
    return data


def project_free_vram(data):
    """Projetar sem conservar associações a temperatura, potência ou outros valores."""
    validate_report(data)
    count = data['received_records']
    buckets = Counter(row['vram_free_bytes'] for row in data['records']
                      if row['vram_free_bytes'] is not None)
    return validate_free_vram_projection({
        'schema_version': 1, 'source': 'nvidia-smi', 'status': data['status'],
        'received_records': count,
        'known_records': sum(buckets.values()) if count is not None else None,
        'distribution': [{'free_bytes': size, 'records': frequency}
                         for size, frequency in sorted(buckets.items())],
        'device_identity_verified': False, 'current_availability_verified': False,
    })


def decode_free_vram(payload):
    return project_free_vram(decode_report(payload))


def metric_projection(report, key):
    """Multiplicidades de valores conhecidos, nunca identidades ou quotas."""
    if report['received_records'] is None:
        return None
    return Counter(row[key] for row in report['records'] if row[key] is not None)


def observation_fields(report, buckets):
    count = report['received_records']
    known = sum(buckets.values()) if buckets is not None else None
    return {'known_records': known,
            'unknown_records': count - known if count is not None else None,
            'minimum': min(buckets) if buckets else None,
            'maximum': max(buckets) if buckets else None}


def compare_reports(previous, current):
    """Comparação marginal, sem associar registos ou inferir causalidade."""
    validate_report(previous)
    validate_report(current)
    return _compare_validated_reports(previous, current)


def _compare_validated_reports(previous, current):
    """Consumir apenas relatórios já conferidos neste percurso."""
    metrics = {}
    for key in METRICS:
        old, new = metric_projection(previous, key), metric_projection(current, key)
        rows = []
        for value in sorted((old or {}).keys() | (new or {}).keys()):
            left = old.get(value, 0) if old is not None else None
            right = new.get(value, 0) if new is not None else None
            state = ('unknown' if left is None or right is None
                     else 'unchanged' if left == right else 'changed')
            rows.append({'value': value, 'previous_records': left,
                         'current_records': right, 'state': state})
        metrics[key] = {'previous': observation_fields(previous, old),
                        'current': observation_fields(current, new),
                        'distribution': rows}
    return {'schema_version': 1, 'source': 'nvidia-smi',
            'scope': 'declared_metric_distributions',
            **dict.fromkeys(COMPARISON_FLAGS, False),
            'previous': {key: previous[key] for key in ('status', 'received_records')},
            'current': {key: current[key] for key in ('status', 'received_records')},
            'metrics': metrics}


def read_comparison(previous_path, current_path):
    """Conferir cada relatório uma vez, antes de abrir o seguinte."""
    previous = decode_report(read_regular_file(previous_path, MAX_OUTPUT))
    current = decode_report(read_regular_file(current_path, MAX_OUTPUT))
    return _compare_validated_reports(previous, current)


def validate_comparison(data):
    """Conferir distribuições marginais guardadas, sem reler os originais."""
    require(type(data) is dict and data.keys() == COMPARISON_FIELDS)
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['source'] == 'nvidia-smi' and data['scope'] == 'declared_metric_distributions')
    for flag in COMPARISON_FLAGS:
        require(data[flag] is False)

    sides = ('previous', 'current')
    for side in sides:
        observation = data[side]
        require(type(observation) is dict and observation.keys() == {'status', 'received_records'})
        status, count = observation['status'], observation['received_records']
        require(type(status) is str and status in STATES)
        if status in ('observed', 'partial'):
            require(type(count) is int and 0 <= count <= MAX_DEVICES)
        else:
            require(count is None)

    metrics = data['metrics']
    require(type(metrics) is dict and metrics.keys() == set(METRICS))
    missing = dict.fromkeys(sides, False)
    for key in METRICS:
        metric = metrics[key]
        require(type(metric) is dict and metric.keys() == {'previous', 'current', 'distribution'})
        rows = metric['distribution']
        require(type(rows) is list and len(rows) <= 2 * MAX_DEVICES)
        buckets = {side: (None if data[side]['received_records'] is None else Counter())
                   for side in sides}
        last = None
        for row in rows:
            require(type(row) is dict and row.keys() ==
                    {'value', 'previous_records', 'current_records', 'state'})
            value = row['value']
            validate_metric_value(key, value)
            require(last is None or value > last)
            last = value
            for side in sides:
                count = data[side]['received_records']
                frequency = row[side + '_records']
                if count is None:
                    require(frequency is None)
                else:
                    require(type(frequency) is int and 0 <= frequency <= count)
                    if frequency:
                        buckets[side][value] = frequency
            left, right = row['previous_records'], row['current_records']
            # A união só inclui categorias efetivamente observadas num dos lados.
            require(bool(left or right))
            expected = ('unknown' if left is None or right is None
                        else 'unchanged' if left == right else 'changed')
            require(row['state'] == expected)
        for side in sides:
            summary = metric[side]
            expected = observation_fields(data[side], buckets[side])
            require(type(summary) is dict and summary.keys() == expected.keys())
            for field, value in expected.items():
                supplied = summary[field]
                require((supplied is None) if value is None
                        else (type(supplied) is int and supplied == value))
            unknown = expected['unknown_records']
            if unknown is not None:
                require(unknown >= 0)
                missing[side] = missing[side] or unknown > 0
    # O estado parcial deve corresponder a pelo menos um valor desconhecido
    # nas cinco marginais; não há informação para reconstruir dispositivos.
    for side in sides:
        require((data[side]['status'] == 'partial') == missing[side])
    return data


def decode_comparison(payload):
    require(type(payload) is bytes and len(payload) <= MAX_COMPARISON)
    return validate_comparison(json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                                          parse_constant=reject_constant))


def encode_comparison(data):
    validate_comparison(data)
    payload = (json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
               + '\n').encode('utf-8')
    require(len(payload) <= MAX_COMPARISON)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('capture', help='observar uma vez, com consentimento explícito')
    verify = commands.add_parser('verify', help='conferir apenas o relatório guardado')
    verify.add_argument('input', type=Path, metavar='FICHEIRO')
    check = commands.add_parser('verify-comparison', help='conferir comparação guardada')
    check.add_argument('input', type=Path, metavar='FICHEIRO')
    compare = commands.add_parser('compare', help='comparar duas observações guardadas')
    compare.add_argument('previous', type=Path, metavar='ANTERIOR')
    compare.add_argument('current', type=Path, metavar='ATUAL')
    args = parser.parse_args()
    try:
        if args.command == 'capture':
            output = encode_report(capture())
        elif args.command == 'compare':
            output = encode_comparison(read_comparison(args.previous, args.current))
        elif args.command == 'verify-comparison':
            decode_comparison(read_regular_file(args.input, MAX_COMPARISON))
            output = ('Comparação marginal declarada coerente; origem, identidade, '
                      'energia e causalidade não verificadas.\n').encode('utf-8')
        else:
            decode_report(read_regular_file(args.input, MAX_OUTPUT))
            output = ('Observação declarada coerente com o contrato; '
                      'capacidade, identidade e energia não verificadas.\n').encode('utf-8')
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Observação NVIDIA inválida ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(output)


if __name__ == '__main__':
    exit_cli(main())
