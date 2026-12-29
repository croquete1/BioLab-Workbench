"""Extremidade privada da testemunha. Apenas o eco fixo, uma entrega."""
import os
import struct
import sys
import time

from tests.fixtures import echo_frame, echo_limits as limits, echo_storage
from tests.fixtures.echo_limits import require

START = struct.Struct(">QII")
READY = struct.Struct(">II16sQQI")


def expected(frame: bytes) -> bytes:
    fields = echo_frame.parse_request(frame, attempt=True)
    return echo_frame.response(*fields, frame.partition(b"---\n")[2], "echo")


def supervise(mode: str, pipes: tuple[int, ...]) -> int:
    from tests.fixtures.echo_probe import CANCELLED, require_descriptor

    deadline = time.monotonic() + limits.DEADLINE
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require_descriptor()
    # Sem este primeiro bloco a testemunha ainda não instalou os limites.
    expiry, parent, length = START.unpack(limits.take_control(START.size, deadline))
    deadline = min(deadline, expiry / 1_000_000_000)
    require(0 < length <= echo_frame.MAX_FRAME_BYTES and parent > 1)
    frame = limits.take_control(length, deadline)
    echo_frame.fixed_identifier(frame)
    payload = frame.partition(b"---\n")[2]
    delivering = mode == "deliver-shared"
    shared = delivering or mode == "hold-shared"

    def decide(pid: int, owner: int, nonce: bytes) -> bool:
        require(pid > 1 and len(nonce) == 16)
        record = READY.pack(pid, owner, nonce, *origin)
        limits.remaining(deadline)
        require(limits.read_control(1) is None)
        require(sys.stdout.buffer.write(record) == len(record))
        sys.stdout.buffer.flush()
        command = limits.take_control(1, deadline)
        require(delivering and command in (b"G", b"C"))
        limits.require_end(deadline)
        require(allocated() == origin)
        return command == b"G"

    with echo_storage.guarded_extent(shared) as (transfer, allocated):
        origin = allocated()
        require(origin.size == len(payload) and origin.index != 0)
        if not delivering:
            require(transfer(payload) == payload)
        limits.remaining(deadline)
        if sys.platform == "win32":
            from tests.fixtures.echo_job import ACTIVE
            from tests.fixtures.echo_windows import roundtrip

            require(not pipes)
            limits.verify_windows_limits(ACTIVE)
            reply = roundtrip(frame, deadline, decide=decide)
            if reply is not None:
                require(reply == frame)
                reply = expected(frame)
        else:
            from tests.fixtures.echo_family_linux import deliver

            require(sys.platform == "linux" and len(pipes) == 2)
            require(pipes[0] != pipes[1] and min(pipes) > 2)
            require(os.fstat(pipes[0]).st_ino == os.fstat(pipes[1]).st_ino)
            reply = deliver(frame, deadline, parent, (pipes[0], pipes[1]), decide)
        require(delivering)
        if reply is None:
            return CANCELLED
        require(reply == expected(frame))
        require(transfer(reply.partition(b"---\n")[2]) == payload)
    limits.remaining(deadline)
    require(sys.stdout.buffer.write(reply) == len(reply))
    sys.stdout.buffer.flush()
    return 0
