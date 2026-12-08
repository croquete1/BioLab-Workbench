"""Preserva o código de saída dos consumidores Python na fronteira do processo."""
import sys


def exit_cli(code):
    """Termina o processo após main; não usar em chamadas de biblioteca."""
    if code == 1:
        # A resposta já falhou. CPython pode tentar voltar a esvaziar stdout
        # durante o encerramento e substituir o código 1 por 120. Desligar
        # apenas o stream público evita essa tentativa; não fechar o descritor
        # nem redirecionar a resposta para outro destino.
        sys.stdout = None
    raise SystemExit(code)
