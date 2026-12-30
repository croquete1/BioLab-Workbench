"""Extremidade privada da testemunha. Apenas o eco fixo, uma entrega."""
from contextlib import ExitStack
from dataclasses import dataclass
import os
import struct
import sys
import time

from tests.fixtures import echo_frame, echo_limits as limits, echo_storage
from tests.fixtures.echo_limits import require

START = struct.Struct(">QII")
READY = struct.Struct(">II16sQQI")
ALLOW_PREFIX = b"P"
PREFIX_SENT = b"R"


@dataclass(frozen=True)
class InputGate:
    deadline: float
    delivering: bool
    origin: echo_storage.Extent
    allocated: echo_storage.Meter

    def _notify(self, message: bytes) -> None:
        limits.remaining(self.deadline)
        require(self.allocated() == self.origin)
        require(limits.read_control(1) is None)
        require(sys.stdout.buffer.write(message) == len(message))
        sys.stdout.buffer.flush()

    def arm(self, pid: int, owner: int, nonce: bytes) -> None:
        # A testemunha tem de observar os processos e instalar a guarda
        # de morte antes de o trabalhador receber o primeiro byte do eco.
        require(pid > 1 and len(nonce) == 16)
        self._notify(READY.pack(pid, owner, nonce, *self.origin))
        require(limits.take_control(1, self.deadline) == ALLOW_PREFIX)

    def decide(self) -> bool:
        self._notify(PREFIX_SENT)
        command = limits.take_control(1, self.deadline)
        require(self.delivering and command in (b"G", b"C"))
        limits.require_end(self.deadline)
        require(self.allocated() == self.origin)
        return command == b"G"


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
    delivering = mode in ("deliver-shared", "deliver-integrated")
    shared = delivering or mode == "hold-shared"

    with ExitStack() as stack:
        if mode == "deliver-integrated" and sys.platform == "win32":
            from pathlib import Path
            from tests.fixtures.volume_windows import member

            stack.enter_context(member(Path.cwd()))
        transfer, allocated = stack.enter_context(echo_storage.guarded_extent(shared))
        origin = allocated()
        gate = InputGate(deadline, delivering, origin, allocated)
        require(origin.size == len(payload) and origin.index != 0)
        if not delivering:
            require(transfer(payload) == payload)
        limits.remaining(deadline)
        if sys.platform == "win32":
            from tests.fixtures.echo_job import ACTIVE
            from tests.fixtures.echo_windows import roundtrip

            require(not pipes)
            limits.verify_windows_limits(ACTIVE)
            reply = roundtrip(frame, deadline, gate=gate)
            if reply is not None:
                require(reply == frame)
                reply = expected(frame)
        else:
            from tests.fixtures.echo_family_linux import deliver

            require(sys.platform == "linux" and len(pipes) == 2)
            require(pipes[0] != pipes[1] and min(pipes) > 2)
            require(os.fstat(pipes[0]).st_ino == os.fstat(pipes[1]).st_ino)
            reply = deliver(frame, deadline, parent, (pipes[0], pipes[1]), gate)
        require(delivering)
        if reply is None:
            return CANCELLED
        require(reply == expected(frame))
        require(transfer(reply.partition(b"---\n")[2]) == payload)
    limits.remaining(deadline)
    require(sys.stdout.buffer.write(reply) == len(reply))
    sys.stdout.buffer.flush()
    return 0
