"""Validação de consistência dos metadados v1 usados nas fixtures do painel.

Não verifica conteúdos, não concede autorização e não executa a CLI.
"""
import re

MAX_REFERENCES = 256
STATES = ('added', 'removed', 'changed', 'unchanged')
COMMON = {'schema_version', 'format_valid', 'content_verified', 'review_verified'}
IDENTIFIER = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?')
DIGEST = re.compile(r'[0-9a-f]{64}')


def require(condition):
    if not condition:
        raise ValueError('Metadados declarativos v1 incoerentes.')


def fields(value, expected):
    require(type(value) is dict and value.keys() == expected)


def header(report, extra):
    fields(report, COMMON | extra)
    # bool é um subtipo de int: rejeitar True como versão ou contagem.
    require(type(report['schema_version']) is int and report['schema_version'] == 1)
    require(report['format_valid'] is True)
    require(report['content_verified'] is False and report['review_verified'] is False)


def identity(value):
    require(type(value) is str and IDENTIFIER.fullmatch(value) is not None)


def digest(value):
    require(type(value) is str and DIGEST.fullmatch(value) is not None
            and value != '0' * 64)


def count(value, maximum):
    require(type(value) is int and 0 <= value <= maximum)


def validate_references(report):
    """Confirmar a estrutura de descrição, sem alterar a ordem declarada."""
    header(report, {'reference_count', 'references'})
    entries = report['references']
    require(type(entries) is list and 1 <= len(entries) <= MAX_REFERENCES)
    count(report['reference_count'], MAX_REFERENCES)
    require(report['reference_count'] == len(entries))
    seen = set()
    for entry in entries:
        fields(entry, {'identifier', 'sha256'})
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
        fields(entry, {'identifier', 'state', 'previous_sha256', 'current_sha256'})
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
