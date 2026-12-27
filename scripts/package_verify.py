"""Confere a integridade declarada dos ZIPs locais A1/A2/catálogo/caderno, sem os extrair."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
from zipfile import BadZipFile, ZIP_STORED, ZipFile
from zlib import crc32

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
    from .local_input import read_regular_file
    from .package_format import CREATE_SYSTEM, EXTERNAL_ATTR, MAX_PACKAGE_BYTES, MEMBERS
else:
    from cli_exit import exit_cli, report_error, write_output
    from local_input import read_regular_file
    from package_format import CREATE_SYSTEM, EXTERNAL_ATTR, MAX_PACKAGE_BYTES, MEMBERS


# Os atributos fixos e o limite são partilhados com os produtores.
# Valores fixos emitidos por ambos os produtores: versão 2.0 (20) para criar
# e extrair, e data/hora DOS de 1980-01-01 00:00 (data 33, hora 0).
ZIP_VERSION = 20
DOS_TIME = 0
DOS_DATE = 33
CENTRAL_HEADER = struct.Struct('<4s4B4H3I5H2I')
END_RECORD = struct.Struct('<4s4H2IH')


def verify_local_headers(payload, infos, directory_start):
    """Confrontar os cabeçalhos locais antes de confiar nas leituras do índice central."""
    # Os produtores escrevem membros contíguos, sem descritores de dados, ZIP64
    # ou campos extra locais. Os limites de 1 MiB dispensam essas extensões.
    offset = 0
    ranges = {}
    for info in infos:
        if info.header_offset != offset or offset + 30 > directory_start:
            raise ValueError('Posição de membro incoerente.')
        (signature, version, flags, method, dos_time, dos_date, crc,
         compressed, size, name_length, extra_length) = struct.unpack_from(
            '<4s5H3I2H', payload, offset)
        name = info.orig_filename.encode('ascii')
        if (signature != b'PK\x03\x04' or version != ZIP_VERSION
                or version != info.extract_version
                or dos_time != DOS_TIME or dos_date != DOS_DATE
                or flags != info.flag_bits or method != info.compress_type
                or crc != info.CRC or compressed != info.compress_size
                or size != info.file_size or name_length != len(name)
                or extra_length != 0):
            raise ValueError('Cabeçalho local incoerente.')
        name_start = offset + 30
        data_start = name_start + name_length
        offset = data_start + compressed
        if offset > directory_start or payload[name_start:data_start] != name:
            raise ValueError('Nome ou limite físico de membro incoerente.')
        ranges[info.filename] = (data_start, offset)
    if offset != directory_start:
        raise ValueError('Limite dos membros incoerente.')
    return ranges


def verify_central_directory(payload, infos, directory_start):
    """Confrontar o índice central e o registo final com o formato fixo dos produtores.

    Os cabeçalhos locais cobrem [0, início do índice). Aqui exige-se que o
    índice central tenha exatamente uma entrada por membro, sem campos extra
    nem comentários, e que termine no registo final, que ocupa os últimos 22
    bytes do pacote, sem comentário. Cada campo de cabeçalho é um valor fixo
    dos produtores ou é confrontado com o membro (nome, CRC, tamanhos,
    posição), e os dados dos membros são cobertos pelo CRC e por SHA256SUMS.
    Isto é coerência estrutural, não um hash do ZIP inteiro nem autenticidade.
    """
    end_start = len(payload) - END_RECORD.size
    if end_start < directory_start:
        raise ValueError('Registo final ausente.')
    (signature, disk, directory_disk, disk_entries, total_entries,
     directory_size, directory_offset, comment_length) = END_RECORD.unpack_from(payload, end_start)
    if (signature != b'PK\x05\x06' or disk != 0 or directory_disk != 0
            or disk_entries != len(infos) or total_entries != len(infos)
            or directory_offset != directory_start
            or directory_start + directory_size != end_start or comment_length != 0):
        raise ValueError('Registo final incoerente.')
    offset = directory_start
    for info in infos:
        if offset + CENTRAL_HEADER.size > end_start:
            raise ValueError('Índice central truncado.')
        (signature, made_version, made_system, extract_version, reserved, flags, method,
         dos_time, dos_date, crc, compressed, size, name_length, extra_length, comment_length,
         disk_start, internal_attr, external_attr, header_offset) = CENTRAL_HEADER.unpack_from(
            payload, offset)
        name = info.orig_filename.encode('ascii')
        name_start = offset + CENTRAL_HEADER.size
        # Valores fixos dos produtores, não os que o ZipFile leu deste mesmo índice.
        if (signature != b'PK\x01\x02' or made_system != CREATE_SYSTEM
                or made_version != ZIP_VERSION or extract_version != ZIP_VERSION
                or reserved != 0 or dos_time != DOS_TIME or dos_date != DOS_DATE
                or flags != info.flag_bits
                or method != info.compress_type or crc != info.CRC
                or compressed != info.compress_size or size != info.file_size
                or name_length != len(name) or extra_length != 0 or comment_length != 0
                or disk_start != 0 or internal_attr != 0 or external_attr != EXTERNAL_ATTR
                or header_offset != info.header_offset
                or payload[name_start:name_start + name_length] != name):
            raise ValueError('Entrada do índice central incoerente.')
        offset = name_start + name_length
    if offset != end_start:
        raise ValueError('Limite do índice central incoerente.')


def preflight_index(payload, names):
    """Limitar o índice aos membros fixos antes de ZipFile materializar entradas."""
    end_start = len(payload) - END_RECORD.size
    expected_size = sum(CENTRAL_HEADER.size + len(name) for name in names)
    if end_start < expected_size:
        raise ValueError('Índice central ou registo final truncado.')
    (signature, disk, directory_disk, disk_entries, total_entries,
     directory_size, directory_offset, comment_length) = END_RECORD.unpack_from(
        payload, end_start)
    if (signature != b'PK\x05\x06' or disk != 0 or directory_disk != 0
            or disk_entries != len(names) or total_entries != len(names)
            or directory_size != expected_size
            or directory_offset + directory_size != end_start or comment_length != 0):
        raise ValueError('Dimensões do índice central incoerentes.')
    offset = directory_offset
    for name in names:
        encoded = name.encode('ascii')
        header = CENTRAL_HEADER.unpack_from(payload, offset)
        name_length, extra_length, comment_length = header[12:15]
        start = offset + CENTRAL_HEADER.size
        # A contagem EOCD é declarativa: conferir os registos reais, sem
        # permitir campos variáveis que façam o leitor percorrer outro índice.
        if (header[0] != b'PK\x01\x02' or name_length != len(encoded)
                or extra_length != 0 or comment_length != 0
                or payload[start:start + len(encoded)] != encoded):
            raise ValueError('Sequência de membros do índice incoerente.')
        offset = start + len(encoded)
    if offset != end_start:
        raise ValueError('Extensão real do índice incoerente.')
    return directory_offset


def _verified_ranges(payload, kind):
    """Devolver os limites físicos apenas após todos os controlos de integridade."""
    if len(payload) > MAX_PACKAGE_BYTES or kind not in MEMBERS:
        raise ValueError('Pacote demasiado extenso ou formato não suportado.')
    try:
        directory_start = preflight_index(payload, MEMBERS[kind])
        with ZipFile(BytesIO(payload)) as archive:
            if archive.start_dir != directory_start:
                raise ValueError('Posição do índice divergente do preflight.')
            infos = archive.infolist()
            # A ordem e os nomes são fixos nos produtores. A comparação integral
            # rejeita duplicados, diretórios e membros que não pertencem ao formato.
            if tuple(info.orig_filename for info in infos) != MEMBERS[kind]:
                raise ValueError('Membros inesperados.')
            if any(info.compress_type != ZIP_STORED or info.flag_bits != 0
                   or info.compress_size != info.file_size
                   or info.file_size < 0 for info in infos):
                raise ValueError('Representação ZIP não suportada.')
            if sum(info.file_size for info in infos) > MAX_PACKAGE_BYTES:
                raise ValueError('Conteúdo demasiado extenso.')

            # start_dir é o limite do índice central identificado pelo leitor ZIP.
            # Não confiar apenas nesse índice: validar os cabeçalhos locais.
            ranges = verify_local_headers(payload, infos, archive.start_dir)
            verify_central_directory(payload, infos, archive.start_dir)

            # Só depois de confirmar TODAS as estruturas físicas: como o
            # formato é ZIP_STORED, as fatias contêm exatamente os dados.
            # Não abrir/descomprimir membros nem copiar os seus conteúdos.
            manifest = archive.getinfo('SHA256SUMS')
            names = [info.filename for info in infos if info.filename != 'SHA256SUMS']
            expected_size = sum(64 + 2 + len(name) + 1 for name in names)
            if manifest.file_size != expected_size:
                raise ValueError('Checksums incoerentes.')
            view = memoryview(payload)
            digests = []
            for info in infos:
                start, end = ranges[info.filename]
                member = view[start:end]
                if len(member) != info.file_size or crc32(member) != info.CRC:
                    raise ValueError('CRC ou tamanho de membro incoerente.')
                if info.filename != 'SHA256SUMS':
                    digests.append(f'{sha256(member).hexdigest()}  {info.filename}\n')
            expected = ''.join(digests).encode('ascii')
            start, end = ranges['SHA256SUMS']
            if view[start:end] != expected:
                raise ValueError('Checksums incoerentes.')
            return ranges
    except (BadZipFile, ValueError, RuntimeError, NotImplementedError, EOFError,
            OSError, struct.error) as error:
        # Não publicar nomes ou dados arbitrários provenientes do pacote.
        raise ValueError('Pacote inválido ou incoerente.') from error


def verify_package(payload, kind):
    """Verificar somente os membros esperados e os hashes declarados no próprio ZIP."""
    _verified_ranges(payload, kind)


class _VerifiedMembers:
    """Acesso aos membros do mesmo pacote imutável já conferido."""
    __slots__ = ('_payload', '_ranges')

    def __init__(self, payload, kind):
        if type(payload) is not bytes:
            raise ValueError('É necessário um pacote imutável.')
        self._ranges = _verified_ranges(payload, kind)
        self._payload = payload

    def read(self, name):
        start, end = self._ranges[name]
        return self._payload[start:end]

    def equals(self, name, expected):
        # startswith com limites e comprimento exato compara bytes
        # diretamente, sem copiar o membro nem iterar uma memoryview.
        start, end = self._ranges[name]
        return len(expected) == end - start and self._payload.startswith(expected, start, end)

    def views(self):
        view = memoryview(self._payload)
        return {name: view[start:end] for name, (start, end) in self._ranges.items()}


def verified_members(payload, kind):
    """Emprestar vistas de leitura após conferência integral."""
    return _VerifiedMembers(payload, kind).views()


def verified_package(payload, kind):
    """Permitir leitura e comparação exata sem uma segunda abertura ZIP."""
    return _VerifiedMembers(payload, kind)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=tuple(MEMBERS),
                        help='demo (A1), metadata (A2), catalog (catálogo) ou workspace (caderno portátil)')
    parser.add_argument('package', type=Path, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        payload = read_regular_file(args.package, MAX_PACKAGE_BYTES)
        verify_package(payload, args.kind)
    except ValueError:
        return report_error('Pacote inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    message = ('Checksums e membros coerentes; autenticidade e conteúdo científico '
               'não verificados.\n')
    return write_output(message.encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
