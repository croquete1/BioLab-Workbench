"""Implementação de fixture do contrato v1 para testes entre processos."""

import sys

MAX_HEADER_BYTES = 1_024
MAX_PAYLOAD_BYTES = 65_536
MAX_FRAME_BYTES = MAX_HEADER_BYTES + MAX_PAYLOAD_BYTES
MODES = {"echo", "truncated", "wrong-version", "exit-nonzero", "overflow"}
ATTEMPT_MODES = {"attempt-echo", "attempt-reject", "attempt-truncated", "attempt-exit-nonzero"}
LIMITED_MODES = {"limited-echo", "limited-reject", "limited-overflow", "limited-exit-nonzero",
                 "limited-timeout", "limited-cancel"}


def fail() -> None:
    raise SystemExit(2)


def parse_request(frame: bytes, *, attempt: bool = False) -> tuple[bytes, bytes, bytes, bytes]:
    if len(frame) > MAX_FRAME_BYTES:
        fail()
    header, separator, payload = frame.partition(b"---\n")
    if not separator or len(header) > MAX_HEADER_BYTES:
        fail()
    rows = header.split(b"\n")
    if rows[-1] != b"":
        fail()
    rows = rows[:-1]
    expected = (
        b"contract",
        b"request_id",
        b"adapter_id",
        b"adapter_version",
        b"operation",
        b"payload_bytes",
    )
    if len(rows) != len(expected):
        fail()
    fields = []
    for row, name in zip(rows, expected, strict=True):
        key, tab, value = row.partition(b"\t")
        if not tab or key != name or b"\t" in value or b"\r" in value:
            fail()
        fields.append(value)
    contract, request_id, adapter_id, adapter_version, operation, payload_bytes = fields
    if (
        contract != b"1"
        or not 1 <= len(request_id) <= 10
        or not request_id.isdigit()
        or request_id.startswith(b"0")
        or int(request_id) > 4_294_967_295
        or (not attempt and request_id != b"7")
        or adapter_id != b"fixture-adapter"
        or adapter_version != b"1.2.3"
        or operation != b"fixture-echo"
        or not 1 <= len(payload_bytes) <= 5
        or not payload_bytes.isdigit()
        or (len(payload_bytes) > 1 and payload_bytes.startswith(b"0"))
    ):
        fail()
    declared = int(payload_bytes)
    if declared > MAX_PAYLOAD_BYTES or declared != len(payload):
        fail()
    return request_id, adapter_id, adapter_version, operation


def response(
    request_id: bytes,
    adapter_id: bytes,
    adapter_version: bytes,
    operation: bytes,
    payload: bytes,
    mode: str,
) -> bytes:
    contract = b"2" if mode == "wrong-version" else b"1"
    body = b"" if mode == "reject" else payload[:-1] if mode == "truncated" else payload
    declared = 0 if mode == "reject" else len(payload)
    status = b"rejected" if mode == "reject" else b"ok"
    header = (
        b"contract\t" + contract + b"\n"
        + b"request_id\t" + request_id + b"\n"
        + b"adapter_id\t" + adapter_id + b"\n"
        + b"adapter_version\t" + adapter_version + b"\n"
        + b"operation\t" + operation + b"\n"
        + b"status\t" + status + b"\n"
        + b"payload_bytes\t" + str(declared).encode("ascii") + b"\n---\n"
    )
    return header + body


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in MODES | ATTEMPT_MODES | LIMITED_MODES:
        raise SystemExit(64)
    limited = sys.argv[1] in LIMITED_MODES
    attempt = limited or sys.argv[1] in ATTEMPT_MODES
    mode = sys.argv[1].removeprefix("attempt-").removeprefix("limited-")
    if limited:
        from pathlib import Path
        import time

        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from tests.fixtures.echo_limits import worker_ready

        worker_ready()
        if mode == "timeout":
            time.sleep(12)
    frame = sys.stdin.buffer.read(MAX_FRAME_BYTES + 1)
    if len(frame) > MAX_FRAME_BYTES:
        fail()
    request_id, adapter_id, adapter_version, operation = parse_request(frame, attempt=attempt)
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
