"""Preserva o contrato de saída das ferramentas Python na fronteira do processo."""
import json
import sys


def write_complete(stream, payload):
    """Confirmar a contagem e o flush de bytes ou caracteres, sem repetir."""
    # FileIO pode devolver uma contagem parcial ou None sem exceção.
    # TextIOWrapper também pode ocultar esse retorno em modo não bloqueante.
    count = stream.write(payload)
    if type(count) is not int or count != len(payload):
        raise OSError('Escrita incompleta.')
    stream.flush()


def report_error(message, code):
    """Emitir diagnóstico completo; em processo real, usar UTF-8/LF."""
    try:
        # A fronteira real usa bytes para não perder a contagem subjacente.
        # Chamadas de biblioteca podem redirecionar stderr para StringIO,
        # sem interface binária; nesse caso confirmar a contagem de caracteres.
        errors = sys.stderr
        if errors is None:
            return 1
        line = message + '\n'
        binary = getattr(errors, 'buffer', None)
        if binary is None:
            write_complete(errors, line)
        else:
            write_complete(binary, line.encode('utf-8'))
    except (OSError, ValueError):
        # Um stream fechado levanta ValueError; UnicodeError é uma subclasse.
        return 1
    return code


def write_inventory_json(inventory):
    """Publicar o inventário completo em UTF-8/LF, independentemente do stream de texto."""
    payload = (json.dumps(inventory, indent=2, sort_keys=True) + '\n').encode('utf-8')
    return write_output(payload)


def write_output(payload):
    """Publicar bytes completos; uma escrita curta não constitui sucesso."""
    try:
        # Python pode arrancar sem stdout (por exemplo, sem consola no Windows).
        # Não recorrer ao stream de texto: o contrato exige bytes UTF-8/LF.
        binary = getattr(sys.stdout, 'buffer', None)
        if binary is None:
            raise OSError('Saída binária indisponível.')
        write_complete(binary, payload)
    except (OSError, ValueError):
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
