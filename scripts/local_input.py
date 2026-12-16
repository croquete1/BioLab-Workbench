"""Leitura limitada de streams e ficheiros locais escolhidos pelo operador."""
from io import BytesIO
import os
import stat
import sys


def read_bounded(stream, limit):
    """Ler até EOF confirmado ou um byte além do limite."""
    if type(limit) is not int or limit < 0:
        raise ValueError('Limite de leitura inválido.')
    # Evitar a cópia integral de bytearray para bytes e o buffer de 64 KiB
    # nas entradas pequenas. O limite total e o byte adicional são os mesmos.
    data = BytesIO()
    # Reutilizar a vista enquanto a capacidade não muda. Só a janela final
    # e uma escrita parcial necessitam de uma nova fatia.
    view = memoryview(bytearray(min(16384, limit + 1)))
    remaining = limit + 1
    while remaining:
        capacity = len(view)
        window = view if remaining >= capacity else view[:remaining]
        # read() pode devolver um prefixo válido quando o pipe não bloqueante
        # fica temporariamente vazio. readinto distingue None de EOF (zero).
        count = stream.readinto(window)
        if count is None:
            raise OSError('Leitura incompleta.')
        if type(count) is not int or not 0 <= count <= len(window):
            raise OSError('Contagem de leitura inválida.')
        if count == 0:
            break
        data.write(window if count == len(window) else window[:count])
        remaining -= count
        # Substituir, não redimensionar, o buffer com uma vista ativa.
        if count == capacity and capacity < 65536 and capacity < remaining:
            view = memoryview(bytearray(min(65536, remaining)))
    return data.getvalue()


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


def read_regular_file_into(path, buffer):
    """Ler para scratch próprio; o último byte é a margem para detetar excesso.

    A vista devolvida só é válida até à próxima leitura no mesmo buffer.
    Tal como read_bounded, exige EOF confirmado ou preenchimento da margem.
    """
    if type(buffer) is not bytearray or not buffer:
        raise ValueError('Buffer de leitura inválido.')
    view = memoryview(buffer)
    size = 0
    # Mesmo contrato de ficheiro regular de read_regular_file.
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Esperado um ficheiro regular.')
    with path.open('rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Esperado um ficheiro regular.')
        while size < len(view):
            count = stream.readinto(view[size:])
            if count is None:
                raise OSError('Leitura incompleta.')
            if type(count) is not int or not 0 <= count <= len(view) - size:
                raise OSError('Contagem de leitura inválida.')
            if count == 0:
                break
            size += count
    return view[:size]
