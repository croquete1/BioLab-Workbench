"""Confere a integridade declarada dos ZIPs locais A1/A2, sem os extrair."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import sys
from zipfile import BadZipFile, ZIP_STORED, ZipFile

if __package__:
    from .cli_exit import exit_cli, report_error
    from .local_input import read_regular_file
else:
    from cli_exit import exit_cli, report_error
    from local_input import read_regular_file


MAX_PACKAGE_BYTES = 1_048_576
MEMBERS = {
    'demo': ('LEIA-ME.txt', 'LICENSE.txt', 'SHA256SUMS', 'painel.html'),
    'metadata': ('LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json'),
}


def verify_local_headers(payload, infos, directory_start):
    """Confrontar os cabeçalhos locais antes de confiar nas leituras do índice central."""
    # Os produtores escrevem membros contíguos, sem descritores de dados, ZIP64
    # ou campos extra locais. Os limites de 1 MiB dispensam essas extensões.
    offset = 0
    for info in infos:
        if info.header_offset != offset or offset + 30 > directory_start:
            raise ValueError('Posição de membro incoerente.')
        (signature, version, flags, method, _time, _date, crc,
         compressed, size, name_length, extra_length) = struct.unpack_from(
            '<4s5H3I2H', payload, offset)
        name = info.orig_filename.encode('ascii')
        if (signature != b'PK\x03\x04' or version != info.extract_version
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
    if offset != directory_start:
        raise ValueError('Limite dos membros incoerente.')


def verify_package(payload, kind):
    """Verificar somente os membros esperados e os hashes declarados no próprio ZIP."""
    if len(payload) > MAX_PACKAGE_BYTES or kind not in MEMBERS:
        raise ValueError('Pacote demasiado extenso ou formato não suportado.')
    try:
        with ZipFile(BytesIO(payload)) as archive:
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
            verify_local_headers(payload, infos, archive.start_dir)

            # Sem extração ou interpretação dos conteúdos. ZipFile verifica o CRC
            # durante a leitura; o manifesto deve corresponder exatamente aos bytes.
            contents = {info.filename: archive.read(info) for info in infos}
            if any(len(contents[info.filename]) != info.file_size for info in infos):
                raise ValueError('Tamanho de membro incoerente.')
            expected = ''.join(
                f'{sha256(data).hexdigest()}  {name}\n'
                for name, data in contents.items() if name != 'SHA256SUMS'
            ).encode('ascii')
            if contents['SHA256SUMS'] != expected:
                raise ValueError('Checksums incoerentes.')
    except (BadZipFile, ValueError, RuntimeError, NotImplementedError, EOFError,
            OSError, struct.error) as error:
        # Não publicar nomes ou dados arbitrários provenientes do pacote.
        raise ValueError('Pacote inválido ou incoerente.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=tuple(MEMBERS),
                        help='demo (A1) ou metadata (A2)')
    parser.add_argument('package', type=Path, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        payload = read_regular_file(args.package, MAX_PACKAGE_BYTES)
        verify_package(payload, args.kind)
    except ValueError:
        return report_error('Pacote inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    try:
        message = ('Checksums e membros coerentes; autenticidade e conteúdo científico '
                   'não verificados.\n')
        sys.stdout.buffer.write(message.encode('utf-8'))
        sys.stdout.buffer.flush()
    except OSError:
        return report_error('Falha de escrita.', 1)
    return 0


if __name__ == '__main__':
    exit_cli(main())
