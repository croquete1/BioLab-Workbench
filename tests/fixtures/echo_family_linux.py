"""Teto conjunto comprovável para os dois processos descartáveis Linux."""
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import time

from tests.fixtures import echo_limits as limits, echo_linux, process_tree
from tests.fixtures.echo_frame import LOSS_PREFIX_BYTES, MAX_FRAME_BYTES
from tests.fixtures.echo_limits import require
from tests.fixtures.echo_supervisor import InputGate


def reap_family(descriptors: tuple[int, int], lost: bool) -> None:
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


def _reduce(kind: int, maximum: int) -> None:
    old = resource.getrlimit(kind)
    require(all(v == resource.RLIM_INFINITY or v >= maximum for v in old))
    resource.setrlimit(kind, (maximum, maximum))
    require(resource.getrlimit(kind) == (maximum, maximum))


def _prepare(parent: int) -> None:
    # Este intérprete é o supervisor fixo, nunca o runner nem a testemunha.
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(Path(sys.argv[0]).resolve() == Path(__file__).with_name("echo_loss.py").resolve())
    require(os.geteuid() != 0 and parent > 1 and os.getppid() == parent)
    require(len(os.listdir("/proc/self/task")) == 1)
    require(echo_linux._prctl(echo_linux.PR_SET_PDEATHSIG, signal.SIGKILL) == 0)
    require(os.getppid() == parent)
    require(echo_linux._prctl(echo_linux.PR_SET_NO_NEW_PRIVS, 1) == 0)
    process_tree.become_subreaper()
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    _reduce(resource.RLIMIT_AS, limits.SHARE_BYTES)
    _reduce(resource.RLIMIT_CPU, limits.WORKER_SECONDS)
    _reduce(resource.RLIMIT_CORE, 0)
    limits.refuse_linux_memory(limits.SHARE_BYTES)
    # A única vista já foi materializada e perdeu o descritor de escrita.
    _reduce(resource.RLIMIT_FSIZE, 0)


def _members(pid: int) -> list[int]:
    with open(f"/proc/{pid}/task/{pid}/children", "rb") as source:
        raw = source.read(64)
    require(len(raw) < 64)
    return [int(value) for value in raw.split()]


def check_family(witness: int, parent: int, worker: int) -> tuple[int, int]:
    require(parent > 1 and worker > 1 and parent != worker)
    require(_members(witness) == [parent] and _members(parent) == [worker])
    mask = os.sched_getaffinity(parent)
    require(len(mask) == 1 and os.sched_getaffinity(worker) == mask)
    total = 0
    for pid, budget in ((parent, limits.SUPERVISOR_SECONDS), (worker, limits.WORKER_SECONDS)):
        for kind, maximum in (
            (resource.RLIMIT_AS, limits.SHARE_BYTES),
            (resource.RLIMIT_CPU, budget),
            (resource.RLIMIT_CORE, 0),
            (resource.RLIMIT_FSIZE, 0),
            (resource.RLIMIT_NPROC, 0),
        ):
            soft, hard = resource.prlimit(pid, kind)
            require(soft == hard == maximum)
            if kind == resource.RLIMIT_AS:
                total += hard
    require(resource.prlimit(worker, resource.RLIMIT_NOFILE) == (0, 0))
    require(total == limits.MEMORY_BYTES)
    return 2, total


def deliver(frame: bytes, deadline: float, parent: int, pipes: tuple[int, int],
            gate: InputGate) -> bytes | None:
    _prepare(parent)
    fixture = str(Path(__file__).with_name("adapter-process.py").resolve())
    with os.fdopen(pipes[0], "rb", buffering=0) as reader, os.fdopen(pipes[1], "wb") as writer:
        limits.remaining(deadline)
        with subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", fixture, "limited-guarded"], env={},
            stdin=reader, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, close_fds=True,
        ) as child:
            try:
                reader.close()
                _reduce(resource.RLIMIT_CPU, limits.SUPERVISOR_SECONDS)
                _reduce(resource.RLIMIT_NPROC, 0)
                with limits.observe_process(child):
                    release = limits.RELEASE + os.getpid().to_bytes(4, "big")
                    require(writer.write(release) == len(release))
                    writer.flush()
                    require(limits.take_control(1, deadline, source=child.stdout) == limits.PROOF)
                    echo_linux.verify_worker(child)
                    gate.arm(child.pid, 0, bytes(16))
                    require(child.poll() is None)
                    limits.remaining(deadline)
                    require(writer.write(frame[:LOSS_PREFIX_BYTES]) == LOSS_PREFIX_BYTES)
                    writer.flush()
                    require(child.poll() is None)
                    proceed = gate.decide()
                    require(child.poll() is None)
                    if not proceed:
                        child.kill()
                        require(child.wait(timeout=3) == -signal.SIGKILL and child.stdout.read(1) == b"")
                        return None
                    # A testemunha fecha a sua cópia antes da continuação.
                    tail = frame[LOSS_PREFIX_BYTES:]
                    require(writer.write(tail) == len(tail))
                    writer.close()
                    reply = child.stdout.read(MAX_FRAME_BYTES + 1)
                    require(len(reply) <= MAX_FRAME_BYTES and time.monotonic() < deadline)
                    require(child.wait(timeout=limits.remaining(deadline)) == 0)
                    return reply
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)
