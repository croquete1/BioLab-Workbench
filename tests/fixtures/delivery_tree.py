"""Observação exterior da fila efetiva. Não retirar processos de uma lista do sistema."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time
from typing import TYPE_CHECKING

from tests.fixtures import echo_limits as limits, echo_suite_guard as guard, process_tree
from tests.fixtures.echo_limits import require
from tests.fixtures.echo_probe import CANCELLED, OWNER_LOST

WITNESS_LOST = 28
CONTROLLER_LOST = 29
VOLUME_REFUSED = 30

if TYPE_CHECKING:
    from tests.fixtures.delivery_space import Site
    from tests.fixtures.echo_job import JobView


class JobCountMismatch(limits.ObservationError):
    """Contadores agregados; nunca incluir PIDs, nomes ou caminhos."""

    def __init__(self, total: int, active: int, expected: int, initial: int | None = None) -> None:
        super().__init__("unexpected passive Job count")
        self.total = total
        self.active = active
        self.expected = expected
        self.initial = initial


def _require_passive_count(view: JobView, expected: int) -> None:
    total, active = view.passive_counts()
    if active != expected:
        raise JobCountMismatch(total, active, expected)


def _confirm_passive_count(view: JobView, expected_total: int, maximum_active: int, *, expected: int = 0) -> None:
    # Observar apenas a contagem exterior. Nunca terminar nem admitir membros.
    deadline = time.monotonic() + 2
    previous = maximum_active
    while True:
        total, active = view.passive_counts()
        remaining = deadline - time.monotonic()
        if total != expected_total or not expected <= active <= previous or remaining <= 0:
            raise JobCountMismatch(total, active, expected, expected_total)
        if active == expected:
            return
        previous = active
        time.sleep(min(0.01, remaining))


@dataclass(frozen=True)
class WindowsTree:
    view: JobView
    witness: int
    worker: int
    others: tuple[int, ...]
    profile: Path
    total: int

    @classmethod
    def capture(cls, view: JobView, owner: int, witness: int, stack: ExitStack,
                *, controller: int | None = None) -> WindowsTree:
        from tests.fixtures.echo_windows import observe_container

        # O Job exterior não impõe nenhum limite nem termina processos.
        # Os auxiliares transitórios da medição já saíram nesta barreira.
        count = 5 + int(controller is not None)
        total, active = view.passive_counts()
        require(active == count)
        ids = view.active_ids(count)
        require(owner in ids and witness in ids and owner != witness)
        if controller is not None:
            require(controller in ids and controller not in (owner, witness))
        handles = {pid: view.witness(stack, pid) for pid in ids if pid not in (owner, controller)}
        require(view.active_ids(count) == ids)
        isolated = [(pid, root) for pid, handle in handles.items() if (root := observe_container(handle))]
        require(len(isolated) == 1 and isolated[0][0] != witness)
        worker_id, profile = isolated[0]
        worker = handles.pop(worker_id)
        witness_handle = handles.pop(witness)
        require(view.active_ids(count) == ids)
        require(view.passive_counts() == (total, count))
        return cls(view, witness_handle, worker, tuple(handles.values()), profile, total)

    def finish(self, owner: int, expected: int, *, killed: subprocess.Popen | None = None) -> None:
        from tests.fixtures.echo_profile import _require_removed

        if killed is not None:
            require(expected == WITNESS_LOST and killed.pid == owner and killed.poll() == 1)
        lost = expected == OWNER_LOST or killed is not None
        require(self.view.exit_code(self.witness) == (1 if expected == WITNESS_LOST else expected))
        worker = self.view.exit_code(self.worker)
        others = sorted(self.view.exit_code(handle) for handle in self.others)
        if expected == WITNESS_LOST:
            # O Job fecha ou o trabalhador recusa a linha truncada pelo EOF.
            require(worker in (0, 1) and others == [0, 0])
        else:
            require(worker == int(expected == CANCELLED) and others == [0, 1 if lost else expected])
        _require_removed(self.profile)
        if killed is not None:
            self._confirm_double_loss()
        elif expected == WITNESS_LOST:
            # O dono aguarda X. As saídas e o perfil já foram confirmados.
            _confirm_passive_count(self.view, self.total, len(self.others) + 3, expected=1)
        else:
            _require_passive_count(self.view, 0 if lost else 1)
        if not lost:
            require(self.view.active_ids(1) == {owner})

    def _confirm_double_loss(self) -> None:
        # Os cinco processos originais já terminaram e o perfil desapareceu.
        # A contagem exterior pode ainda estar a estabilizar. Apenas observar
        # durante a mesma janela de 2 s usada para a família Windows; nenhuma
        # nova associação, subida de contagem, terminação ou aceitação sem zero.
        _confirm_passive_count(self.view, self.total, len(self.others) + 3)


@dataclass(frozen=True)
class LinuxTree:
    witness: int
    descriptors: tuple[int, ...]

    @classmethod
    def capture(cls, owner: int, witness: int, stack: ExitStack,
                *, controller: int | None = None) -> LinuxTree:
        from tests.fixtures.echo_family_linux import _members, check_family
        from tests.fixtures.echo_linux import observe_worker

        if controller is not None:
            require(_members(os.getpid()) == [controller] and _members(controller) == [owner])
        else:
            require(_members(os.getpid()) == [owner])
        require(_members(owner) == [witness])
        supervisor, = _members(witness)
        worker, = _members(supervisor)
        bound = []
        poll = select.poll()
        for pid in (witness, supervisor, worker):
            descriptor = os.pidfd_open(pid)
            stack.callback(os.close, descriptor)
            poll.register(descriptor, select.POLLIN)
            bound.append(descriptor)
        require(not poll.poll(0) and _members(owner) == [witness])
        require(check_family(witness, supervisor, worker) == (2, limits.MEMORY_BYTES))
        observe_worker(supervisor, worker)
        require(not poll.poll(0))
        return cls(witness, tuple(bound))

    def finish(self, owner: int, expected: int, *, killed: subprocess.Popen | None = None) -> None:
        from tests.fixtures.echo_family_linux import _members, reap_family

        if killed is not None:
            require(expected == WITNESS_LOST and killed.pid == owner and killed.poll() == -signal.SIGKILL)
        lost = expected in (OWNER_LOST, CONTROLLER_LOST) or killed is not None
        witness, supervisor, worker = self.descriptors
        if expected == WITNESS_LOST:
            reap_family((supervisor, worker), lost=True)
        for index, descriptor in enumerate((witness,) if expected == WITNESS_LOST else self.descriptors):
            poll = select.poll()
            poll.register(descriptor, select.POLLIN)
            require(any(event & select.POLLIN for _, event in poll.poll(5000)))
            if expected == OWNER_LOST and index == 0:
                # A morte do dono transfere a testemunha ao subreaper. Exigir
                # a recolha pelo pidfd anterior, nunca pelo número comunicado.
                status = os.waitid(os.P_PIDFD, descriptor, os.WEXITED | os.WNOHANG)
                require(status is not None and status.si_pid == self.witness
                        and status.si_code == os.CLD_EXITED and status.si_status == OWNER_LOST)
        if lost:
            process_tree.require_no_children()
        else:
            require(_members(os.getpid()) == [owner] and not _members(owner))
            require(os.waitpid(-1, os.WNOHANG) == (0, 0))


@dataclass(frozen=True)
class GuardedOwner:
    process: subprocess.Popen
    view: JobView | None

    def capture(self, witness: int, stack: ExitStack) -> LinuxTree | WindowsTree:
        require(self.process.poll() is None and witness > 1)
        if self.view is not None:
            return WindowsTree.capture(self.view, self.process.pid, witness, stack)
        return LinuxTree.capture(self.process.pid, witness, stack)

    def cut(self) -> None:
        require(self.process.poll() is None)
        self.process.kill()
        status = self.process.wait(timeout=5)
        require(status == (1 if self.view is not None else -signal.SIGKILL))

    def confirm_reopening(self) -> None:
        # A reabertura Rust executa apenas a sonda fixa volume-member.
        # A sonda e o dono já foram recolhidos; recusar qualquer outro membro.
        require(self.process.poll() is not None)
        if self.view is not None:
            _confirm_passive_count(self.view, 2, 2)

    def empty(self) -> None:
        require(self.process.poll() is not None)
        if self.view is None:
            process_tree.require_no_children()
        else:
            _require_passive_count(self.view, 0)


def _environment(folder: Path, storage: Path) -> dict[str, str]:
    require(sys.platform in ("win32", "linux"))
    env = {name: os.environ[name] for name in ("SystemRoot", "WINDIR") if name in os.environ}
    interpreter = Path(sys.executable)
    program = "python.exe" if sys.platform == "win32" else "python3"
    require(interpreter.is_absolute() and interpreter.with_name(program).samefile(interpreter))
    env["PATH"] = str(interpreter.parent)
    if storage == Path("/scratch/shared"):
        require(sys.platform == "linux")
        env["BIOLAB_TEST_ECHO_TMPFS"] = "2097152"
    elif storage != folder / "shared":
        from tests.fixtures.ntfs_probe import ROOT, _drive

        letter = storage.drive[:1]
        require(storage == _drive(letter) / ROOT / "shared")
        env["BIOLAB_TEST_ECHO_NTFS"] = letter
    return env


@contextmanager
def _launch(command: list[Path | str], folder: Path, env: dict[str, str]) -> Iterator[GuardedOwner]:
    with ExitStack() as stack:
        view = stack.enter_context(guard._windows_job()) if sys.platform == "win32" else None
        child = stack.enter_context(subprocess.Popen(
            command, cwd=folder, env=env, close_fds=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ))
        owner = GuardedOwner(child, view)
        try:
            if view is not None:
                guard._attach(view, child)
            yield owner
            owner.empty()
        except BaseException:
            try:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
            finally:
                # Exclusivo da falha e só após recolher o dono. Uma intervenção
                # de emergência nunca conta como prova de libertação.
                guard._emergency(view)
            raise


@contextmanager
def observe(binary: Path, folder: Path, storage: Path) -> Iterator[GuardedOwner]:
    with _launch([binary], folder, _environment(folder, storage)) as owner, ExitStack() as stack:
        if owner.view is not None:
            from tests.fixtures import volume_windows

            stack.enter_context(volume_windows.layout(storage))
            volume_windows.admit(storage, owner.process)
        yield owner


def require_refusal(binary: Path, folder: Path, storage: Path, *, busy: bool) -> None:
    """O dono real, lançado sem o Job do volume, deve parar antes da criação."""
    require(sys.platform == "win32" and not (folder / "state").exists())
    with _launch([binary], folder, _environment(folder, storage)) as owner:
        if busy:
            from tests.fixtures import volume_windows

            try:
                volume_windows.admit(storage, owner.process)
            except volume_windows.Occupied:
                require(owner.process.poll() is None)
            else:
                raise limits.ObservationError("concurrent volume owner admitted")
        # Mesmo com o primeiro byte, a execução sem admissão não pode criar
        # os registos, nem aderir ao Job do outro dono por conhecer o nome.
        result = owner.process.communicate(b"S", timeout=guard.CONTROL_SECONDS)
        require(owner.process.returncode == VOLUME_REFUSED and result == (b"", b""))
    require(not any(path.name.startswith("state") for path in folder.iterdir()))
    require(not os.listdir(storage / "slots") and not os.listdir(storage / "delivery"))


def _reap_owner(pid: int, descriptor: int) -> None:
    poll = select.poll()
    poll.register(descriptor, select.POLLIN)
    require(any(event & select.POLLIN for _, event in poll.poll(10_000)))
    status = os.waitid(os.P_PIDFD, descriptor, os.WEXITED | os.WNOHANG)
    require(status is not None and status.si_pid == pid
            and status.si_code == os.CLD_EXITED and status.si_status == CONTROLLER_LOST)


def lose_controller(site: Site, *, release: bool) -> None:
    from scripts.cli_exit import write_complete

    # Só o controlador compila. O dono e os descendentes recebem o ambiente
    # mínimo de observe(). O Job exterior não detém o orçamento do volume.
    env = _environment(site.folder, site.storage)
    for name in (
        "HOME", "USERPROFILE", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
        "PROGRAMDATA", "SystemDrive", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR",
        *(("LIB", "INCLUDE", "LIBPATH") if sys.platform == "win32" else ()),
        "CARGO_HOME", "CARGO_TARGET_DIR", "CARGO_BUILD_JOBS", "CARGO_INCREMENTAL",
        "RUSTUP_HOME", "RUSTUP_TOOLCHAIN", "PATH",
    ):
        if name in os.environ:
            env[name] = os.environ[name]
    command = [*guard.PYTHON, "-W", "error", str(Path(__file__).with_name("delivery_controller.py"))]
    with _launch(command, site.folder, env) as controller, ExitStack() as stack:
        child = controller.process
        write_complete(child.stdin, b"R" if release else b"D")
        pending = limits.take_control(13, time.monotonic() + 150, source=child.stdout)
        require(pending[:5] == b"READY" and child.poll() is None)
        witness = int.from_bytes(pending[5:9], "big")
        owner = int.from_bytes(pending[9:], "big")
        require(min(owner, witness) > 1 and owner != witness)
        view = controller.view
        if view is None:
            tree = LinuxTree.capture(owner, witness, stack, controller=child.pid)
            descriptor = os.pidfd_open(owner)
            stack.callback(os.close, descriptor)
        else:
            tree = WindowsTree.capture(view, owner, witness, stack, controller=child.pid)
            descriptor = view.witness(stack, owner)
        site.full()
        require(limits.read_control(1, source=child.stdout) is None)
        controller.cut()
        if view is None:
            _reap_owner(owner, descriptor)
            tree.finish(owner, CONTROLLER_LOST)
        else:
            require(view.exit_code(descriptor) == CONTROLLER_LOST)
            tree.finish(owner, OWNER_LOST)
        deadline = time.monotonic() + guard.CONTROL_SECONDS
        limits.require_end(deadline, source=child.stdout)
        limits.require_end(deadline, source=child.stderr)
