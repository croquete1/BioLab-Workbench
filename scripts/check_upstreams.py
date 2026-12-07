"""Check the internal consistency of the documentary provenance snapshot."""
from pathlib import Path
import re

HEADER = '## Fotografia de proveniência (2026-12-07)'
REPOS = {
    'DrugClaw': 'DrugClaw/DrugClaw',
    'ToolUniverse': 'mims-harvard/ToolUniverse',
    'Biomni': 'snap-stanford/Biomni',
    'DeepMol': 'BioSystemsUM/DeepMol',
    'Mol*': 'molstar/molstar',
    'RDKit': 'rdkit/rdkit',
    'GROMACS': 'gromacs/gromacs',
    'OpenMM': 'openmm/openmm',
    'AutoDock Vina (forlilab)': 'forlilab/AutoDock-Vina',
    'MedGemma (código)': 'Google-Health/medgemma',
    'TDC (código)': 'mims-harvard/TDC',
}
# Reviewed document paths for this snapshot, not an assertion of legal validity.
LICENSE_PATHS = {name: 'LICENSE' for name in REPOS}
LICENSE_PATHS.update({
    'RDKit': 'license.txt',
    'GROMACS': 'COPYING',
    'OpenMM': 'docs-source/licenses/Licenses.txt',
})
ROW = re.compile(r'^\| ([^|]+) \| `([0-9a-f]{40})` \| (.+) \|$')
LINK = re.compile(r'^\[([^\]]+)\]\(https://github\.com/([^/]+/[^/]+)/blob/([0-9a-f]{40})/([^\s)]+)\)(?:; [^|]+)?$')
TABLE_HEADER = '| Upstream | Commit observado | Documento de licença |'


def validate(text):
    lines = text.splitlines()
    if lines.count(HEADER) != 1:
        raise ValueError('Fotografia de proveniência ausente ou duplicada.')
    section = []
    for line in lines[lines.index(HEADER) + 1:]:
        if line.startswith('#'):
            break
        section.append(line)
    if section.count(TABLE_HEADER) != 1:
        raise ValueError('Cabeçalho de proveniência ausente ou duplicado.')
    table = section[section.index(TABLE_HEADER) + 1:]
    if not table or table[0] != '|---|---|---|':
        raise ValueError('Separador da tabela inválido.')
    seen = set()
    for line in table[1:]:
        if not line.strip():
            continue
        row = ROW.fullmatch(line)
        if not row:
            raise ValueError('Linha de proveniência inválida.')
        name, sha, document = row.groups()
        link = LINK.fullmatch(document)
        if name not in REPOS or name in seen or not link:
            raise ValueError('Entrada desconhecida, duplicada ou sem fonte fixa.')
        _, repository, linked_sha, path = link.groups()
        if repository != REPOS[name] or linked_sha != sha or path != LICENSE_PATHS[name]:
            raise ValueError('A fonte não corresponde ao repositório, SHA e documento de licença esperados.')
        seen.add(name)
    if seen != set(REPOS):
        raise ValueError('Inventário de proveniência incompleto.')
    return len(seen)


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    count = validate((root / 'docs/UPSTREAMS.md').read_text(encoding='utf-8'))
    print(f'{count} referências coerentes; sem verificação remota, jurídica ou científica.')
