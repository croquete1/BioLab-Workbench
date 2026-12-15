"""Leitura limitada de streams e ficheiros locais escolhidos pelo operador."""
import os
import stat
import sys


def read_bounded(stream, limit):
    """Ler até EOF confirmado ou um byte além do limite."""
    if type(limit) is not int or limit < 0:
        raise ValueError('Limite de leitura inválido.')
    data = bytearray()
    buffer = bytearray(min(65536, limit + 1))
    while len(data) <= limit:
        # read() pode devolver um prefixo válido quando o pipe não bloqueante
        # fica temporariamente vazio. readinto distingue None de EOF (zero).
        window = memoryview(buffer)[:min(len(buffer), limit + 1 - len(data))]
        count = stream.readinto(window)
        if count is None:
            raise OSError('Leitura incompleta.')
        if type(count) is not int or not 0 <= count <= len(window):
            raise OSError('Contagem de leitura inválida.')
        if count == 0:
            break
        data.extend(window[:count])
    return bytes(data)


def read_stdin(limit):
    """Ler stdin binário; indisponibilidade ou stream fechado é falha de transporte."""
    try:
        stream = getattr(sys.stdin, 'buffer', None)
        if stream is None:
            raise OSError('Entrada binária indisponível.')
        return read_bounded(stream, limit)
    except ValueError as error:
        # Um stream fechado levanta ValueError, não um erro de validação de dados.
        raise OSError('Falha de leitura.') from error


def read_regular_file(path, limit):
    """Ler até um byte além do limite para detetar excesso sem truncar silenciosamente."""
    # Verificar antes e depois de abrir; não constitui proteção contra uma
    # substituição concorrente do caminho. Usar ficheiros locais estáveis.
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Esperado um ficheiro regular.')
    with path.open('rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Esperado um ficheiro regular.')
        return read_bounded(stream, limit)
