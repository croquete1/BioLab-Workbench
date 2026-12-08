"""Captura limitada das respostas de diagnósticos locais de confiança."""
import math
import queue
import subprocess
import threading
import time


def capture_probe(argv, *, cwd, timeout, max_bytes):
    """Lê stdout com limite efetivo; descarta stderr e não fornece stdin.

    Não é um sandbox nem controla processos descendentes. Destina-se apenas
    às consultas de inventário fixas, não a comandos vindos de utilizadores.
    """
    # Validar os limites antes de criar o processo: NaN/inf não são prazos.
    if (type(max_bytes) is not int or max_bytes <= 0
            or type(timeout) not in (int, float) or timeout <= 0
            or timeout > threading.TIMEOUT_MAX or not math.isfinite(timeout)):
        raise ValueError('limite de diagnóstico inválido')

    deadline = time.monotonic() + timeout
    outcome = queue.Queue(maxsize=1)

    def remaining():
        # O mesmo prazo cobre criação, leitura e espera; uma resposta tardia
        # não se torna válida só porque a fila ou o processo já terminou.
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired(argv, timeout)
        return left

    def read_output():
        try:
            with process.stdout as stream:
                data = bytearray()
                while len(data) <= max_bytes:
                    chunk = stream.read(min(65536, max_bytes + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                if len(data) > max_bytes:
                    raise ValueError('resposta de diagnóstico demasiado extensa')
            outcome.put(bytes(data))
        except (OSError, ValueError) as error:
            outcome.put(error)

    # Um leitor dedicado funciona com pipes anónimos em Windows e Linux.
    # A thread não pode impedir a saída se um descendente conservar a pipe aberta.
    # Preparar fila e objeto do leitor antes de adquirir o processo externo.
    try:
        reader = threading.Thread(target=read_output, daemon=True)
    except RuntimeError as error:
        # A preparação falhou antes de adquirir qualquer processo. Usar o
        # mesmo contrato de indisponibilidade que a falha ao iniciar a thread.
        raise OSError('não foi possível preparar o leitor de diagnóstico') from error
    remaining()
    process = subprocess.Popen(
        argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, shell=False, bufsize=0,
    )
    started = False
    try:
        remaining()
        try:
            reader.start()
        except RuntimeError as error:
            raise OSError('não foi possível iniciar o leitor de diagnóstico') from error
        started = True
        try:
            payload = outcome.get(timeout=remaining())
        except queue.Empty as error:
            raise subprocess.TimeoutExpired(argv, timeout) from error
        remaining()
        if isinstance(payload, Exception):
            raise payload
        code = process.wait(timeout=remaining())
        remaining()
        if code:
            raise subprocess.CalledProcessError(code, argv)
        return payload
    finally:
        try:
            # Mesmo em excesso, erro ou timeout, recolher o processo direto.
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                process.wait(timeout=2)
        finally:
            if started:
                reader.join(timeout=1)
            else:
                process.stdout.close()
