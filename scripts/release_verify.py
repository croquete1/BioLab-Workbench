"""Verificar offline o contrato do pacote de fonte, sem extrair nem executar."""
import argparse
from hashlib import sha256
from io import BytesIO
from itertools import islice
from pathlib import Path
import re
import struct
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from . import release_source as source
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file

MAX_ARCHIVE = source.MAX_ARCHIVE
MAX_SBOM = source.MAX_SBOM
MAX_SUMS = source.MAX_SUMS
MAX_MEMBER_PATH = source.MAX_MEMBER_PATH
MAX_PATH_COMPONENTS = source.MAX_PATH_COMPONENTS
STEM = rf'biolab-workbench-{source.VERSION_PATTERN}-[0-9a-f]{{12}}'


def require(condition):
    if not condition:
        raise ValueError('Pacote de fonte inválido ou incoerente.')


def read_member(path, limit):
    require(not path.is_symlink() and not path.is_junction())
    data = read_regular_file(path, limit)
    require(len(data) <= limit)
    return data


def check_sums(data):
    match = re.fullmatch(
        rb'([0-9a-f]{64})  (' + STEM.encode('ascii') +
        rb')-fonte\.zip\n([0-9a-f]{64})  \2\.cdx\.json\n', data)
    require(match is not None)
    archive_hash, stem, sbom_hash = (value.decode('ascii') for value in match.groups())
    return stem, archive_hash, sbom_hash


def check_archive(payload, stem, sbom, expected_commit):
    # O produtor não gera ZIP64 nem comentários nestes limites. Conferir
    # EOCD antes de ZipFile alocar a lista de membros do diretório central.
    require(22 <= len(payload) <= MAX_ARCHIVE)
    signature, disk, central_disk, local_count, count, size, offset, comment = (
        struct.unpack('<4s4H2LH', payload[-22:]))
    require(signature == b'PK\x05\x06' and disk == central_disk == comment == 0
            and local_count == count and 2 <= count <= source.MAX_FILES + 1
            and offset + size == len(payload) - 22)
    # A contagem EOCD é declarativa: ZipFile percorre os registos reais,
    # pelo que uma contagem falsificada não limita a sua alocação. Confirmar
    # a extensão de exatamente count cabeçalhos centrais antes de abrir.
    cursor = offset
    end = offset + size
    for _ in range(count):
        require(cursor + 46 <= end)
        header = struct.unpack_from('<4s6H3I5H2I', payload, cursor)
        require(header[0] == b'PK\x01\x02'
                and 0 < header[10] <= MAX_MEMBER_PATH + len(stem) + 1
                and header[11] == header[12] == header[13] == 0)
        cursor += 46 + header[10]
        require(cursor <= end)
    require(cursor == end)
    entries, blobs = [], []
    mode_names = {mode: name for name, mode in source.MODES.items()}
    prefix = stem + '/'
    marker = None
    with ZipFile(BytesIO(payload)) as archive:
        members = archive.infolist()
        require(len(members) == count)
        require(all(info.compress_type == ZIP_STORED
                    and info.compress_size == info.file_size
                    and info.flag_bits == 0 and not info.is_dir()
                    and info.filename == info.orig_filename
                    and info.filename.startswith(prefix)
                    and info.external_attr >> 16 in mode_names
                    and info.file_size <= source.MAX_TOTAL_BYTES
                    for info in members))
        require(sum(info.file_size for info in members) <= source.MAX_TOTAL_BYTES + 41)
        content_entries = []
        for info in members:
            path = info.filename[len(prefix):]
            # Limitar também o custo de gerar os prefixos dos diretórios.
            require(len(path) <= MAX_MEMBER_PATH
                    and path.count('/') < MAX_PATH_COMPONENTS)
            mode = mode_names[info.external_attr >> 16]
            if path == source.COMMIT_FILE:
                require(marker is None and info.file_size == 41 and mode == '100644')
                marker = archive.read(info)
            else:
                entries.append((path, mode, 'blob', '', info.file_size))
                content_entries.append((path, info))
        # Validar nomes, colisões, modos, número e tamanho dos membros antes
        # de ler os conteúdos. O marcador gerado é reservado pelo produtor.
        entries = source.validate_entries(entries)
        require(marker is not None and re.fullmatch(rb'[0-9a-f]{40}\n', marker))
        commit = marker[:-1].decode('ascii')
        require(expected_commit is None or commit == expected_commit)
        content = dict(content_entries)
        blobs = [archive.read(content[path]) for path, _, _ in entries]
    files = {path: blob for (path, _, _), blob in zip(entries, blobs)}
    source.check_source_payload(files)
    require('Cargo.toml' in files and 'Cargo.lock' in files)
    name, version, license_id = source.package_version(files)
    require(stem == f'biolab-workbench-{version}-{commit[:12]}')
    require(sbom == source.build_sbom(files['Cargo.lock'].decode('utf-8'),
                                      name, version, license_id, commit))
    # A reconstrução compara também cabeçalhos locais/centrais, ordem,
    # timestamps, atributos, CRC, offsets, extras e bytes não referenciados.
    require(payload == source.build_zip(stem, entries, blobs, commit))
    return commit


def verify_directory(directory, expected_commit=None):
    if expected_commit is not None:
        require(type(expected_commit) is str and
                re.fullmatch(r'[0-9a-f]{40}', expected_commit))
    require(not directory.is_symlink() and not directory.is_junction())
    sums = read_member(directory / 'SHA256SUMS', MAX_SUMS)
    stem, archive_hash, sbom_hash = check_sums(sums)
    archive_name, sbom_name = stem + '-fonte.zip', stem + '.cdx.json'
    require({path.name for path in islice(directory.iterdir(), 4)} ==
            {'SHA256SUMS', archive_name, sbom_name})
    # Ler cada artefacto uma vez: conferir exatamente os mesmos bytes.
    payload = read_member(directory / archive_name, MAX_ARCHIVE)
    require(sha256(payload).hexdigest() == archive_hash)
    sbom = read_member(directory / sbom_name, MAX_SBOM)
    require(sha256(sbom).hexdigest() == sbom_hash)
    return check_archive(payload, stem, sbom, expected_commit)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, metavar='DIRETÓRIO')
    parser.add_argument('--commit', help='SHA completo declarado esperado')
    args = parser.parse_args(argv)
    try:
        verify_directory(args.directory, args.commit)
    except OSError:
        return report_error('Falha de leitura do pacote de fonte.', 1)
    except (ValueError, KeyError, TypeError, BadZipFile, RuntimeError,
            EOFError, OverflowError, struct.error):
        return report_error('Pacote de fonte inválido ou incoerente.', 2)
    return write_output(('Pacote de fonte coerente; checksums, ZIP e SBOM conferidos. '
                         'Origem, autenticidade, relação com o commit Git e instalação '
                         'não verificadas.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
