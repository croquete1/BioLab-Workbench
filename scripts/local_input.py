"""Leitura limitada de ficheiros locais escolhidos explicitamente pelo operador."""
import os
import stat


def read_regular_file(path, limit):
    """Ler até um byte além do limite para detetar excesso sem truncar silenciosamente."""
    # Verificar antes e depois de abrir; não constitui proteção contra uma
    # substituição concorrente do caminho. Usar ficheiros locais estáveis.
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Esperado um ficheiro regular.')
    with path.open('rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Esperado um ficheiro regular.')
        return stream.read(limit + 1)
