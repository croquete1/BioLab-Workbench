"""Validação de consistência dos metadados v1 usados nas fixtures do painel.

Não verifica conteúdos, não concede autorização e não executa a CLI.
"""
import re

MAX_REFERENCES = 256
STATES = ('added', 'removed', 'changed', 'unchanged')
COMMON = {'schema_version', 'format_valid', 'content_verified', 'review_verified'}
IDENTIFIER = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?')
DIGEST = re.compile(r'[0-9a-f]{64}')
_REFERENCE_FIELDS = frozenset({'identifier', 'sha256'})
_COMPARISON_ENTRY_FIELDS = frozenset({'identifier', 'state', 'previous_sha256', 'current_sha256'})


def require(condition):
    if not condition:
        raise ValueError('Metadados declarativos v1 incoerentes.')


def fields(value, expected):
    # Evitar a chamada auxiliar no percurso válido; preservar o diagnóstico.
    if not (type(value) is dict and value.keys() == expected):
        require(False)


def header(report, extra):
    fields(report, COMMON | extra)
    # bool é um subtipo de int: rejeitar True como versão ou contagem.
    require(type(report['schema_version']) is int and report['schema_version'] == 1)
    require(report['format_valid'] is True)
    require(report['content_verified'] is False and report['review_verified'] is False)


def identity(value):
    if not (type(value) is str and IDENTIFIER.fullmatch(value) is not None):
        require(False)


def digest(value):
    if not (type(value) is str and DIGEST.fullmatch(value) is not None
            and value != '0' * 64):
        require(False)


def count(value, maximum):
    if not (type(value) is int and 0 <= value <= maximum):
        require(False)


def validate_references(report):
    """Confirmar a estrutura de descrição, sem alterar a ordem declarada."""
    header(report, {'reference_count', 'references'})
    entries = report['references']
    require(type(entries) is list and 1 <= len(entries) <= MAX_REFERENCES)
    count(report['reference_count'], MAX_REFERENCES)
    require(report['reference_count'] == len(entries))
    seen = set()
    for entry in entries:
        fields(entry, _REFERENCE_FIELDS)
        identifier = entry['identifier']
        identity(identifier)
        digest(entry['sha256'])
        require(identifier not in seen)
        seen.add(identifier)


def validate_comparison(report):
    """Confrontar contagens e estados declarados com os digests de cada lado."""
    header(report, {'entries', *STATES})
    entries = report['entries']
    require(type(entries) is list and 1 <= len(entries) <= 2 * MAX_REFERENCES)
    actual = dict.fromkeys(STATES, 0)
    previous_id = ''
    for entry in entries:
        fields(entry, _COMPARISON_ENTRY_FIELDS)
        identifier = entry['identifier']
        identity(identifier)
        # O produtor Rust devolve uma união ordenada e sem duplicados.
        require(identifier > previous_id)
        previous_id = identifier
        old, new = entry['previous_sha256'], entry['current_sha256']
        require(old is not None or new is not None)
        if old is not None:
            digest(old)
        if new is not None:
            digest(new)
        expected = ('added' if old is None else 'removed' if new is None
                    else 'unchanged' if old == new else 'changed')
        require(entry['state'] == expected)
        actual[expected] += 1
    for state, total in actual.items():
        count(report[state], MAX_REFERENCES)
        require(report[state] == total)
    # Cada manifesto de origem tem pelo menos uma referência e no máximo 256.
    common = actual['changed'] + actual['unchanged']
    require(1 <= common + actual['removed'] <= MAX_REFERENCES)
    require(1 <= common + actual['added'] <= MAX_REFERENCES)


def validate_manifest_pair(references, comparison):
    """Conferir o lado atual sem depender da ordem original das referências."""
    validate_references(references)
    validate_comparison(comparison)
    declared = {entry['identifier']: entry['sha256']
                for entry in references['references']}
    current = {entry['identifier']: entry['current_sha256']
               for entry in comparison['entries'] if entry['current_sha256'] is not None}
    if declared != current:
        raise ValueError('Descrição não coincide com o manifesto atual.')


def validate_pair_document(data):
    fields(data, {'schema_version', 'references', 'comparison'})
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    validate_manifest_pair(data['references'], data['comparison'])


# Descritor de adaptador v1: espelha os limites do contrato Rust (src/adapter.rs).
# São limites de plausibilidade do formato, não quotas nem capacidade observada.
BACKENDS = ('cpu', 'cuda', 'rocm', 'sycl')
ADAPTER_FIELDS = {'schema_version', 'format_valid', 'adapter_id', 'adapter_version', 'backend',
                  'requirements', 'network', 'artifact_sha256', 'artifact_verified',
                  'resources_reserved', 'execution_authorized', 'review_verified'}
REQUIREMENT_LIMITS = {'cpu_threads': (1, 1_024), 'memory_mib': (1, 1_048_576),
                      'vram_mib': (0, 1_048_576), 'disk_mib': (0, 16_777_216),
                      'timeout_s': (1, 604_800)}
VERSION = re.compile(r'(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})')


def validate_adapter(report):
    """Confirmar a resposta de describe-adapter 1, sem conceder autorização."""
    fields(report, ADAPTER_FIELDS)
    require(type(report['schema_version']) is int and report['schema_version'] == 1)
    require(report['format_valid'] is True)
    # Os quatro indicadores são fixos no produtor: um true nunca é aceite.
    for flag in ('artifact_verified', 'resources_reserved', 'execution_authorized',
                 'review_verified'):
        require(report[flag] is False)
    identity(report['adapter_id'])
    require(type(report['adapter_version']) is str
            and VERSION.fullmatch(report['adapter_version']) is not None)
    require(report['backend'] in BACKENDS)
    require(report['network'] == 'none')
    digest(report['artifact_sha256'])
    requirements = report['requirements']
    fields(requirements, set(REQUIREMENT_LIMITS))
    for name, (minimum, maximum) in REQUIREMENT_LIMITS.items():
        value = requirements[name]
        require(type(value) is int and minimum <= value <= maximum)
    require((report['backend'] == 'cpu') == (requirements['vram_mib'] == 0))
