"""Conferir a instalação em processo próprio. Sem comandos ou caminhos do cliente."""
import os
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import output_ledger, queue_startup, workspace_startup
from scripts.output_ledger import _require


PUBLISH = {"publish-workspace": workspace_startup.FOLDER, "publish-queue": queue_startup.FOLDER}
AUDIT = {"audit-workspace": workspace_startup.FOLDER, "audit-queue": queue_startup.FOLDER}
ACTIONS = ("verify", "check-limits", "check-workspace-plan", "check-queue-plan", *PUBLISH, *AUDIT)


def verify(probe: bool, *, required: str | None = None) -> None:
    policy = output_ledger._policy()
    policy.writer_limits()
    if probe:
        return
    domain = output_ledger.configured_binding()
    _require(domain is not None and domain.installation.physical)
    installation = domain.installation
    with installation.locked(domain.profile, readonly=True) as (fd, header, used):
        _require(installation.minimum <= used <= output_ledger._CAPACITY)
        _require(required is not None or used < output_ledger._CAPACITY)
        workspace_startup.retained(installation.root, used, required=required)
        policy.writer_limits()
        _require(output_ledger.configured_binding() == domain
                 and installation.read(fd, domain.profile, header) == used)


def execute(action: str) -> None:
    _require(action in ACTIONS)
    if action in ("check-workspace-plan", "check-queue-plan"):
        verify(True)
        plan = queue_startup.plan if action == "check-queue-plan" else workspace_startup.plan
        _require(workspace_startup.units(plan()) <= output_ledger._CAPACITY)
    elif action in PUBLISH:
        verify(False)
        workspace_startup.publish(output_ledger.configured_binding(), PUBLISH[action])
    else:
        verify(action == "check-limits", required=AUDIT.get(action))


def linux_launch(action: str) -> None:
    import ctypes as c
    import signal
    from scripts import linux_confinement as policy

    _require(os.uname().machine == "x86_64" and c.sizeof(c.c_void_p) == 8
             and len(os.listdir("/proc/self/task")) == 1)
    policy._process_identity(policy.status(os.getpid()))
    policy.external_limits()
    policy._closed_descriptors({0, 1, 2})
    policy.check_channels()
    policy._local_limits(apply=True)
    lib = c.CDLL(None, use_errno=True)
    _require(lib.prctl(policy.PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0)
    entries = ()
    if action in PUBLISH:
        domain = output_ledger.configured_binding()
        _require(domain is not None and domain.installation.physical)
        installation = domain.installation
        entries = ((installation.ledger, policy.WRITE_FILE, False),
                   (installation.root, policy.PREPARATION, True))
    policy._landlock(lib, entries, writer=True)
    policy._supervisor_filter(lib)
    policy.writer_limits()
    parent = os.getpid()
    _require(parent > 0 and signal.getsignal(signal.SIGCHLD) == signal.SIG_DFL)
    # O filho já herda os limites e a política de escrita ao nascer.
    pid = os.fork()
    if not pid:
        try:
            _require(lib.prctl(1, signal.SIGKILL, 0, 0, 0) == 0 and os.getppid() == parent)
            signal.alarm(12)
            policy._supervisor_filter(lib, leaf=True)
            execute(action)
        except BaseException:
            os._exit(1)
        os._exit(0)
    try:
        # Não reaproveitar um PID depois de recolher o filho.
        import time
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                done, status = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pid = None
                raise
            if done:
                pid = None
                _require(os.waitstatus_to_exitcode(status) == 0 and time.monotonic() <= deadline)
                return
            time.sleep(0.01)
        raise TimeoutError
    finally:
        if pid is not None:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)


def main(args: list[str]) -> int:
    try:
        _require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
        if sys.platform == "win32" and len(args) == 2 and args[0] == "--child":
            execute(args[1])
        else:
            _require(not args or (len(args) == 1 and args[0] in {"--" + name for name in ACTIONS}))
            action = args[0][2:] if args else "verify"
            if sys.platform == "win32":
                from scripts.windows_startup import launch
            else:
                _require(sys.platform == "linux")
                launch = linux_launch
            launch(action)
        return 0
    except (OSError, RuntimeError, TypeError, ValueError, ImportError, KeyError, OverflowError):
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
