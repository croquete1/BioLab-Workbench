"""F12.2 (preparação): pacote de fonte reproduzível, SBOM CycloneDX e SHA256SUMS.

Lê os objetos de um commit Git, nunca a árvore de trabalho: alterações locais,
ficheiros não versionados e conversões de fim de linha não entram no pacote.
Duas execuções no mesmo commit produzem os mesmos bytes, em Windows e Linux.

Não compila nem inclui binários, não descarrega dependências e não publica
nada. Não é uma release: não assina, não prova autenticidade nem valida a
instalação a partir do pacote.
"""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from zipfile import ZIP_STORED, ZipFile, ZipInfo

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
else:
    from cli_exit import exit_cli, report_error, write_output

ROOT = Path(__file__).resolve().parents[1]
FIXED_DATE = (1980, 1, 1, 0, 0, 0)
# Modos Git aceites e atributos Unix correspondentes no ZIP.
MODES = {'100644': 0o100644, '100755': 0o100755}
# Caminhos portáveis: sem espaços, controlos, '\\', ':' nem componentes vazios.
PATH_PATTERN = re.compile(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*')
MAX_FILES = 4096
MAX_TOTAL_BYTES = 64 * 1024 * 1024
COMMIT_FILE = 'BIOLAB-COMMIT.txt'

# Licenças declaradas das dependências fixadas no Cargo.lock, como registadas
# em docs/CORE.md ("Dependência Windows"). Qualquer pacote novo, removido ou
# com outra versão faz o SBOM falhar até esta tabela ser revista.
DEPENDENCIES = {
    ('winapi-util', '0.1.11'): ('Unlicense OR MIT', 'windows'),
    ('windows-sys', '0.61.2'): ('MIT OR Apache-2.0', 'windows'),
    ('windows-link', '0.2.1'): ('MIT OR Apache-2.0', 'windows'),
}
CRATES_IO = 'registry+https://github.com/rust-lang/crates.io-index'


def git(*args, input_bytes=None):
    """Comando Git fixo no checkout do projeto; nunca vindo da entrada."""
    result = subprocess.run(['git', *args], cwd=ROOT, input=input_bytes,
                            capture_output=True, timeout=60, check=False)
    if result.returncode != 0:
        raise ValueError(f'git {args[0]} falhou')
    return result.stdout


def resolve_commit(revision):
    if not re.fullmatch(r'[A-Za-z0-9_./^~-]{1,128}', revision) or revision.startswith('-'):
        raise ValueError('revisão inválida')
    commit = git('rev-parse', '--verify', '--end-of-options',
                 f'{revision}^{{commit}}').decode('ascii').strip()
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('commit inválido')
    return commit


def tree_entries(commit):
    """(caminho, modo Git, id do blob) por ordem de caminho; recusa o que não é ficheiro."""
    raw = git('ls-tree', '-r', '-z', '--full-tree', commit)
    entries = []
    for record in raw.split(b'\0'):
        if not record:
            continue
        meta, _, path = record.partition(b'\t')
        mode, kind, object_id = meta.decode('ascii').split(' ')
        entries.append((path.decode('utf-8'), mode, kind, object_id))
    return validate_entries(entries)


def validate_entries(entries):
    if not entries or len(entries) > MAX_FILES:
        raise ValueError('número de ficheiros fora dos limites')
    result = []
    for path, mode, kind, object_id in entries:
        # Ligações simbólicas (120000) e submódulos (160000) não pertencem ao pacote.
        if kind != 'blob' or mode not in MODES:
            raise ValueError(f'entrada não suportada: {path!r} ({mode})')
        if (not PATH_PATTERN.fullmatch(path) or path == COMMIT_FILE
                or any(part in ('.', '..') for part in path.split('/'))):
            raise ValueError(f'caminho não suportado: {path!r}')
        result.append((path, mode, object_id))
    result.sort(key=lambda entry: entry[0].encode('utf-8'))
    if len({path.lower() for path, _, _ in result}) != len(result):
        # Colisões que só diferem na capitalização dariam pacotes diferentes em Windows.
        raise ValueError('caminhos que diferem só na capitalização')
    return result


def read_blobs(object_ids):
    """Lê todos os blobs com uma única chamada `git cat-file --batch`."""
    output = git('cat-file', '--batch',
                 input_bytes=''.join(f'{oid}\n' for oid in object_ids).encode('ascii'))
    blobs, offset = [], 0
    for oid in object_ids:
        end = output.index(b'\n', offset)
        header = output[offset:end].decode('ascii').split(' ')
        if len(header) != 3 or header[0] != oid or header[1] != 'blob':
            raise ValueError('resposta inesperada do git cat-file')
        size = int(header[2])
        start = end + 1
        blobs.append(output[start:start + size])
        if output[start + size:start + size + 1] != b'\n':
            raise ValueError('resposta truncada do git cat-file')
        offset = start + size + 1
    if offset != len(output):
        raise ValueError('resposta inesperada do git cat-file')
    return blobs


def package_version(files):
    manifest = tomllib.loads(files['Cargo.toml'].decode('utf-8'))
    version = manifest['package']['version']
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('versão do pacote inválida')
    return manifest['package']['name'], version, manifest['package']['license']


def build_zip(prefix, entries, blobs, commit):
    """ZIP sem compressão, ordem fixa, data fixa e atributos só do modo Git."""
    total = sum(len(blob) for blob in blobs)
    if total > MAX_TOTAL_BYTES:
        raise ValueError('pacote de fonte demasiado extenso')
    output = io.BytesIO()
    members = [(path, MODES[mode], blob) for (path, mode, _), blob in zip(entries, blobs)]
    members.append((COMMIT_FILE, 0o100644, f'{commit}\n'.encode('ascii')))
    members.sort(key=lambda member: member[0].encode('utf-8'))
    with ZipFile(output, 'w', ZIP_STORED) as archive:
        for path, mode, data in members:
            info = ZipInfo(f'{prefix}/{path}', date_time=FIXED_DATE)
            info.create_system = 3
            info.external_attr = mode << 16
            archive.writestr(info, data, compress_type=ZIP_STORED)
    return output.getvalue()


def purl(name, version):
    return f'pkg:cargo/{name}@{version}'


def build_sbom(lock_text, root_name, root_version, root_license, commit):
    """SBOM CycloneDX 1.6 sem carimbo temporal nem número de série aleatório."""
    lock = tomllib.loads(lock_text)
    if lock.get('version') != 4:
        raise ValueError('versão do Cargo.lock não suportada')
    packages = {}
    for package in lock['package']:
        key = (package['name'], package['version'])
        if key in packages:
            raise ValueError('pacote repetido no Cargo.lock')
        packages[key] = package
    root_key = (root_name, root_version)
    if root_key not in packages or 'source' in packages[root_key]:
        raise ValueError('pacote próprio ausente do Cargo.lock')
    external = {key: value for key, value in packages.items() if key != root_key}
    if set(external) != set(DEPENDENCIES):
        raise ValueError('dependências do Cargo.lock diferentes da tabela de licenças revista')

    def reference(entry):
        # Cargo.lock v4 escreve "nome" ou "nome versão" quando há ambiguidade.
        parts = entry.split(' ')
        candidates = [key for key in packages if key[0] == parts[0]
                      and (len(parts) == 1 or key[1] == parts[1])]
        if len(candidates) != 1:
            raise ValueError('dependência ambígua no Cargo.lock')
        return purl(*candidates[0])

    components = []
    for (name, version), package in sorted(external.items()):
        license_expression, platform = DEPENDENCIES[(name, version)]
        checksum = package.get('checksum', '')
        if package.get('source') != CRATES_IO or not re.fullmatch(r'[0-9a-f]{64}', checksum):
            raise ValueError('origem ou checksum de dependência inválidos')
        components.append({
            'type': 'library',
            'bom-ref': purl(name, version),
            'name': name,
            'version': version,
            'purl': purl(name, version),
            # SHA-256 do ficheiro .crate, tal como fixado no Cargo.lock.
            'hashes': [{'alg': 'SHA-256', 'content': checksum}],
            'licenses': [{'expression': license_expression}],
            'properties': [{'name': 'biolab:platform', 'value': platform}],
        })
    dependencies = [{
        'ref': purl(*key),
        'dependsOn': sorted(reference(entry) for entry in packages[key].get('dependencies', [])),
    } for key in sorted(packages)]
    sbom = {
        'bomFormat': 'CycloneDX',
        'specVersion': '1.6',
        'version': 1,
        'metadata': {
            'component': {
                'type': 'application',
                'bom-ref': purl(root_name, root_version),
                'name': root_name,
                'version': root_version,
                'purl': purl(root_name, root_version),
                'licenses': [{'license': {'id': root_license}}],
                'properties': [
                    {'name': 'biolab:commit', 'value': commit},
                    {'name': 'biolab:python', 'value': 'biblioteca padrão apenas'},
                ],
            },
        },
        'components': components,
        'dependencies': dependencies,
    }
    return (json.dumps(sbom, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')


def build_release(revision='HEAD'):
    """Devolve {nome: bytes} dos três artefactos; não escreve nada."""
    commit = resolve_commit(revision)
    entries = tree_entries(commit)
    blobs = read_blobs([object_id for _, _, object_id in entries])
    files = {path: blob for (path, _, _), blob in zip(entries, blobs)}
    if 'Cargo.toml' not in files or 'Cargo.lock' not in files:
        raise ValueError('Cargo.toml ou Cargo.lock ausentes do commit')
    name, version, license_id = package_version(files)
    stem = f'biolab-workbench-{version}-{commit[:12]}'
    archive = build_zip(stem, entries, blobs, commit)
    sbom = build_sbom(files['Cargo.lock'].decode('utf-8'), name, version, license_id, commit)
    artifacts = {f'{stem}-fonte.zip': archive, f'{stem}.cdx.json': sbom}
    sums = ''.join(f'{sha256(data).hexdigest()}  {artifact}\n'
                   for artifact, data in sorted(artifacts.items()))
    artifacts['SHA256SUMS'] = sums.encode('ascii')
    return artifacts


def write_release(artifacts, output):
    """Cria um diretório novo; nunca substitui ficheiros existentes."""
    output.mkdir()
    for artifact, data in artifacts.items():
        with (output / artifact).open('xb') as stream:
            stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--commit', default='HEAD', help='revisão Git (por defeito: HEAD)')
    parser.add_argument('--output', type=Path, metavar='DIRETÓRIO',
                        help='diretório novo para os artefactos; sem ele, só imprime os hashes')
    args = parser.parse_args()
    try:
        artifacts = build_release(args.commit)
        if args.output is not None:
            write_release(artifacts, args.output)
    except (ValueError, KeyError, TypeError, UnicodeError, tomllib.TOMLDecodeError):
        return report_error('Commit ou metadados não suportados para o pacote de fonte.', 2)
    except (OSError, subprocess.SubprocessError):
        return report_error('Falha de leitura, escrita ou do git.', 1)
    return write_output(artifacts['SHA256SUMS'])


if __name__ == '__main__':
    exit_cli(main())
