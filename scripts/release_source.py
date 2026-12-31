"""F12.2 (preparação): pacote de fonte reproduzível, SBOM CycloneDX e SHA256SUMS.

Lê os objetos de um commit Git, nunca a árvore de trabalho: alterações locais,
ficheiros não versionados e conversões de fim de linha não entram no pacote.
Duas execuções no mesmo commit produzem os mesmos bytes, em Windows e Linux.

Não compila nem inclui binários, não descarrega dependências e não publica
nada. Não é uma release: não assina, não prova autenticidade nem valida a
instalação a partir do pacote.
"""
import argparse
from hashlib import sha1, sha256
import io
import json
import os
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
# Contrato comum ao produtor e ao verificador offline.
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_SBOM = 64 * 1024
MAX_SUMS = 1024
MAX_MEMBER_PATH = 1024
MAX_PATH_COMPONENTS = 32
MAX_COMPONENT_LENGTH = 255
VERSION_PATTERN = r'(?:0|[1-9][0-9]{0,9})\.(?:0|[1-9][0-9]{0,9})\.(?:0|[1-9][0-9]{0,9})'
COMMIT_FILE = 'BIOLAB-COMMIT.txt'

# Licenças declaradas das dependências fixadas no Cargo.lock, como registadas
# em docs/QUEUE.md ("Dependência Windows"). Qualquer pacote novo, removido ou
# com outra versão faz o SBOM falhar até esta tabela ser revista.
DEPENDENCIES = {
    ('winapi-util', '0.1.11'): ('Unlicense OR MIT', 'windows'),
    ('windows-sys', '0.61.2'): ('MIT OR Apache-2.0', 'windows'),
    ('windows-link', '0.2.1'): ('MIT OR Apache-2.0', 'windows'),
}
CRATES_IO = 'registry+https://github.com/rust-lang/crates.io-index'
# Única declaração de dependências suportada no Cargo.toml. A classificação de
# plataforma da tabela acima só é verdadeira com esta condição alvo; qualquer
# outra (dependência comum, outro alvo, dev/build, patch, workspace) é recusada
# até a tabela e esta fronteira serem revistas.
# Blocos completos revistos do Cargo.lock (fonte, checksum e arestas), iguais
# ao contrato de tests/test_dependency_lock.py. O pacote próprio depende só de
# winapi-util e do módulo local de quotas. Um commit com o mesmo conjunto de pacotes mas outras arestas,
# outro checksum ou campos extra é recusado, para o grafo do SBOM nunca divergir.
NATIVE = 'biolab-native-quota'
LOCAL = {NATIVE: {'path': 'src/native-quota', 'version': '=0.1.0'}}
NATIVE_BLOCK = {'name': NATIVE, 'version': '0.1.0'}
REVIEWED_ROOT_DEPENDENCIES = [NATIVE, 'winapi-util']
REVIEWED_LOCK_PACKAGES = [
    NATIVE_BLOCK,
    {'name': 'winapi-util', 'version': '0.1.11', 'source': CRATES_IO,
     'checksum': 'c2a7b1c03c876122aa43f3020e6c3c3ee5c05081c9a00739faf7503aeba10d22',
     'dependencies': ['windows-sys']},
    {'name': 'windows-link', 'version': '0.2.1', 'source': CRATES_IO,
     'checksum': 'f0805222e57f7521d6a62e36fa9163bc891acd422f971defe97d64e70d0a4fe5'},
    {'name': 'windows-sys', 'version': '0.61.2', 'source': CRATES_IO,
     'checksum': 'ae137229bcbd6cdf0f7b80a31df61766145077ddf49416a728b02cb3921ff3fc',
     'dependencies': ['windows-link']},
]
MANIFEST_TARGETS = {"cfg(windows)": {'dependencies': {'winapi-util': '=0.1.11'}}}
MANIFEST_SECTIONS = frozenset({'package', 'dependencies', 'target'})
PACKAGE_FIELDS = frozenset({'name', 'version', 'edition', 'rust-version', 'publish',
                            'license', 'description'})


class InvalidRevision(ValueError):
    """A revisão pedida não existe ou não é um commit (código 2)."""


def run_git(root, *args, input_bytes=None):
    """Executa o git só sobre objetos locais, sem rede, substituições nem GIT_* herdadas.

    - `git replace` (refs/replace) faria `ls-tree`/`cat-file` ler outro commit
      sem mudar o SHA resolvido; GIT_DIR, GIT_OBJECT_DIRECTORY e semelhantes
      redirecionariam a leitura para outro repositório.
    - Num clone parcial, `ls-tree -l` e `cat-file` descarregariam os blobs em
      falta (lazy fetch). GIT_NO_LAZY_FETCH (Git ≥ 2.45) e GIT_ALLOW_PROTOCOL
      vazio (nenhum transporte permitido, em qualquer versão) impedem-no, e
      resolve_commit recusa clones parciais antes de ler objetos.
    - Sem pedidos de credenciais: terminal e askpass desativados.
    """
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith('GIT_')
                   and key.upper() not in ('SSH_ASKPASS', 'SSH_ASKPASS_REQUIRE')}
    environment.update({
        'GIT_NO_REPLACE_OBJECTS': '1',
        'GIT_NO_LAZY_FETCH': '1',
        'GIT_ALLOW_PROTOCOL': '',
        'GIT_TERMINAL_PROMPT': '0',
        'GIT_ASKPASS': '',
    })
    return subprocess.run(['git', '--no-replace-objects', '-c', 'protocol.allow=never',
                           '-c', 'credential.helper=', '-c', 'core.askPass=', *args],
                          cwd=root, env=environment, input=input_bytes,
                          capture_output=True, timeout=60, check=False)


def git(root, *args, input_bytes=None):
    """Comando Git fixo no checkout indicado; nunca vindo da entrada.

    Falhas do processo Git são operacionais (OSError, código 1). Só a
    resolução da revisão distingue uma revisão inexistente (código 2).
    """
    result = run_git(root, *args, input_bytes=input_bytes)
    if result.returncode != 0:
        raise OSError(f'git {args[0]} falhou')
    return result.stdout


def resolve_commit(revision, root=ROOT):
    if not re.fullmatch(r'[A-Za-z0-9_./^~-]{1,128}', revision) or revision.startswith('-'):
        raise InvalidRevision('revisão inválida')
    # Confirmar primeiro que é um repositório: uma falha aqui é operacional.
    toplevel = git(root, 'rev-parse', '--show-toplevel').decode('utf-8').strip()
    if not os.path.samefile(toplevel, root):
        # Um checkout incompleto dentro de outro repositório resolveria o HEAD
        # do repositório pai e empacotaria a árvore errada.
        raise ValueError('a raiz do repositório Git não é a raiz esperada do checkout')
    partial = run_git(root, 'config', '--get-regexp',
                      r'^(extensions\.partialclone|remote\..*\.(promisor|partialclonefilter))$')
    if partial.returncode == 0 or partial.stdout:
        # Clone parcial: objetos em falta seriam descarregados ou o pacote ficaria
        # incompleto. Recusar antes de ler qualquer árvore ou blob.
        raise ValueError('clone parcial (promisor) não suportado')
    if partial.returncode != 1:
        raise OSError('git config falhou')
    grafts = git(root, 'rev-parse', '--git-path', 'info/grafts').decode('utf-8').strip()
    if (Path(root) / grafts).exists():
        # Os enxertos (grafts, obsoletos) alteram a história lida sem mudar SHAs.
        raise ValueError('repositório com info/grafts não suportado')
    result = run_git(root, 'rev-parse', '--verify', '--quiet', '--end-of-options',
                     f'{revision}^{{commit}}')
    if result.returncode != 0:
        raise InvalidRevision('revisão inexistente ou que não é um commit')
    commit = result.stdout.decode('ascii').strip()
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise InvalidRevision('commit inválido')
    return commit


def tree_entries(commit, root=ROOT):
    """(caminho, modo, id, tamanho) por ordem; recusa o que não é ficheiro portável."""
    raw = git(root, 'ls-tree', '-r', '-z', '-l', '--full-tree', commit)
    entries = []
    for record in raw.split(b'\0'):
        if not record:
            continue
        meta, _, path = record.partition(b'\t')
        mode, kind, object_id, size = meta.decode('ascii').split()
        entries.append((path.decode('utf-8'), mode, kind, object_id,
                        int(size) if size.isdigit() else -1))
    return validate_entries(entries)


# Nomes de dispositivo do Windows, reservados em qualquer diretório e com
# qualquer extensão (por exemplo, CON.txt ou nul).
WINDOWS_RESERVED = re.compile(r'(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\..*)?', re.IGNORECASE)


def validate_entries(entries):
    """Só ficheiros regulares, com caminhos que se extraem iguais em Windows e Linux."""
    if not entries or len(entries) > MAX_FILES:
        raise ValueError('número de ficheiros fora dos limites')
    result = []
    for path, mode, kind, object_id, size in entries:
        # Ligações simbólicas (120000) e submódulos (160000) não pertencem ao pacote.
        if kind != 'blob' or mode not in MODES or size < 0:
            raise ValueError(f'entrada não suportada: {path!r} ({mode})')
        parts = path.split('/')
        if (len(path) > MAX_MEMBER_PATH or len(parts) > MAX_PATH_COMPONENTS
                or not PATH_PATTERN.fullmatch(path)
                or any(len(part) > MAX_COMPONENT_LENGTH
                       or part in ('.', '..') or part.endswith('.')
                       or WINDOWS_RESERVED.fullmatch(part) for part in parts)):
            raise ValueError(f'caminho não suportado: {path!r}')
        result.append((path, mode, object_id, size))
    if sum(size for *_, size in result) > MAX_TOTAL_BYTES:
        # Recusar pelos tamanhos declarados antes de ler qualquer blob.
        raise ValueError('pacote de fonte demasiado extenso')
    # Ficheiros e diretórios, incluindo o membro gerado, não podem colidir
    # quando a capitalização é ignorada (A/x e a/y, ou A e a/b).
    files = [path for path, *_ in result] + [COMMIT_FILE]
    directories = {'/'.join(path.split('/')[:depth])
                   for path in files for depth in range(1, path.count('/') + 1)}
    folded = {}
    for name, kind in [(path, 'ficheiro') for path in files] + [(d, 'diretório') for d in directories]:
        key = name.casefold()
        if key in folded:
            raise ValueError(f'caminhos que colidem sem distinção de capitalização: {name!r}')
        folded[key] = (name, kind)
    result.sort(key=lambda entry: entry[0].encode('utf-8'))
    return [(path, mode, object_id) for path, mode, object_id, _ in result]


def read_blobs(object_ids, root=ROOT):
    """Lê todos os blobs com uma única chamada `git cat-file --batch`."""
    output = git(root, 'cat-file', '--batch',
                 input_bytes=''.join(f'{oid}\n' for oid in object_ids).encode('ascii'))
    blobs, offset = [], 0
    total = 0
    for oid in object_ids:
        end = output.find(b'\n', offset)
        if end < 0 or end - offset > 64:
            raise OSError('cabeçalho do git cat-file inválido')
        try:
            header = output[offset:end].decode('ascii').split(' ')
        except UnicodeError as error:
            raise OSError('cabeçalho do git cat-file inválido') from error
        if (len(header) != 3 or header[0] != oid or header[1] != 'blob'
                or not re.fullmatch(r'[0-9a-f]{40}', oid)
                or not re.fullmatch(r'0|[1-9][0-9]{0,9}', header[2])):
            raise OSError('resposta inesperada do git cat-file')
        size = int(header[2])
        total += size
        if total > MAX_TOTAL_BYTES:
            raise OSError('conteúdo devolvido pelo Git acima do limite')
        start = end + 1
        if output[start + size:start + size + 1] != b'\n':
            raise OSError('resposta truncada do git cat-file')
        blob = output[start:start + size]
        # O Git pode devolver o conteúdo de um objeto loose corrompido com
        # o identificador original e estado zero. Conferir a identidade dos
        # bytes no formato Git SHA-1 (não uma assinatura ou autenticação).
        digest = sha1(f'blob {size}\0'.encode('ascii'), usedforsecurity=False)
        digest.update(blob)
        if digest.hexdigest() != oid:
            raise OSError('conteúdo do blob Git incoerente com o identificador')
        blobs.append(blob)
        offset = start + size + 1
    if offset != len(output):
        raise OSError('resposta inesperada do git cat-file')
    return blobs


def package_version(files):
    # Cargo também deteta o script por convenção, sem entrada no manifesto.
    if any(path.casefold() == 'build.rs' for path in files):
        raise ValueError('script de compilação implícito não revisto')
    manifest = tomllib.loads(files['Cargo.toml'].decode('utf-8'))
    validate_manifest_dependencies(manifest)
    local = bool(manifest['dependencies'])
    if local:
        prefix = 'src/native-quota/'
        if {path for path in files if path.startswith(prefix)} != {prefix+'Cargo.toml', prefix+'lib.rs'}:
            raise ValueError('conteúdo nativo inesperado')
        expected = {'package': dict(NATIVE_BLOCK, edition='2021', license='Apache-2.0',
                                    publish=False, build=False, **{'rust-version': '1.89'}),
                    'lib': {'path': 'lib.rs'}}
        native = tomllib.loads(files[prefix+'Cargo.toml'].decode('utf-8'))
        if (native != expected or native['package']['build'] is not False
                or native['package']['publish'] is not False):
            raise ValueError('manifesto nativo inesperado')
    if 'Cargo.lock' in files:
        entries = tomllib.loads(files['Cargo.lock'].decode('utf-8')).get('package', [])
        if not isinstance(entries, list) or local != (NATIVE_BLOCK in entries):
            raise ValueError('Cargo.lock incompatível com o manifesto local')
    package = manifest['package']
    version = package['version']
    if type(version) is not str or not re.fullmatch(VERSION_PATTERN, version):
        raise ValueError('versão do pacote inválida')
    if package.get('name') != 'biolab-core' or package.get('license') != 'Apache-2.0':
        raise ValueError('identidade ou licença do pacote diferente da revista')
    return package['name'], version, package['license']


def validate_manifest_dependencies(manifest):
    """Só a declaração revista: quota local opcional em revisões antigas e winapi-util só em Windows."""
    if manifest.keys() != MANIFEST_SECTIONS or not isinstance(manifest.get('package'), dict):
        raise ValueError('secções diferentes das revistas no Cargo.toml')
    package = manifest['package']
    if not {'name', 'license', 'version'} <= package.keys() <= PACKAGE_FIELDS:
        raise ValueError('campo de pacote não revisto no Cargo.toml')
    if any(key in package and package[key] != value for key, value in
           (('edition', '2021'), ('rust-version', '1.89'))) or package.get('publish', False) is not False:
        raise ValueError('opções de compilação ou publicação não revistas no Cargo.toml')
    if manifest['dependencies'] not in ({}, LOCAL):
        raise ValueError('dependências comuns não suportadas no Cargo.toml')
    if manifest.get('target') != MANIFEST_TARGETS:
        raise ValueError('dependências por alvo diferentes das revistas no Cargo.toml')


# Trusted input belongs to the verifier, never to the archive being checked.
OPENMM_INDEX_SHA256 = "f234031fc93e7c2155646382882fbb1e21f20e7271f51e5f2021975317903a60"


def excluded_openmm_hashes() -> set[str]:
    path = ROOT / "docs" / "f01" / "data" / "f01-embedded-rights.json"
    with path.open("rb") as stream:
        raw = stream.read(256 * 1024 + 1).replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != OPENMM_INDEX_SHA256:
        raise ValueError("Índice de exclusão OpenMM divergente.")
    return {entry["sha256"] for entry in json.loads(raw)["files"].values()}


def check_source_payload(files: dict[str, bytes]) -> None:
    excluded = excluded_openmm_hashes()
    for path, data in files.items():
        parts = path.lower().split("/")
        leaf = parts[-1]
        if (any(part in {"openmm", "openmm.libs", "jama"} for part in parts[:-1])
                or leaf.startswith(("jama_", "tnt_", "openmm-", "libopenmm"))
                or leaf in {"tnt.h", "openmm.h", "openmm.dll"}
                or b"\0" in data or data.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04"))
                or sha256(data.replace(b"\r\n", b"\n")).hexdigest() in excluded):
            raise ValueError("Conteúdo excluído do pacote de fonte.")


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
    if set(lock) != {'version', 'package'} or lock['version'] != 4:
        raise ValueError('versão ou estrutura do Cargo.lock não suportada')
    local = isinstance(lock['package'], list) and NATIVE_BLOCK in lock['package']
    root_block = {'name': root_name, 'version': root_version,
                  'dependencies': REVIEWED_ROOT_DEPENDENCIES if local else ['winapi-util']}
    expected = sorted([root_block, *(REVIEWED_LOCK_PACKAGES if local else REVIEWED_LOCK_PACKAGES[1:])],
                      key=lambda block: (block['name'], block['version']))
    found = lock['package']
    if (not isinstance(found, list) or not all(isinstance(block, dict) for block in found)
            or sorted(found, key=lambda block: (str(block.get('name')),
                                                str(block.get('version')))) != expected):
        # Compara blocos completos: arestas, fonte, checksum, campos extra e repetições.
        raise ValueError('Cargo.lock diferente da resolução revista (pacotes, grafo ou checksums)')
    packages = {(block['name'], block['version']): block for block in found}
    root_key = (root_name, root_version)
    external = {key: value for key, value in packages.items() if key != root_key and key[0] != NATIVE}
    if set(external) != set(DEPENDENCIES):
        raise ValueError('dependências do Cargo.lock diferentes da tabela de licenças revista')
    by_name = {name: (name, version) for name, version in packages}

    def reference(entry):
        # O contrato revisto só usa o nome simples, sem versão nem outros campos.
        if entry not in by_name:
            raise ValueError('referência de dependência não suportada no Cargo.lock')
        return purl(*by_name[entry])

    components = []
    if local:
        components.append({'type': 'library', 'bom-ref': purl(NATIVE, '0.1.0'),
                           'name': NATIVE, 'version': '0.1.0', 'purl': purl(NATIVE, '0.1.0'),
                           'licenses': [{'license': {'id': 'Apache-2.0'}}],
                           'properties': [{'name': 'biolab:commit', 'value': commit}]})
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


def build_release(revision='HEAD', root=ROOT):
    """Devolve {nome: bytes} dos três artefactos; não escreve nada."""
    commit = resolve_commit(revision, root)
    entries = tree_entries(commit, root)
    blobs = read_blobs([object_id for _, _, object_id in entries], root)
    files = {path: blob for (path, _, _), blob in zip(entries, blobs)}
    check_source_payload(files)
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
    # Nunca publicar um conjunto acima dos limites do verificador.
    if len(archive) > MAX_ARCHIVE or len(sbom) > MAX_SBOM or len(artifacts['SHA256SUMS']) > MAX_SUMS:
        raise ValueError('artefacto de fonte demasiado extenso')
    return artifacts


PARTIAL_SUFFIX = '.parcial'
# SHA256SUMS é publicado por último: a sua presença marca o conjunto completo.
PUBLISH_ORDER = lambda name: (name == 'SHA256SUMS', name)


def write_complete(stream, data):
    """Escreve todos os bytes ou falha; nunca aceita uma escrita curta como completa."""
    view = memoryview(data)
    while view:
        written = stream.write(view)
        if not written or written < 0 or written > len(view):
            raise OSError('escrita incompleta do pacote')
        view = view[written:]


def write_release(artifacts, output):
    """Cria um diretório novo e publica os três ficheiros, SHA256SUMS por último.

    O diretório é adquirido com mkdir (falha se já existir, nunca é reutilizado
    nem substituído). Cada membro é escrito como `<nome>.parcial`, sincronizado
    e renomeado. Em caso de falha remove só o que esta execução criou, incluindo
    o diretório, para que uma nova tentativa no mesmo destino funcione. Não é
    atómico para quem observe o diretório durante a escrita: sem SHA256SUMS, o
    conjunto está incompleto.
    """
    output.mkdir()
    created = []
    try:
        for artifact in sorted(artifacts, key=PUBLISH_ORDER):
            partial = output / f'{artifact}{PARTIAL_SUFFIX}'
            # Sem buffer: cada write devolve os bytes efetivamente aceites, e uma
            # escrita curta continua até ao fim em vez de publicar um membro truncado.
            with partial.open('xb', buffering=0) as stream:
                created.append(partial)
                write_complete(stream, artifacts[artifact])
                os.fsync(stream.fileno())
            final = output / artifact
            # O diretório é desta execução e o nome final ainda não existe.
            partial.rename(final)
            created[-1] = final
    except BaseException:
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            output.rmdir()
        except OSError:
            # Restos alheios ou falha de remoção: não se apaga mais nada.
            pass
        raise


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
