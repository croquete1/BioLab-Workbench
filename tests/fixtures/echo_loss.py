"""Testemunha exterior da entrega e da perda forçada do mesmo supervisor."""
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_frame, echo_limits as limits, echo_supervisor, process_tree
from tests.fixtures.echo_limits import require
from tests.fixtures.echo_storage import Extent

TIMEOUT = limits.DEADLINE
DELIVERIES = ("deliver-shared", "deliver-integrated")
SUPERVISORS = ("hold-frame", "hold-shared", *DELIVERIES)
ArmedObserver = Callable[[int, int, int, bytes], None]


@dataclass(frozen=True)
class Result:
    action: bytes
    notice: bytes
    reply: bytes
    processes: int
    remaining: int
    memory: int
    allocated: int


def _env() -> dict[str, str]:
    return {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}


def _handshake(identifier: bytes | None, deadline: float, notice: bytes = b"") -> bool:
    if identifier is None:
        return time.monotonic() < deadline
    try:
        limits.remaining(deadline)
        require(limits.read_control(1) is None)
        require(sys.stderr.buffer.write(notice) == len(notice))
        sys.stderr.buffer.flush()
        require(limits.take_control(5, deadline) == b"C" + identifier)
        limits.require_end(deadline)
        return True
    except (OSError, limits.ObservationError):
        return False


def _choose(frame: bytes, mode: str, deadline: float, attached: bool,
            origin: Extent) -> tuple[bytes, bytes]:
    identifier = echo_frame.fixed_identifier(frame) if attached else None
    notice = b"R" + identifier if identifier is not None else b""
    try:
        if mode in (*DELIVERIES, "hold-shared"):
            from tests.fixtures.observe_slots import delivery_identity

            require(identifier is not None)
            tag = b"D" if mode in DELIVERIES else b"S"
            directory = delivery_identity(origin)
            notice = tag + identifier + directory + echo_frame.RESERVATION.pack(b"BLQ2", *origin)
            if tag == b"D":
                action = limits.confirm_delivery(notice, deadline, observe_loss=mode == "deliver-integrated")
            else:
                action = b"K" if _handshake(identifier, deadline, notice) else b""
            require(delivery_identity(origin) == directory)
            return action, notice
        return (b"K" if _handshake(identifier, deadline, notice) else b""), notice
    except (OSError, limits.ObservationError):
        # Até na recusa, observar a recolha de todos os processos vivos.
        return b"", b""


def _finish(supervisor: subprocess.Popen, frame: bytes, action: bytes, deadline: float,
            writer) -> bytes:
    from tests.fixtures.echo_probe import CANCELLED

    require(supervisor.poll() is None)
    if action not in (b"G", b"C"):
        # A cópia da escrita Linux permanece aberta. A observação tem de
        # distinguir a morte pelo kernel de uma saída voluntária por EOF.
        supervisor.kill()
        status = 1 if sys.platform == "win32" else -signal.SIGKILL
        require(supervisor.wait(timeout=3) == status)
        require(supervisor.stdout.read(1) == b"")
        return b""
    if writer is not None:
        writer.close()
    limits.remaining(deadline)
    require(supervisor.stdin.write(action) == 1)
    supervisor.stdin.close()
    expected = echo_supervisor.expected(frame) if action == b"G" else b""
    reply = limits.take_control(len(expected), deadline, source=supervisor.stdout)
    limits.require_end(deadline, source=supervisor.stdout)
    require(reply == expected)
    status = 0 if action == b"G" else CANCELLED
    require(supervisor.wait(timeout=limits.remaining(deadline)) == status)
    return reply


def _windows(supervisor: subprocess.Popen, info: bytes, choose: Callable, finish: Callable,
             family) -> Result:
    from tests.fixtures import echo_profile

    pid, custodian, nonce, _, _, allocated = echo_supervisor.READY.unpack(info)
    with ExitStack() as stack:
        family.verify_members(supervisor.pid, pid, custodian)
        stack.enter_context(family.guard_supervisor(supervisor))
        worker = family.witness(stack, pid)
        owner = family.witness(stack, custodian)
        with echo_profile.observe(nonce) as (_, folder):
            root = folder.parent
        action, notice = choose()
        active = all(family.kernel.WaitForSingleObject(handle, 0) == 258 for handle in (worker, owner))
        family.verify_members(supervisor.pid, pid, custodian)
        reply = finish(action)
        status = family.exit_code(worker)
        require(family.exit_code(owner) == 0)
        echo_profile._require_removed(root)
        total, remaining, memory = family.empty()
        require(active and action)
        if action == b"X":
            # A perda do dono termina o supervisor (1) e fecha o último
            # handle do Job do trabalhador. A guarda do perfil sai com 0.
            require(status == 0 and not reply)
        elif action != b"K":
            require(status == (0 if action == b"G" else 1))
        return Result(action, notice, reply, total, remaining, memory, allocated)


def _linux(supervisor: subprocess.Popen, info: bytes, choose: Callable, finish: Callable) -> Result:
    from tests.fixtures.echo_family_linux import check_family

    pid, owner, nonce, _, _, allocated = echo_supervisor.READY.unpack(info)
    require(pid > 1 and not owner and not any(nonce))
    with ExitStack() as stack:
        descriptor = os.pidfd_open(pid)
        stack.callback(os.close, descriptor)
        watched = select.poll()
        watched.register(descriptor, select.POLLIN)
        require(not watched.poll(0))
        total, memory = check_family(os.getpid(), supervisor.pid, pid)
        action, notice = choose()
        active = not watched.poll(0)
        require(check_family(os.getpid(), supervisor.pid, pid) == (total, memory))
        reply = finish(action)
        require(any(event & select.POLLIN for _, event in watched.poll(3000)))
        if action not in (b"G", b"C"):
            status = os.waitid(os.P_PIDFD, descriptor, os.WEXITED | os.WNOHANG)
            require(status is not None and status.si_pid == pid
                    and status.si_code == os.CLD_KILLED and status.si_status == signal.SIGKILL)
        # Encontra também um zombie que o supervisor devia ter recolhido.
        process_tree.require_no_children()
        require(active and action)
        return Result(action, notice, reply, total, 0, memory, allocated)


def _start_supervisor(mode: str, owner: ExitStack):
    require(mode in SUPERVISORS)
    with ExitStack() as inherited:
        delivery = ()
        writer = None
        if sys.platform == "linux":
            delivery = os.pipe()
            inherited.callback(os.close, delivery[0])
            writer = owner.enter_context(os.fdopen(delivery[1], "wb", buffering=0))
        child = owner.enter_context(subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), mode,
             *map(str, delivery)],
            env=_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, close_fds=True, pass_fds=delivery,
        ))
        return child, writer


def _cleanup(supervisor: subprocess.Popen) -> None:
    if supervisor.poll() is None:
        try:
            supervisor.stdin.close()
            supervisor.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            supervisor.kill()
            supervisor.wait(timeout=3)


def _failure_code(error: Exception) -> int:
    # Só códigos de recusa. Não exportar argumentos, caminhos nem mensagens.
    if isinstance(error, OSError):
        code = getattr(error, "winerror", None)
        if code in (39, 112):
            return 51
        if code == 5:
            return 52
        if code in (32, 33):
            return 53
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
        return 54
    trace = error.__traceback__
    # A primeira etapa reconhecida identifica a operação. O mesmo auxiliar
    # de extensão também verifica handles de volume e de Job.
    stages = {
        "tests.fixtures.volume_windows": 55,
        "tests.fixtures.extent_windows": 56,
        "tests.fixtures.echo_storage": 56,
        "tests.fixtures.echo_windows": 57,
        "tests.fixtures.echo_profile": 57,
        "tests.fixtures.echo_job": 58,
    }
    stage = None
    while trace is not None:
        module = trace.tb_frame.f_globals.get("__name__")
        if stage is None:
            stage = stages.get(module)
        if stage == 56 and module == "tests.fixtures.extent_windows":
            detail = {"_preallocate": 60, "_initialize": 61, "_verify": 62, "_deny_growth": 63}
            if trace.tb_frame.f_code.co_name in detail:
                return detail[trace.tb_frame.f_code.co_name]
        trace = trace.tb_next
    return stage or 59


class StartupRefusal(limits.ObservationError):
    """Recusa observada antes do primeiro aviso do supervisor."""

    def __init__(self, code: int):
        super().__init__("supervisor refused startup")
        self.code = code


def _initial_notice(supervisor: subprocess.Popen, mode: str, deadline: float) -> bytes:
    try:
        return limits.take_control(echo_supervisor.READY.size, deadline, source=supervisor.stdout)
    except limits.ObservationError:
        # Só aceitar um código após saída observada e dentro do prazo original.
        if mode == "deliver-integrated" and sys.platform == "win32":
            code = supervisor.wait(timeout=min(0.1, limits.remaining(deadline)))
            limits.remaining(deadline)
            if 51 <= code <= 63:
                raise StartupRefusal(code) from None
        raise


def _observe(frame: bytes, mode: str, deadline: float, attached: bool, *,
             observer: ArmedObserver | None = None) -> Result:
    echo_frame.fixed_identifier(frame)
    require(sys.platform in ("win32", "linux"))
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    if sys.platform == "linux":
        require(len(os.listdir("/proc/self/task")) == 1)
        require(not Path("/proc/thread-self/children").read_bytes())
        process_tree.become_subreaper()
    limits.remaining(deadline)
    with ExitStack() as stack:
        family = None
        if sys.platform == "win32":
            from tests.fixtures.echo_job import observe_family
            family = stack.enter_context(observe_family())
        supervisor, writer = _start_supervisor(mode, stack)
        try:
            if family is not None:
                family.attach(supervisor)
            limits.remaining(deadline)
            data = echo_supervisor.START.pack(int(deadline * 1_000_000_000), os.getpid(), len(frame)) + frame
            require(supervisor.stdin.write(data) == len(data))
            supervisor.stdin.flush()
            info = _initial_notice(supervisor, mode, deadline)
            origin = Extent(*echo_supervisor.READY.unpack(info)[3:])
            require(origin.size == echo_frame.MAX_PAYLOAD_BYTES)
            require(supervisor.poll() is None)

            def choose() -> tuple[bytes, bytes]:
                if observer is not None:
                    worker, custodian, nonce, *_ = echo_supervisor.READY.unpack(info)
                    observer(supervisor.pid, worker, custodian, nonce)
                limits.remaining(deadline)
                require(supervisor.stdin.write(echo_supervisor.ALLOW_PREFIX) == 1)
                supervisor.stdin.flush()
                sent = limits.take_control(1, deadline, source=supervisor.stdout)
                require(sent == echo_supervisor.PREFIX_SENT and supervisor.poll() is None)
                return _choose(frame, mode, deadline, attached, origin)

            def finish(action: bytes) -> bytes:
                return _finish(supervisor, frame, action, deadline, writer)

            if family is not None:
                return _windows(supervisor, info, choose, finish, family)
            return _linux(supervisor, info, choose, finish)
        finally:
            try:
                _cleanup(supervisor)
            finally:
                if sys.platform == "linux" and sys.exc_info()[0] is not None:
                    process_tree.reap_after_failure()


def _report(result: Result, deadline: float) -> None:
    if result.notice[:1] in (b"D", b"S"):
        from tests.fixtures.echo_storage import _exclusive_delivery

        with _exclusive_delivery():
            pass  # A extensão e o bloqueio têm de estar livres em simultâneo.
    limits.remaining(deadline)
    require(result.remaining == 0 and result.memory == limits.MEMORY_BYTES)
    if result.notice:
        platform = b"W" if sys.platform == "win32" else b"L"
        report = b"BLT1" + result.notice + result.action + platform + struct.pack(
            ">BBIII", result.processes, result.remaining, result.memory, result.allocated, 0,
        )
        require(sys.stderr.buffer.write(report) == len(report))
        sys.stderr.buffer.flush()


def guarded(frame: bytes, deadline: float, *, integrated: bool = False) -> tuple[int, bytes]:
    from tests.fixtures.echo_probe import CANCELLED, OWNER_LOST

    mode = "deliver-integrated" if integrated else "deliver-shared"
    try:
        result = _observe(frame, mode, deadline, True)
    except StartupRefusal as error:
        if integrated and sys.platform == "win32" and 51 <= error.code <= 63:
            return error.code, b""
        raise
    if integrated and result.action == b"X":
        from tests.fixtures.echo_storage import _exclusive_delivery

        # A fila desapareceu. Não existe destino para um recibo. Só o
        # observador que reteve o processo original pode conferir este fim.
        require(result.remaining == 0 and result.memory == limits.MEMORY_BYTES and not result.reply)
        with _exclusive_delivery():
            limits.remaining(deadline)
        return OWNER_LOST, b""
    require(result.action in (b"G", b"C"))
    _report(result, deadline)
    return (0 if result.action == b"G" else CANCELLED), result.reply


def witness(*, attached: bool = False, shared: bool = False,
            observer: ArmedObserver | None = None) -> None:
    from tests.fixtures.echo_probe import require_descriptor

    deadline = time.monotonic() + TIMEOUT
    require_descriptor()
    limits.remaining(deadline)
    require(not shared or attached)
    if attached:
        count = int.from_bytes(limits.take_control(4, deadline), "big")
        require(0 < count <= echo_frame.MAX_FRAME_BYTES)
        frame = limits.take_control(count, deadline)
    else:
        frame = (b"contract\t1\nrequest_id\t7\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\n"
                 b"operation\tfixture-echo\npayload_bytes\t65536\n---\n" + bytes(range(256)) * 256)
    mode = "hold-shared" if shared else "hold-frame"
    result = _observe(frame, mode, deadline, attached, observer=observer)
    require(result.action == b"K" and not result.reply)
    _report(result, deadline)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["witness"]:
            witness()
        elif sys.argv[1:] in (["watch"], ["watch-shared"]):
            witness(attached=True, shared=sys.argv[1] == "watch-shared")
        elif len(sys.argv) > 1 and sys.argv[1] in SUPERVISORS:
            require(len(sys.argv) == (4 if sys.platform == "linux" else 2))
            raise SystemExit(echo_supervisor.supervise(sys.argv[1], tuple(map(int, sys.argv[2:]))))
        else:
            raise SystemExit(64)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        if sys.platform == "win32" and sys.argv[1:] == ["deliver-integrated"]:
            raise SystemExit(_failure_code(error)) from None
        raise SystemExit(24) from None
