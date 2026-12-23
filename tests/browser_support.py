"""Infraestrutura partilhada das provas Chromium, sem instalar browsers."""
import errno
import tempfile
import time

CLEANUP_S = 5


class BrowserDirectory(tempfile.TemporaryDirectory):
    """Perfil próprio: esperar de forma limitada por escritas residuais do browser."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        except OSError as cleanup_error:
            if exc_value is None:
                raise
            # A limpeza não deve ocultar a falha que levou à saída do teste.
            # Anotar só o código, sem publicar o caminho do perfil temporário.
            code = cleanup_error.errno
            suffix = f' (errno {code})' if type(code) is int else ''
            exc_value.add_note(f'Falhou também a limpeza do perfil Chromium{suffix}.')
            return False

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
