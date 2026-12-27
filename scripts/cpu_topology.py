"""Topologia de CPU observada no sysfs, sem inferir capacidade de execução."""
from functools import lru_cache
from pathlib import Path
import re

if __package__:
    from .sysfs_text import scalar_token
else:
    from sysfs_text import scalar_token

MAX_CPUS = 4096
MAX_CPU_ID = 65535
MAX_LIST_LENGTH = 65536
CPU_ITEM = re.compile(r'([0-9]{1,5})(?:-([0-9]{1,5}))?')


def parse_cpu_list(text):
    """Interpreta listas do kernel; rejeita intervalos inválidos e sobrepostos."""
    if len(text) > MAX_LIST_LENGTH:
        raise ValueError('lista de CPUs demasiado extensa')
    result = set()
    items = scalar_token(text).split(',')
    single = len(items) == 1
    for item in items:
        match = CPU_ITEM.fullmatch(item)
        if not match:
            raise ValueError('lista de CPUs inválida')
        start = int(match[1])
        end = int(match[2]) if match[2] is not None else start
        if start > end or end > MAX_CPU_ID or len(result) + end - start + 1 > MAX_CPUS:
            raise ValueError('intervalo de CPUs fora dos limites')
        # Um intervalo isolado não precisa de conjuntos mutáveis intermédios.
        if single:
            return frozenset(range(start, end + 1))
        # Nas listas dispersas, evitar criar um set por identidade isolada.
        if start == end:
            if start in result:
                raise ValueError('CPU duplicada')
            result.add(start)
            continue
        group = set(range(start, end + 1))
        if result & group:
            raise ValueError('CPU duplicada')
        result.update(group)
    # Libertar tokens antes da cópia final, como no percurso anterior.
    del items
    return frozenset(result)


def read_cpu_list(path, parse=None):
    # Limita a leitura antes de interpretar ou expandir intervalos.
    with path.open('r', encoding='ascii', newline='') as stream:
        return (parse_cpu_list if parse is None else parse)(stream.read(MAX_LIST_LENGTH + 1))


def topology_result(status, online=None, groups=None):
    return {'status': status, 'source': 'linux_sysfs',
            'online_logical_count': online, 'reported_core_group_count': groups}


def linux_topology(root=Path('/sys/devices/system/cpu')):
    """Conta grupos de CPUs online descritos pelo kernel, não núcleos físicos garantidos."""
    try:
        online = read_cpu_list(root / 'online')
    except OSError:
        return topology_result('unavailable')
    except ValueError:
        return topology_result('invalid')

    # Relê cada CPU: só reutiliza a validação de conteúdo idêntico já lido.
    # Uma entrada por levantamento limita a memória e não atravessa amostras.
    @lru_cache(maxsize=1)
    def online_siblings(text):
        return parse_cpu_list(text) & online

    # Cada grupo aceite é disjunto dos anteriores e partilhado pelos seus membros.
    # Assim, mesmo uma resposta incoerente não acumula uma cópia por CPU.
    groups = {}
    group_count = 0
    status = 'observed'
    for cpu in sorted(online):
        directory = root / f'cpu{cpu}' / 'topology'
        try:
            try:
                group = read_cpu_list(directory / 'core_cpus_list', online_siblings)
            except FileNotFoundError:
                group = read_cpu_list(directory / 'thread_siblings_list', online_siblings)
            if cpu not in group:
                raise ValueError('CPU ausente do próprio grupo')
            previous = groups.get(cpu)
            if previous is not None:
                if previous is not group and previous != group:
                    raise ValueError('grupos de CPUs incoerentes')
            else:
                if any(member in groups for member in group):
                    raise ValueError('grupos de CPUs sobrepostos')
                groups.update((member, group) for member in group)
                group_count += 1
        except OSError:
            if status != 'invalid':
                status = 'partial'
        except ValueError:
            status = 'invalid'

    # Uma alteração da lista online invalida a contagem deste levantamento.
    try:
        if read_cpu_list(root / 'online') != online:
            return topology_result('unstable')
    except OSError:
        return topology_result('unavailable')
    except ValueError:
        return topology_result('invalid')

    if status != 'observed':
        return topology_result(status, len(online))
    return topology_result('observed', len(online), group_count)


def inventory(system):
    if system == 'Linux':
        return linux_topology()
    if system == 'Windows':
        if __package__:
            from . import windows_cpu
        else:
            import windows_cpu
        return windows_cpu.inventory()
    return {'status': 'unsupported', 'source': None,
            'online_logical_count': None, 'reported_core_group_count': None}
