"""Contrato estrito da fixture de eco, comum às duas plataformas."""
import struct

# Cabeçalho privado entre o supervisor, a testemunha e a fila. Nunca é
# transmitido ao trabalhador nem incluído em relatórios de diagnóstico.
RESERVATION = struct.Struct(">4sQQI")
SHARED_NOTICE = 21 + RESERVATION.size
RECEIPT_EXTRA = 20

MAX_HEADER_BYTES = 1_024
MAX_PAYLOAD_BYTES = 65_536
MAX_FRAME_BYTES = MAX_HEADER_BYTES + MAX_PAYLOAD_BYTES
LOSS_PREFIX_BYTES = 128


def parse_request(frame: bytes, *, attempt: bool = False) -> tuple[bytes, bytes, bytes, bytes]:
    if len(frame) > MAX_FRAME_BYTES:
        raise ValueError("invalid test frame")
    header, separator, payload = frame.partition(b"---\n")
    if not separator or len(header) > MAX_HEADER_BYTES:
        raise ValueError("invalid test frame")
    rows = header.split(b"\n")
    if rows[-1] != b"":
        raise ValueError("invalid test frame")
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
        raise ValueError("invalid test frame")
    fields = []
    for row, name in zip(rows, expected, strict=True):
        key, tab, value = row.partition(b"\t")
        if not tab or key != name or b"\t" in value or b"\r" in value:
            raise ValueError("invalid test frame")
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
        raise ValueError("invalid test frame")
    declared = int(payload_bytes)
    if declared > MAX_PAYLOAD_BYTES or declared != len(payload):
        raise ValueError("invalid test frame")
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


def fixed_identifier(frame: bytes) -> bytes:
    number, *_ = parse_request(frame, attempt=True)
    if frame.partition(b"---\n")[2] != bytes(range(256)) * 256:
        raise ValueError("unexpected delivery")
    return int(number).to_bytes(4, "big")
