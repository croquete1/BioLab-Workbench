"""Observador de teste exterior à própria testemunha. Nunca emite um recibo."""
from contextlib import ExitStack
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_frame, echo_limits as limits, echo_loss, echo_supervisor, process_tree
from tests.fixtures.echo_limits import require
from tests.fixtures.observe_slots import delivery_identity


def _linux_children(witness: subprocess.Popen, stack: ExitStack) -> tuple[int, int]:
    from tests.fixtures.echo_family_linux import _members, check_family

    require(_members(os.getpid()) == [witness.pid])
    supervisor, = _members(witness.pid)
    worker, = _members(supervisor)
    require(check_family(witness.pid, supervisor, worker) == (2, limits.MEMORY_BYTES))
    parent = os.pidfd_open(supervisor)
    stack.callback(os.close, parent)
    child = os.pidfd_open(worker)
    stack.callback(os.close, child)
    require(_members(witness.pid) == [supervisor] and _members(supervisor) == [worker])
    for descriptor in (parent, child):
        poll = select.poll()
        poll.register(descriptor, select.POLLIN)
        require(not poll.poll(0))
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


def _inspect(witness: subprocess.Popen, family, frame: bytes, deadline: float, mode: str) -> bytes:
    lost = mode in ("lose", "lose-stop")
    data = len(frame).to_bytes(4, "big") + frame
    require(witness.stdin.write(data) == len(data))
    witness.stdin.flush()
    notice = limits.take_control(echo_frame.SHARED_NOTICE, deadline, source=witness.stderr)
    require(notice[:21] == b"D" + echo_frame.fixed_identifier(frame) + delivery_identity())
    with ExitStack() as stack:
        if family is None:
            descriptors = _linux_children(witness, stack)
        else:
            members = family.members()
            require(witness.pid in members)
            handles = [family.witness(stack, pid) for pid in members - {witness.pid}]
            require(len(handles) == 3 and members == family.members())
        _confirmation(witness, notice, deadline, b"C" if mode == "lose-stop" else b"G")
        if lost:
            witness.kill()
            require(witness.wait(timeout=3) == (1 if family else -signal.SIGKILL))
            require(witness.stdout.read(1) == witness.stderr.read(1) == b"")
            reply = b""
        else:
            reply = _remove_receipt(witness, frame, notice, deadline)
        if family is None:
            _linux_reap(descriptors, lost)
        else:
            exits = sorted(family.exit_code(handle) for handle in handles)
            require(exits == ([0, 1, 24] if lost else [0, 0, 0]))
            require(family.empty() == (4, 0, limits.MEMORY_BYTES))
        return reply


def main() -> None:
    from tests.fixtures.echo_probe import require_descriptor
    from tests.fixtures.echo_storage import _exclusive_delivery

    deadline = time.monotonic() + limits.DEADLINE
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(sys.argv[1:] in (["lose"], ["lose-stop"], ["omit"]))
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
        fixture = str(Path(__file__).resolve().with_name("echo_probe.py"))
        witness = stack.enter_context(subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", fixture, "deliver"], env=echo_loss._env(),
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
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit(24) from None
