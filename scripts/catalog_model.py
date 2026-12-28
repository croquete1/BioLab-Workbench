"""Modelo declarativo comum às apresentações e à conferência do catálogo."""
import json
from copy import deepcopy

from . import a2_process_limits as process, a2_resource_changes as changes
from . import adapter_catalog as catalog, adapter_resources as resources
from .panel_contract import require


def encode(value: dict) -> bytes:
    text = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
    return (text + '\n').encode('utf-8')


def _prepare(inventory: dict, *, inventory_kind: str = 'inventory', nvidia: dict | None = None,
             free_vram: dict | None = None) -> resources._Observations:
    return resources._prepare(inventory, inventory_kind, nvidia, free_vram)


def _project(side: resources._Observations) -> dict:
    # A exportação só admite os resumos fechados. Não conservar CPU, PCI ou caminhos em bruto.
    inventory = side.inventory
    kind = 'summary'
    if side.limits is not None:
        kind = 'process-summary'
        inventory = dict(schema_version=1, scope='declared_process_summary',
                         inventory_summary=inventory, limits=side.limits,
                         **dict.fromkeys(process.limits.GUARDS, False))
    # Cada lado é uma fotografia independente, mesmo se o chamador reutilizar
    # a mesma observação; não partilhar limites nem distribuições guardadas.
    return deepcopy(dict(inventory=inventory, inventory_kind=kind,
                         nvidia=side.nvidia, free_vram=side.free_vram))


def calculate(descriptors: dict, previous: dict, current: dict, *,
              byte_limit: int | None = None) -> tuple[dict, dict]:
    """Validar entradas antes da primeira linha. Cada lado é projetado uma única vez."""
    catalog.validate_catalog(descriptors)
    before, after = _prepare(**previous), _prepare(**current)
    entries = []
    remaining = byte_limit
    for descriptor in descriptors['descriptors']:
        left = resources._build_validated(descriptor, before)
        right = resources._build_validated(descriptor, after)
        entry = {
            'adapter_id': descriptor['adapter_id'], 'adapter_version': descriptor['adapter_version'],
            'resources': changes.compare_resources(left, right),
            'process_limits': process.compare(left.get('process_limits'), right.get('process_limits')),
        }
        if remaining is not None:
            # Limite inferior para o JSON final. Evitar materializar toda uma matriz excessiva.
            remaining -= len(encode(entry))
            require(remaining >= 0)
        entries.append(entry)
    report = {
        'schema_version': 1, 'scope': 'declared_catalog_changes',
        'descriptor_count': len(entries), 'entries': entries,
        'same_host_verified': False, 'chronology_verified': False,
        'backend_verified': False, 'device_identity_verified': False,
        **dict.fromkeys(catalog.FLAGS, False),
    }
    return report, dict(previous=_project(before), current=_project(after))


def compare(descriptors: dict, previous: dict, current: dict) -> dict:
    """Comparação sem publicação nem autorização."""
    report, _ = calculate(descriptors, previous, current)
    return report
