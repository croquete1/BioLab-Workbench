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

# Blobs Git dos documentos principais observados no lote de 2026-12-08.
# Não são digests de distribuição nem prova de direitos de utilização.
EXPECTED_LICENSE_BLOBS = {
    'DrugClaw': 'b21f1ce9050ab1ffa5a5e6d18a6ba7fa9381a121',
    'ToolUniverse': '7a25c9590b413d27ec5022c0db3ac7fc78b6a84d',
    'Biomni': '261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64',
    'DeepMol': '592b31d63342831ccba9198579166886b05d56a1',
    'Mol*': '28cd5a5a9fa4ddcf561eaab15bfcd47b0d0b71cc',
    'RDKit': 'a44b4f5514d036de96f06f3cded34f634fd14cde',
    'GROMACS': '58af0d3787aec7d6f8d833535d64879156e7ec23',
    'OpenMM': 'e87905a0f3a46cc8a3c3b2cd0cba6405b5ae5516',
    'AutoDock Vina (forlilab)': 'd645695673349e3947e8e5ae42332d0ac3164cd7',
    'MedGemma (código)': 'd645695673349e3947e8e5ae42332d0ac3164cd7',
    'TDC (código)': '2a7316d89723c9117c73eba2686db20bbc752968',
}
LICENSE_BLOB_SECTION = '## Verificação adicional de licenciamento — 2026-12-08'
LICENSE_BLOB_HEADER = '| Candidato | Documento principal — blob Git | Observação documental |'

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
ROW = re.compile(r'^\| ([^|]+) \| `([0-9a-f]{40})` \| ([^|]+) \|$')
LINK = re.compile(r'^\[([^\]]+)\]\(https://github\.com/([^/]+/[^/]+)/blob/([0-9a-f]{40})/([^\s)]+)\)(; [^|]+)?$')
RAW_HTML = re.compile(r'<(?:/?[A-Za-z][A-Za-z0-9-]*(?=[\s/>]|$)|[!?])')
FENCE = re.compile(r'^[ \t]*(?:`{3,}|~{3,})')
HEADING = re.compile(r'^#{1,6}(?:[ \t]+|$)')
TABLE_HEADER = '| Upstream | Commit observado | Documento de licença |'


def markdown_lines(text):
    """Impede que separadores não Markdown criem linhas de tabela fictícias."""
    if re.search(r'[\x0b\x0c\x1c-\x1e\x85\u2028\u2029]', text):
        raise ValueError('Inventário contém separadores de linha não admitidos.')
    return text.replace('\r\n', '\n').replace('\r', '\n').split('\n')


def reject_detached_rows(lines, columns, label):
    """Impede linhas de tabela adicionais na mesma secção após o bloco revisto."""
    for line in lines:
        if HEADING.match(line):
            break
        # A tabela canónica exige pipes externos, mas uma linha com indentação
        # ou sem pipe inicial também pode ser apresentada como tabela Markdown.
        if line.lstrip(' \t').startswith('|') or line.count('|') >= columns - 1:
            raise ValueError(f'Linhas soltas na tabela {label}.')


def validate(text):
    lines = markdown_lines(text)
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


def validate_license_blobs(text):
    """Confirma a correspondência candidato/blob; não interpreta alegações jurídicas."""
    lines = markdown_lines(text)
    if lines.count(LICENSE_BLOB_SECTION) != 1 or lines.count(LICENSE_BLOB_HEADER) != 1:
        raise ValueError('Tabela de blobs de licença ausente ou duplicada.')
    start = lines.index(LICENSE_BLOB_SECTION)
    index = lines.index(LICENSE_BLOB_HEADER)
    if index <= start + 1 or lines[index - 1].strip():
        raise ValueError('Cabeçalho de blobs fora da secção ou sem linha em branco.')
    if any(HEADING.match(line) for line in lines[start + 1:index]):
        raise ValueError('Tabela de blobs fora da secção de licenciamento.')
    if lines[index + 1:index + 2] != ['|---|---|---|']:
        raise ValueError('Separador da tabela de blobs inválido.')
    seen = set()
    for line in lines[index + 2:]:
        if not line.strip():
            break
        row = ROW.fullmatch(line)
        if not row:
            raise ValueError('Linha de blob de licença inválida.')
        name, blob, observation = row.groups()
        # Dois candidatos podem partilhar o mesmo blob (texto de licença idêntico).
        # A unicidade é por candidato, não pelo conteúdo do documento.
        if (name in seen or name not in REPOS or
                blob != EXPECTED_LICENSE_BLOBS.get(name) or not observation.strip()):
            raise ValueError('Candidato ou blob de licença divergente da fotografia revista.')
        seen.add(name)
    if seen != set(REPOS):
        raise ValueError('Inventário de blobs de licença incompleto.')
    # Não aceitar uma segunda sequência de linhas da mesma tabela separada por
    # espaços em branco: o Markdown não as apresenta como uma única tabela.
    reject_detached_rows(lines[index + 2 + len(seen):], 3, 'de blobs de licença')
    return len(seen)


SUMMARY_HEADER = '| Projeto | Licença de código (preliminar) | Utilização proposta | Gate |'
# O resumo não pode contradizer a fotografia que o gate já verifica.
SUMMARY_NAMES = {name: name for name in REPOS}
SUMMARY_NAMES.update({
    'AutoDock Vina (forlilab)': 'AutoDock Vina',
    'MedGemma (código)': 'MedGemma',
    'TDC (código)': 'TDC',
})
SUMMARY_LABELS = dict(LICENSE_LABELS)
SUMMARY_LABELS.update({
    'RDKit': 'BSD-3-Clause (documento principal)',
    'GROMACS': 'LGPL-2.1 (texto COPYING); componentes por rever',
    'OpenMM': 'MIT/LGPL e componentes; âmbito por rever',
    'AutoDock Vina (forlilab)': 'Apache-2.0 (documento principal)',
    'MedGemma (código)': 'Apache-2.0 (código); pesos por rever',
    'TDC (código)': 'MIT (código); datasets por rever',
})


def validate_summary(text):
    """Verifica identidade e licença do resumo, não o mérito dos usos propostos."""
    lines = markdown_lines(text)
    if lines.count(SUMMARY_HEADER) != 1:
        raise ValueError('Tabela-resumo ausente ou duplicada.')
    index = lines.index(SUMMARY_HEADER)
    if (index == 0 or lines[index - 1].strip()
            or HEADER not in lines or index >= lines.index(HEADER)
            or lines[index + 1:index + 2] != ['|---|---|---|---|']):
        raise ValueError('Cabeçalho da tabela-resumo inválido.')
    expected = {
        f'[{SUMMARY_NAMES[name]}](https://github.com/{repo})'.lower(): name
        for name, repo in REPOS.items()
    }
    seen = set()
    for line in lines[index + 2:]:
        if not line.strip():
            break
        row = re.fullmatch(r'\| ([^|]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|', line)
        if not row:
            raise ValueError('Linha da tabela-resumo inválida.')
        project, label, purpose, gate = row.groups()
        # Os nomes e URLs revistos são ASCII. Casefold Unicode também aceita
        # caracteres distintos, como o s longo e o sinal Kelvin, que não
        # identificam necessariamente o mesmo repositório no destino.
        name = expected.get(project.lower()) if project.isascii() else None
        if (name is None or name in seen or label != SUMMARY_LABELS[name]
                or not purpose.strip() or not gate.strip()):
            raise ValueError('Resumo divergente da fotografia revista.')
        seen.add(name)
    if seen != set(REPOS):
        raise ValueError('Tabela-resumo incompleta.')
    reject_detached_rows(lines[index + 2 + len(seen):], 4, 'de resumo')


def validate_document(text):
    count = validate(text)
    validate_license_blobs(text)
    validate_summary(text)
    return count


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    count = validate_document((root / 'docs/UPSTREAMS.md').read_text(encoding='utf-8'))
    print(f'{count} referências, blobs e resumo de licenças coerentes; sem verificação remota, jurídica ou científica.')
