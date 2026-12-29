"""Implementação de fixture do contrato v1 para testes entre processos."""

import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures.echo_frame import MAX_FRAME_BYTES, parse_request, response

MODES = {"echo", "truncated", "wrong-version", "exit-nonzero", "overflow"}
ATTEMPT_MODES = {"attempt-echo", "attempt-reject", "attempt-truncated", "attempt-exit-nonzero"}
LIMITED_MODES = {"limited-echo", "limited-reject", "limited-overflow", "limited-exit-nonzero",
                 "limited-timeout", "limited-cancel", "limited-guarded"}


def fail() -> None:
    raise SystemExit(2)


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in MODES | ATTEMPT_MODES | LIMITED_MODES:
        raise SystemExit(64)
    limited = sys.argv[1] in LIMITED_MODES
    attempt = limited or sys.argv[1] in ATTEMPT_MODES
    mode = sys.argv[1].removeprefix("attempt-").removeprefix("limited-")
    if limited:
        import time

        from tests.fixtures.echo_limits import worker_ready

        worker_ready(guarded=mode == "guarded")
        if mode == "timeout":
            time.sleep(12)
    frame = sys.stdin.buffer.read(MAX_FRAME_BYTES + 1)
    if len(frame) > MAX_FRAME_BYTES:
        fail()
    try:
        request_id, adapter_id, adapter_version, operation = parse_request(frame, attempt=attempt)
    except ValueError:
        fail()
    payload = frame.partition(b"---\n")[2]
    if limited and mode == "cancel":
        # A confirmação identifica o pedido que o trabalhador já validou.
        # Deixar uma resposta incompleta no canal antes da paragem pedida.
        sys.stdout.buffer.write(int(request_id).to_bytes(4, "big") + b"contract\t1\n")
        sys.stdout.buffer.flush()
        time.sleep(12)
        fail()
    if limited and mode == "overflow":
        sys.stdout.buffer.write(b"!" * (MAX_FRAME_BYTES + 1))
        return
    sys.stdout.buffer.write(
        response(request_id, adapter_id, adapter_version, operation, payload, mode)
    )
    sys.stdout.buffer.flush()
    if mode == "exit-nonzero":
        raise SystemExit(23)
    if mode == "overflow":
        while True:
            sys.stdout.buffer.write(b"!" * 8_192)
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
