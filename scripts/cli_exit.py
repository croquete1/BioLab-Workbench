"""Preserva o contrato de saída das ferramentas Python na fronteira do processo."""
import json
import sys


def write_complete(stream, payload):
    """Confirmar a contagem e o flush; não repetir uma escrita parcial."""
    # FileIO pode devolver uma contagem parcial ou None sem exceção.
    # TextIOWrapper também pode ocultar esse retorno em modo não bloqueante.
    if stream.write(payload) != len(payload):
        raise OSError('Escrita incompleta.')
    stream.flush()


def report_error(message, code):
    """Emitir diagnóstico UTF-8/LF; se o transporte falhar, devolver 1."""
    try:
        # A validação só devolve 2 se o diagnóstico completo for publicado.
        write_complete(sys.stderr.buffer, (message + '\n').encode('utf-8'))
    except OSError:
        return 1
    return code


def write_inventory_json(inventory):
    """Publicar o inventário completo em UTF-8/LF, independentemente do stream de texto."""
    payload = (json.dumps(inventory, indent=2, sort_keys=True) + '\n').encode('utf-8')
    return write_output(payload)


def write_output(payload):
    """Publicar bytes completos; uma escrita curta não constitui sucesso."""
    try:
        write_complete(sys.stdout.buffer, payload)
    except OSError:
        return report_error('Falha de escrita.', 1)
    return 0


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
