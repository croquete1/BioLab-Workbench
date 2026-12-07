"""Verifica a coerência da fotografia documental de proveniência fixada."""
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
# Fixar os commits observados; uma atualização exige revisão da fotografia e dos pins.
EXPECTED_SHAS = {
    'DrugClaw': '960a6e0e5935533099dcd1774f6d1280e7d59d55',
    'ToolUniverse': '60296045c6cee8e72c899e7b727e2f153847c6fa',
    'Biomni': '77488682d7f687486742a19f5177a1ea37cfb698',
    'DeepMol': '6aeeb4047e15219c981b56f217167dc04abb8ca8',
    'Mol*': 'a1748dced5c8643b5d4f22285d1543de0ba35408',
    'RDKit': '1566c608bf27b20629b3f5c3c6390c5ae247c12d',
    'GROMACS': '05a553da8ab70cec2657bb669adbc3927ba42d64',
    'OpenMM': '62e7bb9d171a8aad2934d08c6fa0e73e99edf6a4',
    'AutoDock Vina (forlilab)': 'bb64e5e26b520569a86360d69248069b5e665b3f',
    'MedGemma (código)': '311b0458271d1b632995b1167ac7475741ed8415',
    'TDC (código)': 'c310c35f27e3f506411018ac43d97b8ba23ca652',
}

# Caminhos observados nesta fotografia, sem afirmar validade jurídica.
LICENSE_PATHS = {name: 'LICENSE' for name in REPOS}
LICENSE_PATHS.update({
    'RDKit': 'license.txt',
    'GROMACS': 'COPYING',
    'OpenMM': 'docs-source/licenses/Licenses.txt',
})
# Distinguir licenças de código dos direitos de utilização de recursos.
LICENSE_LABELS = {name: 'Apache-2.0' for name in REPOS}
LICENSE_LABELS.update({
    'DeepMol': 'BSD-2-Clause',
    'Mol*': 'MIT',
    'RDKit': 'BSD-3-Clause',
    'GROMACS': 'LGPL-2.1 (texto COPYING)',
    'OpenMM': 'Licenciamento misto, MIT/LGPL e componentes',
    'TDC (código)': 'MIT',
})
LICENSE_CAVEATS = {
    'MedGemma (código)': '; não abrange automaticamente pesos',
    'TDC (código)': '; não abrange automaticamente datasets',
}
ROW = re.compile(r'^\| ([^|]+) \| `([0-9a-f]{40})` \| (.+) \|$')
LINK = re.compile(r'^\[([^\]]+)\]\(https://github\.com/([^/]+/[^/]+)/blob/([0-9a-f]{40})/([^\s)]+)\)(; [^|]+)?$')
RAW_HTML = re.compile(r'<(?:/?[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|[!?])')
FENCE = re.compile(r'^[ \t]*(?:`{3,}|~{3,})')
HEADING = re.compile(r'^#{1,6}(?:[ \t]+|$)')
TABLE_HEADER = '| Upstream | Commit observado | Documento de licença |'


def validate(text):
    lines = text.splitlines()
    # O documento tem formato restrito: não aceitar fotografias que o leitor
    # veja como texto literal, conteúdo recolhido ou comentários invisíveis.
    if any(FENCE.match(line) or RAW_HTML.search(line) or '-->' in line
           for line in lines):
        raise ValueError('Inventário não admite blocos de código ou HTML bruto.')
    if lines.count(HEADER) != 1:
        raise ValueError('Fotografia de proveniência ausente ou duplicada.')
    section = []
    for line in lines[lines.index(HEADER) + 1:]:
        if HEADING.match(line):
            break
        section.append(line)
    if section.count(TABLE_HEADER) != 1:
        raise ValueError('Cabeçalho de proveniência ausente ou duplicado.')
    header_index = section.index(TABLE_HEADER)
    if header_index == 0 or section[header_index - 1].strip():
        raise ValueError('A tabela requer uma linha em branco antes do cabeçalho.')
    table = section[header_index + 1:]
    if not table or table[0] != '|---|---|---|':
        raise ValueError('Separador da tabela inválido.')
    seen = set()
    ended = False
    for line in table[1:]:
        if not line.strip():
            ended = True
            continue
        # Uma linha vazia termina a tabela Markdown; não agregar linhas soltas.
        if ended:
            raise ValueError('Tabela de proveniência interrompida.')
        row = ROW.fullmatch(line)
        if not row:
            raise ValueError('Linha de proveniência inválida.')
        name, sha, document = row.groups()
        link = LINK.fullmatch(document)
        if name not in REPOS or name in seen or not link:
            raise ValueError('Entrada desconhecida, duplicada ou sem fonte fixa.')
        label, repository, linked_sha, path, caveat = link.groups()
        if (repository != REPOS[name] or sha != EXPECTED_SHAS[name]
                or linked_sha != sha or path != LICENSE_PATHS[name]):
            raise ValueError('A fonte não corresponde ao repositório, SHA e documento de licença esperados.')
        if label != LICENSE_LABELS[name] or (caveat or '') != LICENSE_CAVEATS.get(name, ''):
            raise ValueError('Licença ou ressalva divergente da fotografia revista.')
        seen.add(name)
    if seen != set(REPOS):
        raise ValueError('Inventário de proveniência incompleto.')
    return len(seen)


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    count = validate((root / 'docs/UPSTREAMS.md').read_text(encoding='utf-8'))
    print(f'{count} referências coerentes; sem verificação remota, jurídica ou científica.')
