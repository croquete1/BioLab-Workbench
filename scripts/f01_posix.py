"""Synthetic Linux POSIX test inside Docker via a software-only machine and a private disk."""
from contextlib import contextmanager
import re
import subprocess
import threading
import time
from typing import BinaryIO, Iterator

from scripts import f01_posix_disk as disk, f01_sandbox as sandbox
from scripts.f01_posix_guest import QEMU

OUTPUT = "28901e19ae53690fc968685e560a12498cad9d19edc4a3d07538b87d9cac150f"
CXX = "5db2fcbf2fec5ea843a0afc586aa6dad2d6a23cddc3d8b527411db1c2373355e"
MARKERS = [f"F01_POSIX_READY {sandbox.BUILD_SCRATCH}", f"F01_POSIX_FULL {sandbox.BUILD_SCRATCH} 0",
           "F01_POSIX_REREAD 80", "F01_POSIX_CXX " + CXX, "F01_POSIX_OUTPUT " + OUTPUT,
           f"F01_POSIX_RECOVERED {sandbox.BUILD_SCRATCH}", "F01_POSIX_UNMOUNTED"]
BRIDGE = ("/usr/bin/python3.12", "-I", "-S", "-B", "/transport.py")
TIMEOUT = 420


def confirm_console(data: bytes) -> None:
    lines = data.decode("ascii").splitlines()
    if (len(data) > 4096 or lines[:-1] != MARKERS or not lines
            or not re.fullmatch(r"\[\s*[0-9]+\.[0-9]+\] reboot: Restarting system", lines[-1])):
        completed = sum(line == expected for line, expected in zip(lines, MARKERS))
        raise ValueError(f"Incomplete guest evidence ({completed} markers)")


@contextmanager
def process(container: str, *, bridge: bool) -> Iterator[subprocess.Popen[bytes]]:
    command = ["docker", "exec", "-i", container, *BRIDGE] if bridge else ["docker", "exec", container, *QEMU]
    expired = threading.Event()

    def abort() -> None:
        expired.set()
        proc.kill()

    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE if bridge else subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            timer = threading.Timer(TIMEOUT, abort)
            timer.start()
            try:
                yield proc
                if proc.wait(timeout=10) != 0:
                    raise ValueError("POSIX test process failed")
            finally:
                timer.cancel()
                timer.join()
                if proc.poll() is None:
                    proc.kill()
    except Exception as exc:
        if expired.is_set():
            raise TimeoutError("POSIX transport deadline exceeded") from exc
        raise
    if expired.is_set():
        raise TimeoutError("POSIX transport deadline exceeded")


def transfer(container: str, store: BinaryIO) -> dict[str, int]:
    with process(container, bridge=True) as link:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if link.poll() is not None:
                raise ValueError("Disk transport terminated")
            if sandbox._run(["docker", "exec", container, "/bin/busybox", "test", "-S", "/dev/shm/io"],
                            timeout=5).returncode == 0:
                break
            time.sleep(0.1)
        else:
            raise TimeoutError("Disk transport not ready")
        with process(container, bridge=False) as vm:
            if link.stdout is None or link.stdin is None or vm.stdout is None:
                raise ValueError("Missing disk transport")
            report = disk.serve(link.stdout, link.stdin, store)
            link.stdin.close()
            confirm_console(vm.stdout.read(4097))
            if link.stdout.read(1):
                raise ValueError("Trailing disk data")
            return report


def cgroup(container: str) -> dict[str, int]:
    fields = ("memory.max", "memory.swap.max", "pids.max", "cpu.max", "memory.peak", "memory.events", "cpu.stat")
    raw = sandbox._require_success(sandbox._run(
        ["docker", "exec", container, "/bin/busybox", "cat", *("/sys/fs/cgroup/" + k for k in fields)]
    ), "cgroup POSIX")
    lines = raw.splitlines()
    if len(lines) < 7 or lines[:3] != [str(sandbox.BUILD_MEMORY), "0", str(sandbox.BUILD_PIDS)]:
        raise ValueError("Unexpected memory, swap or process limit")
    cpu, period = map(int, lines[3].split())
    metrics = dict(line.split() for line in lines[5:])
    peak = int(lines[4])
    usage = int(metrics["usage_usec"])
    if (period <= 0 or cpu != sandbox.BUILD_CPUS * period or not 0 < peak <= sandbox.BUILD_MEMORY
            or usage <= 0 or metrics["oom"] != "0" or metrics["oom_kill"] != "0"):
        raise ValueError("Unexpected cgroup metrics")
    return {"memory_peak_bytes": peak, "cpu_usage_usec": usage}


def exercise(container: str, archive_sha256: str) -> dict[str, object]:
    if not re.fullmatch("[0-9a-f]{64}", container) or not re.fullmatch("[0-9a-f]{64}", archive_sha256):
        raise ValueError("Invalid probe identity")
    started = time.monotonic()
    with disk.volume() as store:
        sandbox._require_success(sandbox._run(["docker", "start", container]), "start POSIX")
        cgroup(container)
        connected = time.monotonic()
        counters = transfer(container, store)
        duration = time.monotonic() - connected
        if not 0 < duration <= TIMEOUT:
            raise TimeoutError("Invalid POSIX transfer duration")
        metrics = cgroup(container)
    return {"schema": "f01-posix-v2", "appliance_sha256": archive_sha256, "virtual_disk_bytes": disk.SIZE,
            "transfer_ms": int(duration * 1000),
            "elapsed_ms": int((time.monotonic() - started) * 1000), **counters, **metrics,
            "usable_bytes": sandbox.BUILD_SCRATCH, "ext4_in_guest": True, "docker_bind": False,
            "enospc_verified": True, "remount_verified": True, "recovered_bytes": sandbox.BUILD_SCRATCH,
            "cxx_compiler": "g++-13", "cxx_manifest_sha256": CXX, "cxx_passes": 2,
            "compiler": "mawk-dump", "compiler_sha256": OUTPUT, "execution_authorized": False}
