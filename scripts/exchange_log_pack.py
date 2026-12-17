"""Preparar um lote de mensagens guardadas, sem executar ou validar adaptadores."""
import argparse
from io import BytesIO
from pathlib import Path

if __package__:
    from .workspace_output import publish
    from .cli_exit import exit_cli, report_error
    from .local_input import read_regular_file, read_regular_file_into
else:
    from workspace_output import publish
    from cli_exit import exit_cli, report_error
    from local_input import read_regular_file, read_regular_file_into

# Contrato de enquadramento v1 de src/exchange_log.rs.
MAGIC = b'biolab-exchange-log\t1\n'
MAX_DESCRIPTOR_BYTES = 4096
MAX_FRAME_BYTES = 1024 + 65536
MAX_PAIRS = 32
MAX_ROW_BYTES = 64
MAX_LOG_BYTES = (len(MAGIC) + 2 * MAX_ROW_BYTES + MAX_DESCRIPTOR_BYTES
                 + MAX_PAIRS * (2 * MAX_ROW_BYTES + 2 * MAX_FRAME_BYTES))


def bounded_bytes(payload, limit):
    if type(payload) is not bytes or not 1 <= len(payload) <= limit:
        raise ValueError('Bloco vazio ou excessivo.')
    return payload


def start_envelope(descriptor, count):
    if not 1 <= count <= MAX_PAIRS:
        raise ValueError('Número de pares inválido.')
    descriptor = bounded_bytes(descriptor, MAX_DESCRIPTOR_BYTES)
    output = BytesIO()
    output.write(MAGIC)
    output.write(f'descriptor_bytes\t{len(descriptor)}\npair_count\t{count}\n'.encode('ascii'))
    output.write(descriptor)
    return output


def append_pair(output, request, response):
    request = bounded_bytes(request, MAX_FRAME_BYTES)
    response = bounded_bytes(response, MAX_FRAME_BYTES)
    write_pair(output, request, response)


def write_pair(output, request, response):
    output.write(f'request_bytes\t{len(request)}\nresponse_bytes\t{len(response)}\n'.encode('ascii'))
    output.write(request)
    output.write(response)


def finish_envelope(output):
    if output.tell() > MAX_LOG_BYTES:
        raise ValueError('Lote demasiado extenso.')
    return output.getvalue()


def pack(descriptor, pairs):
    """Enquadrar bytes opacos; a validação semântica pertence ao núcleo Rust."""
    output = start_envelope(descriptor, len(pairs))
    for request, response in pairs:
        append_pair(output, request, response)
    return finish_envelope(output)


def pack_files(descriptor_path, pairs):
    """Ler só os caminhos explícitos, com limites; nunca publicar um prefixo."""
    if not 1 <= len(pairs) <= MAX_PAIRS:
        raise ValueError('Número de pares inválido.')
    with start_envelope(read_regular_file(descriptor_path, MAX_DESCRIPTOR_BYTES),
                        len(pairs)) as output:
        scratch = None
        remaining = len(pairs)
        for request, response in pairs:
            if scratch is None:
                left = bounded_bytes(read_regular_file(request, MAX_FRAME_BYTES), MAX_FRAME_BYTES)
                right = bounded_bytes(read_regular_file(response, MAX_FRAME_BYTES), MAX_FRAME_BYTES)
                append_pair(output, left, right)
                # Só reservar scratch para uma sequência de frames grandes.
                if remaining >= 8 and len(left) + len(right) >= 32768:
                    scratch = (bytearray(MAX_FRAME_BYTES + 1), bytearray(MAX_FRAME_BYTES + 1))
            else:
                left = read_regular_file_into(request, scratch[0])
                if not 1 <= len(left) <= MAX_FRAME_BYTES:
                    raise ValueError('Bloco vazio ou excessivo.')
                right = read_regular_file_into(response, scratch[1])
                if not 1 <= len(right) <= MAX_FRAME_BYTES:
                    raise ValueError('Bloco vazio ou excessivo.')
                # BytesIO copia as vistas antes de reutilizar os buffers.
                write_pair(output, left, right)
            remaining -= 1
            del left, right
        return finish_envelope(output)


def demo_log():
    """Fixture própria fixa, sem ficheiros, processos ou significado biológico."""
    descriptor = (
        b'adapter_id\tfixture-adapter\nadapter_version\t1.2.3\nbackend\tcpu\n'
        b'cpu_threads\t1\nmemory_mib\t64\nvram_mib\t0\ndisk_mib\t0\n'
        b'timeout_s\t10\nnetwork\tnone\n'
        b'artifact_sha256\tabcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789\n'
    )
    pairs = []
    for request_id, payload, rejected in ((1, b'fixture\x00\xff\n---\n', False),
                                          (2, b'', False), (3, b'fixture', True)):
        prefix = (f'contract\t1\nrequest_id\t{request_id}\nadapter_id\tfixture-adapter\n'
                  'adapter_version\t1.2.3\noperation\tfixture-echo\n').encode('ascii')
        request = prefix + f'payload_bytes\t{len(payload)}\n---\n'.encode('ascii') + payload
        reply = b'' if rejected else payload
        status = 'rejected' if rejected else 'ok'
        response = (prefix + f'status\t{status}\npayload_bytes\t{len(reply)}\n---\n'.encode('ascii')
                    + reply)
        pairs.append((request, response))
    return pack(descriptor, pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--demo', action='store_true', help='lote sintético fixo sem ficheiros')
    parser.add_argument('--descriptor', type=Path, metavar='FICHEIRO')
    parser.add_argument('--pair', type=Path, nargs=2, action='append',
                        metavar=('PEDIDO', 'RESPOSTA'), help='repetir até 32 pares')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        if args.demo:
            if args.descriptor is not None or args.pair is not None:
                raise ValueError('A demonstração não aceita ficheiros.')
            payload = demo_log()
        else:
            if args.descriptor is None or args.pair is None:
                raise ValueError('Faltam descritor ou pares.')
            payload = pack_files(args.descriptor, args.pair)
    except ValueError:
        return report_error('Dados de enquadramento inválidos.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish(payload, args.output)


if __name__ == '__main__':
    exit_cli(main())
