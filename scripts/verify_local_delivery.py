"""F02. Integrar CLI, fila persistente e supervisor com uma única operação de teste."""
from __future__ import annotations

from contextlib import ExitStack
from enum import Enum
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.cli_exit import exit_cli, report_error, write_complete
from scripts.hardware_summary import reject_constant, unique_object
from tests.fixtures import echo_limits as limits, echo_suite_guard as guard, process_tree
from tests.fixtures.delivery_space import Site, area, retain, snapshot
from tests.fixtures.delivery_tree import JobCountMismatch, WITNESS_LOST, lose_controller, observe, require_refusal
from tests.fixtures.ntfs_probe import SpaceMismatch, Unavailable, check_preparation, prepared
from tests.fixtures.echo_limits import require
from tests.fixtures.echo_probe import CANCELLED, OWNER_LOST, REFUSED, require_descriptor
from tests.fixtures.echo_storage import CAPACITY, MAX_SLOTS, SIZE
from tests.metadata_build import BuildFailure, CORE, GUARDED, build_producers, integration_target

COUNT = MAX_SLOTS - 1
UNCONFIRMED = 26
MAX_REPORT = 4096


class Case(Enum):
    SUCCESS = "sucesso"
    CANCEL = "cancelamento"
    LOST = "perda-da-fila"
    WITNESS = "perda-da-testemunha"
    CONTROLLER = "perda-do-controlador"
    MISSING = "sem-confirmação"
    BEFORE_COMMIT = "perda-antes-da-publicação"
    BOTH = "perda-da-testemunha-e-da-fila"


def _json(data: bytes) -> dict:
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object, parse_constant=reject_constant)
    require(isinstance(obj, dict) and type(obj.get("schema_version")) is int and obj["schema_version"] == 1)
    require(obj.get("execution_authorized") is False)
    return obj


def _check_report(data: bytes, cancel: bool) -> None:
    report = _json(data)
    require(report["scope"] == "declared_echo_outcomes" and report["source"] == "observed_delivery")
    require(report["shared"] is True and report["count"] == 1 and report["cleanup_authorized"] is False)
    row, = report["outcomes"]
    elapsed = row["observation_ns"]
    require(type(elapsed) is int and 0 < elapsed < limits.DEADLINE * 1_000_000_000)
    require(row == {
        "job_id": 1, "attempt": 1, "request_id": 1, "observation_ns": elapsed,
        "state": "cancelled" if cancel else "succeeded", "reply": "not_expected" if cancel else "ok",
        "request_payload_bytes": SIZE, "response_payload_bytes": None if cancel else SIZE,
        "supervisor_exit": CANCELLED if cancel else 0, "captured_bytes": None if cancel else SIZE,
    })


def _finish(child: subprocess.Popen, code: int) -> bytes:
    deadline = time.monotonic() + guard.CONTROL_SECONDS
    data = bytearray()
    while True:
        limits.remaining(deadline)
        chunk = limits.read_control(MAX_REPORT + 1 - len(data), source=child.stdout)
        if chunk is None:
            time.sleep(0.01)
        elif not chunk:
            break
        else:
            data.extend(chunk)
            require(len(data) <= MAX_REPORT)
    limits.require_end(deadline, source=child.stderr)
    require(child.wait(timeout=limits.remaining(deadline)) == code)
    return bytes(data)


def _linux_contender(binary: Path, occupied: Site) -> None:
    from tests.fixtures.delivery_tree import VOLUME_REFUSED, _environment

    require(sys.platform == "linux")
    with area(tmpfs=False) as other:
        require(not other.storage.samefile(occupied.storage))
        env = _environment(other.folder, other.storage)
        with subprocess.Popen(
            [binary], cwd=other.folder, env=env, close_fds=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as child:
            try:
                write_complete(child.stdin, b"S")
                child.stdin.close()
                require(_finish(child, VOLUME_REFUSED) == b"")
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
        other.empty()
        require(set(os.listdir(other.folder)) == {"shared"})


def _exercise(binary: Path, site: Site, case: Case) -> None:
    with observe(binary, site.folder, site.storage) as owner, ExitStack() as stack:
        child = owner.process
        write_complete(child.stdin, b"S")
        ready = limits.take_control(9, time.monotonic() + guard.CONTROL_SECONDS, source=child.stdout)
        require(ready[:5] == b"READY" and limits.read_control(1, source=child.stdout) is None)
        tree = owner.capture(int.from_bytes(ready[5:], "big"), stack)
        site.full()
        if case is Case.SUCCESS and site.contender is not None:
            require_refusal(binary, site.contender.parent, site.contender, busy=True)
            site.full()
        elif case is Case.SUCCESS and sys.platform == "linux":
            _linux_contender(binary, site)
            site.full()
        require(child.poll() is None)
        if case is Case.LOST:
            owner.cut()
            tree.finish(child.pid, OWNER_LOST)
            require(_finish(child, child.returncode) == b"")
            return

        if case in (Case.WITNESS, Case.BOTH):
            write_complete(child.stdin, b"K")
            lost = limits.take_control(4, time.monotonic() + limits.DEADLINE, source=child.stdout)
            require(lost == b"LOST" and child.poll() is None)
            if case is Case.BOTH:
                # O dono já recolheu a testemunha. Cortá-lo antes de confirmar
                # a árvore e sem enviar a autorização de saída normal.
                owner.cut()
                tree.finish(child.pid, WITNESS_LOST, killed=child)
                require(_finish(child, child.returncode) == b"")
                return
            tree.finish(child.pid, WITNESS_LOST)
            site.held()
            write_complete(child.stdin, b"X")
            child.stdin.close()
            require(_finish(child, WITNESS_LOST) == b"")
            return

        cancel = case is Case.CANCEL
        write_complete(child.stdin, b"C" if cancel else b"G")
        end = limits.take_control(4, time.monotonic() + limits.DEADLINE, source=child.stdout)
        require(end == b"EXIT" and child.poll() is None)
        tree.finish(child.pid, CANCELLED if cancel else 0)
        site.held()
        require(limits.read_control(1, source=child.stdout) is None)
        if case is Case.BEFORE_COMMIT:
            owner.cut()
            require(_finish(child, child.returncode) == b"")
            return

        if case is Case.MISSING:
            child.stdin.close()
            require(_finish(child, UNCONFIRMED) == b"")
        else:
            write_complete(child.stdin, b"E")
            child.stdin.close()
            _check_report(_finish(child, 0), cancel)


def _inspect(core: Path, site: Site, *, previous: bytes = b"", waiting: bool = False) -> dict:
    role = "check-scratch-recovery" if previous else "inspect-scratch"
    command = [core, role, "1", site.folder / "state", site.storage]
    if waiting:
        require(not previous)
        command.append("--waiting")
    result = subprocess.run(command, input=previous, capture_output=True, timeout=10,
                            cwd=ROOT, env={k: os.environ[k] for k in ("WINDIR", "SystemRoot") if k in os.environ})
    require(result.returncode == 0 and not result.stderr and 0 < len(result.stdout) <= 8192)
    report = _json(result.stdout)
    require(report["job_count"] == MAX_SLOTS and report["total_attempts"] == COUNT)
    if previous:
        require(report["scope"] == "scratch_queue_reopening_check" and report["outcome"] == "consistent")
        require(report["recovery_verified"] is False)
    else:
        require(report["scope"] == "shared_echo" and report["publication"] == "settled")
        require(report["file_version"] == 2 and report["compiled_artifact_match"] is True)
        require(report["local_bindings_match"] is True and report["slots_have_entries"] is False)
        require(report["delivery_has_entries"] is False and report["cleanup_authorized"] is False)
        if waiting:
            require(report["processes_confirmed_empty"] is False and report["change"] is None)
            require(report["waiting"] == [{"job_id": MAX_SLOTS, "attempt": 0}])
        else:
            require(_inspect(core, site, waiting=True)["counts"] == report["counts"])
    return report


def _check_state(report: dict, case: Case, *, reopened: bool) -> int:
    success = int(case is Case.SUCCESS)
    cancel = int(case is Case.CANCEL)
    pending = COUNT - success - cancel
    require(report["counts"] == {
        "queued": 1, "succeeded": success, "cancelled": cancel, "failed": 0,
        "running": 0 if reopened else pending, "interrupted": pending if reopened else 0,
    })
    require(report["offset"] == 0 and report["next_offset"] is None)
    require(report["pending"] == [
        {"job_id": number, "attempt": 1, "state": "interrupted" if reopened else "running",
         "attempt_limit_reached": False}
        for number in range(1 + success + cancel, MAX_SLOTS)
    ])
    return pending


def _open(binary: Path, site: Site, pair: bytes, *, changed: bool) -> None:
    with observe(binary, site.folder, site.storage) as owner:
        result = owner.process.communicate(b"R" + pair, timeout=guard.CONTROL_SECONDS)
        require(owner.process.returncode == (REFUSED if changed else 0))
        require(result == (b"" if changed else b"REVIEWED", b""))
        owner.confirm_reopening()


def _verify(binaries: dict[str, Path], site: Site, case: Case, *, release: bool) -> None:
    if case is Case.CONTROLLER:
        lose_controller(site, release=release)
    else:
        if case is Case.SUCCESS and sys.platform == "win32":
            require_refusal(binaries[GUARDED], site.folder, site.storage, busy=False)
            site.empty()
        _exercise(binaries[GUARDED], site, case)
    site.empty()
    initial = snapshot(site.folder)
    count = _check_state(_inspect(binaries[CORE], site), case, reopened=False)
    site.confirm_records(initial)
    if case is Case.LOST:
        # Trocar só o registo, sem tocar no disco ou nos totais visíveis.
        queue, record, _ = initial.contents
        changed = record.replace(b"integrated-1\t", b"substitute-1\t", 1)
        require(changed != record)
        _open(binaries[GUARDED], site, queue + b"===\n" + changed, changed=True)
        require(snapshot(site.folder) == initial)
    with retain(site.folder, initial):
        _open(binaries[GUARDED], site, initial.pair, changed=False)
        final = snapshot(site.folder)
    require(_inspect(binaries[CORE], site, previous=initial.pair)["running_to_interrupted"] == count)
    require(_check_state(_inspect(binaries[CORE], site), case, reopened=True) == count)
    site.confirm_records(final)
    site.empty()
    if sys.platform == "linux":
        process_tree.require_no_children()


def _owner_status(code: int) -> str:
    # Etapas fixas de examples/guarded_echo.rs. Nunca reproduzir texto do filho.
    stage = {
        41: "create", 42: "submit", 43: "reserve", 44: "launch",
        45: "issue", 46: "input", 47: "handshake", 48: "notify",
        51: "disk_full", 52: "access", 53: "sharing", 54: "timeout",
        55: "volume", 56: "extent", 57: "worker", 58: "job", 59: "supervisor",
        60: "preallocate", 61: "initialize", 62: "allocation_check", 63: "growth_check",
        71: "reserve_quota", 72: "reserve_publication", 73: "reserve_queue",
        74: "reserve_disk_full", 75: "reserve_storage", 76: "reserve_allocation",
    }.get(code)
    return f" owner:{code}" + (f" stage:{stage}" if stage else "")


def _diagnostic(error: Exception) -> str:
    """Localizar a falha no código fixo sem incluir caminhos, argumentos ou mensagens."""
    modules = {"verify_local_delivery", "delivery_space", "delivery_tree", "delivery_controller",
               "echo_limits", "echo_probe", "echo_job", "echo_suite_guard", "metadata_build",
               "volume_windows", "ntfs_probe", "echo_windows", "echo_linux", "echo_storage", "process_tree"}
    case = "setup"
    owner = ""
    frames = []
    trace = error.__traceback__
    while trace is not None:
        frame = trace.tb_frame
        if frame.f_code is main.__code__:
            current = frame.f_locals.get("case")
            phase = frame.f_locals.get("phase")
            if phase in ("cleanup", "descriptor", "publish"):
                case = phase
            elif isinstance(current, Case):
                case = current.name
        if frame.f_code is _exercise.__code__:
            child = frame.f_locals.get("child")
            if isinstance(child, subprocess.Popen) and type(child.returncode) is int:
                # O contexto já pode ter recolhido o dono durante a limpeza.
                owner = _owner_status(child.returncode)
        module = Path(frame.f_code.co_filename).stem
        if module in modules and frame.f_code.co_name != "require":
            frames.append(f"{module}:{trace.tb_lineno}")
        trace = trace.tb_next
    category = "timeout" if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) else (
        "io" if isinstance(error, OSError) else "check")
    if isinstance(error, SpaceMismatch):
        category = f"ntfs expected:{error.expected} free:{error.observed}"
    if isinstance(error, OSError) and type(getattr(error, "winerror", None)) is int:
        category += f" win32:{error.winerror}"
    if isinstance(error, BuildFailure):
        category = f"cargo:{error.code} {error.category}"
    if isinstance(error, JobCountMismatch):
        category += f" active:{error.active} total:{error.total} expected:{error.expected}"
        if error.initial is not None:
            category += f" initial:{error.initial}"
    recent = frames[-5:]
    prefix = f"F02-DIAG {case} {category}{owner}"
    # A ponte Rust recusa linhas de diagnóstico acima de 192 caracteres.
    # Preservar os contadores e os frames mais próximos da falha.
    while recent and len(prefix) + 2 + len(" ".join(recent)) > 192:
        recent.pop(0)
    return f"{prefix} {' '.join(recent)}\n"


def main() -> int:
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(Path.cwd().resolve() == ROOT and sys.platform in ("win32", "linux"))
    args = sys.argv[1:]
    if args[:1] == ["--check-ntfs"]:
        if len(args) != 2 or len(args[1]) != 1 or not "A" <= args[1] <= "Z":
            return 64
        require_descriptor()
        try:
            check_preparation(args[1])
        except Unavailable as error:
            return report_error(f"BLOCKED_ENVIRONMENT · NTFS · {error.stage}", 3)
        write_complete(sys.stdout, "F02 NTFS preparação conferida · ensaio físico não executado\n")
        return 0
    release = args[:1] == ["--release"]
    args = args[int(release):]
    tmpfs = args == ["--prove-tmpfs"]
    ntfs = args[:1] == ["--prove-ntfs"] and len(args) <= 2
    if args and not (tmpfs or ntfs):
        return 64
    require(not tmpfs or sys.platform == "linux")
    require_descriptor()
    rows = []
    with ExitStack() as stack:
        volume = None
        if ntfs:
            volume = stack.enter_context(prepared(args[1] if len(args) == 2 else ""))
        if sys.platform == "linux":
            guard._linux_start()
        else:
            stack.enter_context(integration_target())
        binaries = build_producers(integrated=True, release=release)
        require_descriptor()
        quota = "aplicação-Windows" if sys.platform == "win32" else "reservas"
        if volume or tmpfs:
            quota = "NTFS" if volume else "tmpfs"
        empty = "Job=0" if sys.platform == "win32" else "waitpid=ECHILD"
        for case in Case:
            with area(tmpfs=tmpfs, volume=volume) as site:
                _verify(binaries, site, case, release=release)
            rows.append(f"F02 integração {case.value} {quota}={CAPACITY} {empty} reabertura=ok\n")
        # A saída dos contextos ainda pode recusar a recuperação do espaço.
        phase = "cleanup"
    phase = "descriptor"
    require_descriptor()
    phase = "publish"
    write_complete(sys.stdout, "".join(rows))
    return 0


if __name__ == "__main__":
    diagnostic = sys.argv[1:2] == ["--test-diagnostic"]
    if diagnostic:
        del sys.argv[1]
    try:
        exit_cli(main())
    except Unavailable as error:
        exit_cli(report_error(f"BLOCKED_ENVIRONMENT · NTFS · {error.stage}", 3))
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        if diagnostic:
            write_complete(sys.stdout, _diagnostic(error))
        elif "--prove-ntfs" in sys.argv[1:]:
            write_complete(sys.stderr, _diagnostic(error))
        exit_cli(report_error("F02 sem confirmação da entrega, da quota ou da saída da árvore.", 1))
