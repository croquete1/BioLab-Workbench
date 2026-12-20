"""Implementação de fixture do contrato v1 para testes entre processos."""

import sys

MAX_HEADER_BYTES = 1_024
MAX_PAYLOAD_BYTES = 65_536
MAX_FRAME_BYTES = MAX_HEADER_BYTES + MAX_PAYLOAD_BYTES
MODES = {"echo", "truncated", "wrong-version", "exit-nonzero", "overflow"}


def fail() -> None:
    raise SystemExit(2)


def parse_request(frame: bytes) -> tuple[bytes, bytes, bytes, bytes]:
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
        or request_id != b"7"
        or adapter_id != b"fixture-adapter"
        or adapter_version != b"1.2.3"
        or operation != b"fixture-echo"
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
    body = payload[:-1] if mode == "truncated" else payload
    declared = len(payload)
    header = (
        b"contract\t" + contract + b"\n"
        + b"request_id\t" + request_id + b"\n"
        + b"adapter_id\t" + adapter_id + b"\n"
        + b"adapter_version\t" + adapter_version + b"\n"
        + b"operation\t" + operation + b"\n"
        + b"status\tok\n"
        + b"payload_bytes\t" + str(declared).encode("ascii") + b"\n---\n"
    )
    return header + body


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        raise SystemExit(64)
    mode = sys.argv[1]
    frame = sys.stdin.buffer.read(MAX_FRAME_BYTES + 1)
    if len(frame) > MAX_FRAME_BYTES:
        fail()
    request_id, adapter_id, adapter_version, operation = parse_request(frame)
    payload = frame.partition(b"---\n")[2]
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
