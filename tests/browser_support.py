"""Infraestrutura partilhada das provas Chromium, sem instalar browsers."""
import errno
import tempfile
import time

CLEANUP_S = 5


class BrowserDirectory(tempfile.TemporaryDirectory):
    """Perfil próprio: esperar de forma limitada por escritas residuais do browser."""

    def cleanup(self):
        deadline = time.monotonic() + CLEANUP_S
        while True:
            try:
                super().cleanup()
                return
            except OSError as error:
                # A limpeza pode encontrar ficheiros ainda em uso no Windows
                # ou criados durante rmtree no Linux. Não ignorar falhas reais.
                if error.errno not in (errno.ENOTEMPTY, errno.EACCES, errno.EBUSY):
                    raise
                left = deadline - time.monotonic()
                if left <= 0:
                    raise
                time.sleep(min(0.1, left))
