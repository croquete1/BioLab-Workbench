"""Controlador de uma entrega. O observador exterior termina este processo em READY."""
import os
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.cli_exit import write_complete
from tests.fixtures import echo_limits as limits, echo_suite_guard as guard
from tests.fixtures.delivery_tree import observe
from tests.fixtures.echo_limits import require
from tests.fixtures.echo_probe import require_descriptor
from tests.metadata_build import GUARDED, build_producers


def control() -> None:
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and len(sys.argv) == 1)
    if sys.platform == "linux":
        guard._linux_start()
    mode = limits.take_control(1, time.monotonic() + guard.CONTROL_SECONDS)
    require(mode in (b"D", b"R"))
    folder = Path.cwd()
    require(re.fullmatch(r"bl-integrated-[a-zA-Z0-9_-]+", folder.name))
    storage = folder / "shared"
    if "BIOLAB_TEST_ECHO_TMPFS" in os.environ:
        require(sys.platform == "linux" and os.environ["BIOLAB_TEST_ECHO_TMPFS"] == "2097152")
        storage = Path("/scratch/shared")
    if "BIOLAB_TEST_ECHO_NTFS" in os.environ:
        from tests.fixtures.ntfs_probe import ROOT, _drive

        storage = _drive(os.environ["BIOLAB_TEST_ECHO_NTFS"]) / ROOT / "shared"
    require(not (folder / "state").exists())
    require_descriptor()
    binary = build_producers(integrated=True, release=mode == b"R")[GUARDED]
    require_descriptor()
    with observe(binary, folder, storage) as owner:
        child = owner.process
        write_complete(child.stdin, b"S")
        ready = limits.take_control(9, time.monotonic() + guard.CONTROL_SECONDS, source=child.stdout)
        require(ready[:5] == b"READY" and child.poll() is None)
        write_complete(sys.stdout.buffer, ready + child.pid.to_bytes(4, "big"))
        # Não existe uma decisão válida neste ensaio. Mesmo em EOF ou
        # tempo esgotado é obrigatório recusar e recolher a subárvore.
        limits.take_control(1, time.monotonic() + limits.DEADLINE)
        raise limits.ObservationError("controller not interrupted")


if __name__ == "__main__":
    try:
        control()
    except (OSError, RuntimeError, ValueError):
        raise SystemExit(24) from None
