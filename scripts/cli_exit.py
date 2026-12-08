"""Preserva o código de saída dos consumidores Python na fronteira do processo."""
import sys


def report_error(message, code):
    """Emitir um diagnóstico operacional; se o transporte falhar, devolver 1."""
    try:
        # Confirmar a entrega ao stream antes de devolver o código de validação.
        print(message, file=sys.stderr, flush=True)
    except OSError:
        return 1
    return code


def exit_cli(code):
    """Termina o processo após main; não usar em chamadas de biblioteca."""
    if code == 1:
        # CPython pode repetir o flush dos streams públicos no encerramento
        # e substituir o código 1 por 120. Os diagnósticos já tiveram flush
        # explícito; uma resposta falhada não deve voltar a ser escrita.
        # Não fechar descritores nem redirecionar a resposta.
        sys.stdout = None
        sys.stderr = None
    raise SystemExit(code)
