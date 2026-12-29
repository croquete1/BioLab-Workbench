"""Observador de teste exterior à própria testemunha. Nunca emite um recibo."""
from collections.abc import Callable, Iterator
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_frame, echo_limits as limits, echo_loss, echo_supervisor, process_tree
from tests.fixtures.echo_limits import require
from tests.fixtures.observe_slots import delivery_identity


# Canal só entre a testemunha descartável e este observador. Não guardar
# identificadores nem expor nomes ou caminhos à fila ou ao trabalhador.
MEMBERS = struct.Struct(">III16s")


def _observed_loss() -> None:
    from tests.fixtures.echo_probe import receive, require_descriptor

    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    deadline = time.monotonic() + limits.DEADLINE
    require_descriptor()
    frame = receive("deliver", deadline)

    def report(supervisor: int, worker: int, owner: int, nonce: bytes) -> None:
        record = MEMBERS.pack(supervisor, worker, owner, nonce)
        require(sys.stdout.buffer.write(record) == len(record))
        sys.stdout.buffer.flush()
        if sys.argv[1:] == ["armed"]:
            # Bloquear antes de conceder o prefixo. Só a perda deste processo
            # deve libertar o supervisor. Não fechar o canal de decisão.
            limits.require_end(deadline)
            raise limits.ObservationError("test witness not lost")

    echo_loss._observe(frame, "deliver-shared", deadline, True, observer=report)
    raise limits.ObservationError("test witness unexpectedly survived")


def _require_active(descriptor: int) -> None:
    poll = select.poll()
    poll.register(descriptor, select.POLLIN)
    require(not poll.poll(0))


def _linux_children(witness: subprocess.Popen, stack: ExitStack, armed: bytes | None) -> tuple[int, int]:
    from tests.fixtures.echo_family_linux import _members, check_family

    require(_members(os.getpid()) == [witness.pid])
    supervisor, = _members(witness.pid)
    worker, = _members(supervisor)
    if armed is not None:
        require(MEMBERS.unpack(armed) == (supervisor, worker, 0, bytes(16)))
    require(check_family(witness.pid, supervisor, worker) == (2, limits.MEMORY_BYTES))
    parent = os.pidfd_open(supervisor)
    stack.callback(os.close, parent)
    child = os.pidfd_open(worker)
    stack.callback(os.close, child)
    require(_members(witness.pid) == [supervisor] and _members(supervisor) == [worker])
    for descriptor in (parent, child):
        _require_active(descriptor)
    return parent, child


def _linux_reap(descriptors: tuple[int, int], lost: bool) -> None:
    for index, descriptor in enumerate(descriptors):
        poll = select.poll()
        poll.register(descriptor, select.POLLIN)
        require(any(event & select.POLLIN for _, event in poll.poll(3000)))
        try:
            status = os.waitid(os.P_PIDFD, descriptor, os.WEXITED | os.WNOHANG)
        except ChildProcessError:
            # Na perda, o supervisor é sempre adotado. Pode ele próprio ter
            # recolhido o trabalhador ao receber o EOF do canal de decisão.
            require(not lost or index == 1)
        else:
            require(lost and status is not None)
            # Sem a última escrita aberta, o eco pode recusar o prefixo
            # truncado por EOF antes de o kernel entregar o sinal de morte.
            refused = 24 if index == 0 else 2
            require((status.si_code, status.si_status) in (
                (os.CLD_KILLED, signal.SIGKILL), (os.CLD_EXITED, refused),
            ))
    process_tree.require_no_children()


def _confirmation(witness: subprocess.Popen, notice: bytes, deadline: float, command: bytes) -> None:
    require(limits.read_control(1) is None)
    require(sys.stderr.buffer.write(notice) == len(notice))
    sys.stderr.buffer.flush()
    require(limits.take_control(5, deadline) == command + notice[1:5])
    limits.require_end(deadline)
    require(witness.poll() is None)


def _remove_receipt(witness: subprocess.Popen, frame: bytes, notice: bytes, deadline: float) -> bytes:
    require(witness.stdin.write(b"G" + notice[1:5]) == 5)
    witness.stdin.close()
    expected = echo_supervisor.expected(frame)
    reply = limits.take_control(len(expected), deadline, source=witness.stdout)
    require(reply == expected)
    limits.require_end(deadline, source=witness.stdout)
    proof = limits.take_control(len(notice) + echo_frame.RECEIPT_EXTRA, deadline, source=witness.stderr)
    require(proof.startswith(b"BLT1" + notice + b"G"))
    limits.require_end(deadline, source=witness.stderr)
    require(witness.wait(timeout=limits.remaining(deadline)) == 0)
    return reply


def _windows_children(witness: subprocess.Popen, family, stack: ExitStack, armed: bytes):
    from tests.fixtures import echo_profile

    supervisor, worker, owner, nonce = MEMBERS.unpack(armed)
    ids = {witness.pid, supervisor, worker, owner}
    require(len(ids) == 4 and family.members() == ids)
    handles = tuple(family.witness(stack, pid) for pid in (supervisor, worker, owner))
    with echo_profile.observe(nonce) as (_, directory):
        root = directory.parent
    require(family.members() == ids)
    return handles, root


def _kill_witness(witness: subprocess.Popen) -> None:
    require(witness.poll() is None)
    witness.kill()
    require(witness.wait(timeout=3) == (1 if sys.platform == "win32" else -signal.SIGKILL))
    require(witness.stdout.read(1) == witness.stderr.read(1) == b"")


def _windows_end(family, handles: tuple[int, ...], profile: Path | None) -> None:
    exits = tuple(family.exit_code(handle) for handle in handles)
    if profile is not None:
        from tests.fixtures import echo_profile

        echo_profile._require_removed(profile)
        # O supervisor perde o Job e o trabalhador perde o Job interior
        # ou encontra a linha truncada quando o pipe fecha.
        supervisor, worker, owner = exits
        require(supervisor == 0 and worker in (0, 1) and owner == 0)
    else:
        require(exits == (0, 0, 0))
    require(family.empty() == (4, 0, limits.MEMORY_BYTES))


@contextmanager
def _watch_tree(witness: subprocess.Popen, family, armed: bytes | None,
                lost: bool) -> Iterator[Callable[[], None]]:
    with ExitStack() as stack:
        if family is None:
            descriptors = _linux_children(witness, stack, armed)

            def check_live() -> None:
                for descriptor in descriptors:
                    _require_active(descriptor)

            yield check_live
            _linux_reap(descriptors, lost)
            return
        members = family.members()
        require(witness.pid in members)
        profile = None
        if lost:
            require(armed is not None)
            handles, profile = _windows_children(witness, family, stack, armed)
        else:
            handles = tuple(family.witness(stack, pid) for pid in members - {witness.pid})
            require(len(handles) == 3 and members == family.members())

        def check_members() -> None:
            require(members == family.members())

        yield check_members
        _windows_end(family, handles, profile)


def _inspect(witness: subprocess.Popen, family, frame: bytes, deadline: float, mode: str) -> bytes:
    lost = mode in ("before", "lose", "lose-stop")
    data = len(frame).to_bytes(4, "big") + frame
    require(witness.stdin.write(data) == len(data))
    witness.stdin.flush()
    armed = None
    if mode == "before" or (family is not None and lost):
        armed = limits.take_control(MEMBERS.size, deadline, source=witness.stdout)
    if mode == "before":
        require(limits.read_control(1, source=witness.stderr) is None)
        directory = delivery_identity()
    else:
        notice = limits.take_control(echo_frame.SHARED_NOTICE, deadline, source=witness.stderr)
        directory = delivery_identity()
        require(notice[:21] == b"D" + echo_frame.fixed_identifier(frame) + directory)
    with _watch_tree(witness, family, armed, lost) as check_live:
        if mode == "before":
            require(limits.read_control(1) is None)
        else:
            _confirmation(witness, notice, deadline, b"C" if mode == "lose-stop" else b"G")
        # A medição sob carga e a perda da fila podem demorar. Conferir os
        # mesmos processos e a exclusão imediatamente antes de intervir.
        check_live()
        require(delivery_identity() == directory)
        if lost:
            _kill_witness(witness)
            return b""
        return _remove_receipt(witness, frame, notice, deadline)


def main() -> None:
    from tests.fixtures.echo_probe import require_descriptor
    from tests.fixtures.echo_storage import _exclusive_delivery

    deadline = time.monotonic() + limits.DEADLINE
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(sys.argv[1:] in (["before"], ["lose"], ["lose-stop"], ["omit"]))
    require_descriptor()
    length = int.from_bytes(limits.take_control(4, deadline), "big")
    require(0 < length <= echo_frame.MAX_FRAME_BYTES)
    frame = limits.take_control(length, deadline)
    echo_frame.fixed_identifier(frame)
    with ExitStack() as stack:
        family = None
        if sys.platform == "linux":
            require(len(os.listdir("/proc/self/task")) == 1)
            process_tree.require_no_children()
            process_tree.become_subreaper()
        else:
            from tests.fixtures.echo_job import observe_family

            family = stack.enter_context(observe_family(include_witness=True))
        script = Path(__file__).resolve()
        if sys.argv[1] == "before":
            target = str(script), "armed"
        elif family is not None and sys.argv[1] != "omit":
            target = str(script), "observe"
        else:
            target = str(script.with_name("echo_probe.py")), "deliver"
        witness = stack.enter_context(subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", *target], env=echo_loss._env(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True,
        ))
        try:
            if family is not None:
                family.attach(witness)
            reply = _inspect(witness, family, frame, deadline, sys.argv[1])
        finally:
            try:
                echo_loss._cleanup(witness)
            finally:
                if family is None and sys.exc_info()[0] is not None:
                    process_tree.reap_after_failure()
    with _exclusive_delivery():
        pass
    limits.remaining(deadline)
    if reply:
        require(sys.stdout.buffer.write(reply) == len(reply))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        if sys.argv[1:] in (["observe"], ["armed"]):
            _observed_loss()
        else:
            main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit(24) from None
