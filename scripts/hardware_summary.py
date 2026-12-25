"""Apresenta metadados do inventário v6, sem recolher novas observações."""
import argparse
import json
import re
from pathlib import Path

if __package__:
    from .cli_exit import exit_cli, report_error
    from .workspace_output import publish
    from .local_input import read_regular_file, read_stdin
else:
    from cli_exit import exit_cli, report_error
    from workspace_output import publish
    from local_input import read_regular_file, read_stdin

MAX_INPUT = 1_048_576
MAX_UINT64 = (1 << 64) - 1
MAX_TOPOLOGY_CPUS = 65_536
CPU_SOURCE_LABELS = {
    'os.process_cpu_count': 'API Python (os.process_cpu_count)',
    'os.sched_getaffinity': 'afinidade direta (os.sched_getaffinity)',
}
STATUS_LABELS = {
    'observed': 'observado',
    'partial': 'parcial',
    'unavailable': 'indisponível',
    'unsupported': 'não suportado',
    'invalid': 'inválido',
    'unstable': 'instável',
}


def unique_object(pairs):
    """Construir o objeto sem aceitar chaves JSON repetidas."""
    # O decoder fornece uma lista completa de pares. O dict conserva a
    # ordem de inserção; qualquer duplicado reduz a cardinalidade e invalida
    # o objeto inteiro, incluindo chaves equivalentes após escapes Unicode.
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('campo JSON repetido')
    return result


def reject_constant(_value):
    raise ValueError('constante JSON inválida')


def number(value, *, positive=False):
    # bool é uma subclasse de int em Python; não representa uma medição.
    if value is not None and (type(value) is not int
                              or not int(positive) <= value <= MAX_UINT64):
        raise ValueError('valor numérico inválido')
    return value


def status_of(section, allowed):
    state = section['status']
    if not isinstance(state, str) or state not in allowed:
        raise ValueError('estado de inventário inválido')
    return state


def show(value, unit=''):
    # Nunca arredondar um valor pequeno para zero, nem converter null em zero.
    return 'desconhecido' if value is None else f'{value}{unit}'


def state_label(state):
    return STATUS_LABELS[state]


def validate_inventory(data):
    """Validar e projetar exclusivamente os campos consumidos, sem certificar hardware."""
    if (type(data['schema_version']) is not int or data['schema_version'] != 6
            or data['compute_capabilities_verified'] is not False):
        raise ValueError('contrato de inventário não suportado')
    cpu = data['cpu']
    logical = number(cpu['logical_count'], positive=True)
    usable = number(cpu['process_logical_count'], positive=True)
    source = cpu['process_count_source']
    if (usable is None and source is not None
            or usable is not None and (not isinstance(source, str) or source not in CPU_SOURCE_LABELS)
            or logical is not None and usable is not None and usable > logical):
        raise ValueError('contagens CPU incoerentes')

    topology = data['cpu_topology']
    ts = status_of(topology, STATUS_LABELS)
    online = number(topology['online_logical_count'], positive=True)
    groups = number(topology['reported_core_group_count'], positive=True)
    # Limite comum aos produtores: Windows admite 1024 grupos de 64 CPUs;
    # Linux tem um limite inferior. O resumo não infere o SO pela contagem.
    if online is not None and online > MAX_TOPOLOGY_CPUS:
        raise ValueError('topologia fora dos limites')
    if ts == 'observed':
        if online is None or groups is None or groups > online:
            raise ValueError('topologia incoerente')
    elif ts == 'partial':
        # Linux confirma a lista online mesmo quando faltam dados dos grupos.
        if online is None or groups is not None:
            raise ValueError('topologia incoerente')
    elif groups is not None or (ts != 'invalid' and online is not None):
        raise ValueError('topologia incoerente')

    memory = data['memory']
    ms = status_of(memory, ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'))
    total = number(memory['total_bytes'], positive=True)
    available = number(memory['available_bytes'])
    if ms == 'observed':
        if total is None or available is None or available > total:
            raise ValueError('memória incoerente')
    elif ms == 'partial':
        if total is None or available is not None:
            raise ValueError('memória incoerente')
    elif total is not None or available is not None:
        raise ValueError('memória incoerente')

    storage = data['storage']
    ss = status_of(storage, ('observed', 'unavailable', 'invalid'))
    disk_total = number(storage['total_bytes'], positive=True)
    disk_used = number(storage['used_bytes'])
    disk_free = number(storage['available_bytes'])
    if storage['scope'] != 'working_directory':
        raise ValueError('âmbito de armazenamento inválido')
    if ss == 'observed':
        if (disk_total is None or disk_used is None or disk_free is None
                or disk_used + disk_free > disk_total):
            raise ValueError('armazenamento incoerente')
    elif any(value is not None for value in (disk_total, disk_used, disk_free)):
        raise ValueError('armazenamento incoerente')

    graphics = data['graphics']
    gs = status_of(graphics, ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'))
    devices = graphics['devices']
    if not isinstance(devices, list) or len(devices) > 256:
        raise ValueError('lista gráfica inválida')
    if gs not in ('observed', 'partial') and devices:
        raise ValueError('estado gráfico incoerente')
    records = []
    for device in devices:
        vs = device['vram_status']
        if not isinstance(vs, str) or vs not in ('observed', 'unavailable', 'unsupported', 'invalid'):
            raise ValueError('estado VRAM inválido')
        vram = number(device['vram_total_bytes'], positive=True)
        if ((vs == 'observed') != (vram is not None)
                or gs == 'observed' and vs in ('invalid', 'unavailable')):
            raise ValueError('VRAM incoerente')
        # Projetar apenas estado e bytes; a ordem não identifica dispositivos.
        records.append({'vram_status': vs, 'vram_total_bytes': vram})
    count = len(records) if gs in ('observed', 'partial') else None
    return {
        'schema_version': 1,
        'inventory_schema_version': 6,
        'compute_capabilities_verified': False,
        'device_identity_verified': False,
        'cpu': {'logical_count': logical, 'process_logical_count': usable,
                'process_count_source': source},
        'cpu_topology': {'status': ts, 'online_logical_count': online,
                         'reported_core_group_count': groups},
        'memory': {'status': ms, 'total_bytes': total, 'available_bytes': available},
        'storage': {'scope': 'working_directory', 'status': ss, 'total_bytes': disk_total,
                    'used_bytes': disk_used, 'available_bytes': disk_free},
        'graphics': {'status': gs, 'received_records': count, 'records': records},
    }


def validate_summary(data):
    """Validar integralmente o resumo v1 guardado, sem recolher observações.

    Ao contrário do inventário bruto, o resumo é uma projeção fechada:
    nenhum campo adicional faz parte deste contrato.
    """
    try:
        if (type(data) is not dict
                or type(data['schema_version']) is not int or data['schema_version'] != 1
                or type(data['inventory_schema_version']) is not int
                or data['inventory_schema_version'] != 6
                or data['compute_capabilities_verified'] is not False
                or data['device_identity_verified'] is not False):
            raise ValueError('contrato de resumo não suportado')
        graphics = data['graphics']
        # A contagem redundante também tem de ter tipo correto: True == 1
        # em Python, mas não representa um número de registos.
        number(graphics['received_records'])
        # Adaptar apenas os campos já declarados à validação comum; não
        # reconstruir identidades, inventário completo ou dados ausentes.
        projected = validate_inventory({
            'schema_version': 6,
            'compute_capabilities_verified': False,
            'cpu': data['cpu'],
            'cpu_topology': data['cpu_topology'],
            'memory': data['memory'],
            'storage': data['storage'],
            'graphics': {'status': graphics['status'], 'devices': graphics['records']},
        })
        # A projeção canónica confronta também a contagem derivada, os
        # campos de todas as secções e os limites/estados de cada registo.
        if projected != data:
            raise ValueError('resumo incoerente ou com campos adicionais')
        return projected
    except (KeyError, TypeError) as error:
        raise ValueError('estrutura de resumo inválida') from error


NVIDIA_MAX_INPUT = 65_536
NVIDIA_MIB_BYTES = 1024 ** 2
NVIDIA_DEVICE_KEYS = {'pci_address', 'vram_total_bytes', 'driver_version'}


def validate_nvidia(data):
    """Validar o resultado guardado de nvidia_inventory.py e projetar só VRAM e driver.

    O endereço PCI é validado mas nunca publicado. Os dispositivos NVIDIA não
    são correlacionados com os registos gráficos do inventário v6: a ordem e a
    contagem das duas consultas não identificam o mesmo dispositivo.
    """
    try:
        if (type(data) is not dict
                or set(data) != {'schema_version', 'source', 'status', 'devices',
                                 'compute_capabilities_verified'}
                or type(data['schema_version']) is not int or data['schema_version'] != 1
                or data['source'] != 'nvidia-smi'
                or data['compute_capabilities_verified'] is not False):
            raise ValueError('contrato NVIDIA não suportado')
        state = status_of(data, ('observed', 'partial', 'unavailable', 'unsupported', 'invalid'))
        devices = data['devices']
        if not isinstance(devices, list) or len(devices) > 256:
            raise ValueError('lista NVIDIA inválida')
        if state not in ('observed', 'partial') and devices:
            raise ValueError('estado NVIDIA incoerente')
        records, seen, missing = [], set(), False
        for device in devices:
            if type(device) is not dict or set(device) != NVIDIA_DEVICE_KEYS:
                raise ValueError('registo NVIDIA inválido')
            address = device['pci_address']
            # Forma canónica publicada pelo produtor (domínio de 8 dígitos).
            if (not isinstance(address, str) or address in seen
                    or not re.fullmatch(r'[0-9a-f]{8}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]', address)):
                raise ValueError('identidade NVIDIA inválida')
            seen.add(address)
            vram = number(device['vram_total_bytes'], positive=True)
            # O produtor de esquema 1 converte MiB inteiros em bytes. Não
            # aceitar uma precisão que a consulta fixa não pode produzir.
            if vram is not None and vram % NVIDIA_MIB_BYTES != 0:
                raise ValueError('unidade de memória NVIDIA incoerente')
            driver = device['driver_version']
            if driver is not None and (not isinstance(driver, str) or len(driver) > 64
                                       or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,5}', driver)):
                raise ValueError('driver NVIDIA inválido')
            missing = missing or vram is None or driver is None
            records.append({'vram_total_bytes': vram, 'driver_known': driver is not None})
        if state == 'observed' and missing or state == 'partial' and not missing:
            raise ValueError('estado NVIDIA incoerente')
        return {'status': state, 'records': records}
    except (KeyError, TypeError) as error:
        raise ValueError('estrutura NVIDIA inválida') from error


def render_nvidia(nvidia):
    """Secção separada: nunca somar VRAM nem associá-la a registos CIM/PCI."""
    # Uma consulta falhada não observou zero dispositivos: a contagem é desconhecida.
    count = len(nvidia['records']) if nvidia['status'] in ('observed', 'partial') else None
    rows = [f'NVIDIA (nvidia-smi, {state_label(nvidia["status"])}): '
            f'dispositivos {show(count)}']
    for index, record in enumerate(nvidia['records'], 1):
        driver = 'conhecido' if record['driver_known'] else 'desconhecido'
        rows.append(f'  Dispositivo {index}: VRAM total {show(record["vram_total_bytes"], " bytes")}; '
                    f'driver {driver}')
    rows.append('Consulta NVIDIA separada dos registos gráficos acima; '
                'não somar VRAM nem inferir capacidade de cálculo.')
    return '\n'.join(rows) + '\n'


def render_summary(report):
    """Apresentar a projeção validada sem reinterpretar estados ou unidades."""
    cpu, topology = report['cpu'], report['cpu_topology']
    memory, storage, graphics = report['memory'], report['storage'], report['graphics']
    logical, usable = cpu['logical_count'], cpu['process_logical_count']
    source = cpu['process_count_source']
    source_label = 'desconhecida' if source is None else CPU_SOURCE_LABELS[source]
    ts, online, groups = (topology['status'], topology['online_logical_count'],
                          topology['reported_core_group_count'])
    ms, total, available = memory['status'], memory['total_bytes'], memory['available_bytes']
    ss = storage['status']
    disk_total, disk_used, disk_free = (storage['total_bytes'], storage['used_bytes'],
                                       storage['available_bytes'])
    gs, count = graphics['status'], graphics['received_records']
    rows = []
    for index, record in enumerate(graphics['records'], 1):
        vs, vram = record['vram_status'], record['vram_total_bytes']
        rows.append(f'  Registo {index}: VRAM {state_label(vs)}; total {show(vram, " bytes")}')
    lines = [
        'Inventário declarado (v6) — capacidade de cálculo não verificada',
        f'CPU: lógicas {show(logical)}; observáveis ao processo {show(usable)}',
        f'  Fonte da contagem do processo: {source_label}',
        f'Topologia ({state_label(ts)}): online {show(online)}; grupos reportados {show(groups)}',
        f'RAM ({state_label(ms)}): total {show(total, " bytes")}; disponível {show(available, " bytes")}',
        f'Armazenamento ({state_label(ss)}, filesystem de trabalho):',
        f'  total {show(disk_total, " bytes")}; utilizado {show(disk_used, " bytes")}; disponível {show(disk_free, " bytes")}',
        f'Gráficos ({state_label(gs)}): registos recebidos {show(count)}',
        *rows,
        'Lista gráfica vazia não comprova ausência física. Valores não representam quotas ou reservas.',
    ]
    return '\n'.join(lines) + '\n'


def summarize(data):
    """Preservar o resumo textual utilizado pelo relatório A2."""
    return render_summary(validate_inventory(data))


def parse_report(payload, *, output_format='text', nvidia_payload=None, process_limits=False):
    if len(payload) > MAX_INPUT:
        raise ValueError('inventário demasiado extenso')
    try:
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        limits_text = ''
        if process_limits:
            if __package__:
                from . import process_limits_summary as limits
            else:
                import process_limits_summary as limits
            projection = limits.project(data)
            report = projection['inventory_summary']
            if output_format == 'text':
                limits_text = limits.render(projection['limits'])
        else:
            report = projection = validate_inventory(data)
        if nvidia_payload is not None:
            # O resumo JSON v1 é um contrato fechado consumido pela comparação
            # e pelo A2; a consulta NVIDIA só entra na apresentação textual.
            if output_format != 'text':
                raise ValueError('NVIDIA apenas no formato de texto.')
            if len(nvidia_payload) > NVIDIA_MAX_INPUT:
                raise ValueError('consulta NVIDIA demasiado extensa')
            nvidia = validate_nvidia(json.loads(
                nvidia_payload.decode('utf-8'), object_pairs_hook=unique_object,
                parse_constant=reject_constant))
            return render_summary(report) + limits_text + render_nvidia(nvidia)
        if output_format == 'text':
            return render_summary(report) + limits_text
        if output_format != 'json':
            raise ValueError('Formato de saída não suportado.')
        return json.dumps(projection, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n'
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        # Não copiar campos de entrada para diagnósticos; dados malformados não
        # podem produzir um relatório parcialmente válido.
        raise ValueError('inventário inválido ou incoerente') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--process-limits', action='store_true',
                        help='Validar a observação de processo v1 com inventário v6 incorporado.')
    parser.add_argument('--input', type=Path, metavar='FICHEIRO',
                        help='inventário v6 guardado; não consultar stdin')
    parser.add_argument('--format', choices=('text', 'json'), default='text',
                        help='formato de saída (por defeito: texto)')
    parser.add_argument('--nvidia', type=Path, metavar='FICHEIRO',
                        help='resultado guardado de nvidia_inventory.py; apenas com --format text')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    if args.nvidia is not None and args.format != 'text':
        parser.error('--nvidia só é suportado com --format text')
    try:
        # Ambos os transportes aplicam o mesmo limite e validador.
        payload = (read_regular_file(args.input, MAX_INPUT) if args.input is not None
                   else read_stdin(MAX_INPUT))
        # O excesso da entrada principal já é conclusivo; não consultar
        # o ficheiro opcional nem trocar este erro por uma falha de transporte.
        if len(payload) > MAX_INPUT:
            raise ValueError('inventário demasiado extenso')
        nvidia_payload = (read_regular_file(args.nvidia, NVIDIA_MAX_INPUT)
                          if args.nvidia is not None else None)
        report = parse_report(payload, output_format=args.format,
                              nvidia_payload=nvidia_payload, process_limits=args.process_limits)
    except ValueError:
        return report_error('Inventário inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish(report.encode('utf-8'), args.output)


if __name__ == '__main__':
    exit_cli(main())
