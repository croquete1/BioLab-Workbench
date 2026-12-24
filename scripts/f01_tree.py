"""Bounded file operations for the disposable F01 Docker fixture only."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from typing import BinaryIO

from scripts import f01_native_quota as native

WINDOW = 65536
MAX_REQUESTS = 64

# The client sees only relative names and replies, never supervisor paths.
CLIENT = r"""
ask() {
    printf '%s\n' "$1"
    read -r answer
    test "$answer" = "$2"
}
dump=$(mawk -W dump 'function sum(x,y) {return x+y} BEGIN {print sum(2,3)}')
test -n "$dump"
set -- $(printf '%s' "$dump" | sha256sum)
digest=$1
dir=build/$digest
ask 'mkdir build' ok
ask "mkdir $dir" ok
ask free 0
ask "rename blocks.bin $dir/data" ok
ask "release $dir/data 65536" ok
printf 'put %s/unit.tmp %s\n%s' "$dir" "${#dump}" "$dump"
read -r answer
test "$answer" = "$digest"
ask "rename $dir/unit.tmp $dir/unit.dump" ok
printf 'get %s/unit.dump\n' "$dir"
set -- $(head -c "${#dump}" | sha256sum)
test "$1" = "$digest"
printf 'free\n'
read -r left
test "$left" = "$((65536 - ${#dump}))"
printf 'put %s/cache %s\n' "$dir" "$left"
head -c "$left" /dev/zero
read -r answer
test "${#answer}" = 64
ask free 0
printf 'put %s/extra 1\nx' "$dir"
read -r answer
test "$answer" = full
ask "delete $dir/cache" ok
ask free "$left"
ask "native $dir" ok
printf 'stat %s/unit.s\n' "$dir"
read -r length expected
printf 'get %s/unit.s\n' "$dir"
set -- $(head -c "$length" | sha256sum)
test "$1" = "$expected"
ask "delete $dir/data" ok
printf 'free\n'
read -r available
test "$available" -gt 10737000000
ask finish ok
"""


def _write_slot(base: Path, data: bytes) -> None:
    # Each file is written by a fresh restricted child with an exact size limit.
    code = """
import errno, os, sys
from pathlib import Path
import f01_native_quota as native
slot = Path(".slot")
payload = sys.stdin.buffer.read(65537)
if not 0 < len(payload) <= 65536:
    raise ValueError
native.restrict((slot,), len(payload))
with slot.open("r+b", buffering=0) as target:
    if target.write(payload) != len(payload):
        raise OSError
    try:
        target.write(b"x")
    except OSError as error:
        if error.errno != errno.EFBIG:
            raise
    else:
        raise ValueError
    os.fsync(target.fileno())
"""
    module_dir = str(Path(native.__file__).resolve().parent)
    subprocess.run([sys.executable, "-I", "-B", "-S", "-c",
                    "import sys; sys.path.insert(0, sys.argv[1])\n" + code, module_dir],
                   env={"LC_ALL": "C"}, cwd=base, input=data, timeout=10, check=True)


class Tree:
    """Single writer. Only names created in this session may be used."""

    def __init__(self, base: Path, budget: int):
        if type(budget) is not int or not 0 < budget <= native.TOTAL:
            raise ValueError("Invalid tree budget")
        base.mkdir(mode=0o700)
        self.base = base
        self.budget = budget
        self.dirs = {Path(".")}
        self.files: dict[Path, int] = {}
        self.peak = 0
        self.rejected = 0
        self.compiler: dict | None = None

    @property
    def free(self) -> int:
        return self.budget - sum(self.files.values())

    def path(self, name: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}(/[a-z0-9][a-z0-9._-]{0,63}){0,3}", name):
            raise ValueError("Invalid tree name")
        path = Path(name)
        if path.parent not in self.dirs:
            raise ValueError("Unknown directory")
        for item in (path, *path.parents):
            if (self.base / item).is_symlink():
                raise ValueError("Unexpected link")
        return path

    def put(self, path: Path, data: bytes) -> str:
        if path != self.path(path.as_posix()) or path in self.files or path in self.dirs or not 0 < len(data) <= WINDOW:
            raise ValueError("Invalid output")
        if len(data) > self.free:
            self.rejected += 1
            return "full"
        slot = self.base / ".slot"
        with slot.open("xb"):
            pass
        try:
            _write_slot(self.base, data)
            if slot.stat().st_size != len(data) or slot.read_bytes() != data:
                raise ValueError("Output mismatch")
            slot.rename(self.base / path)
        finally:
            slot.unlink(missing_ok=True)
        self.files[path] = len(data)
        self.peak = max(self.peak, self.budget - self.free)
        return hashlib.sha256(data).hexdigest()

    def native_fixture(self, directory: Path) -> None:
        if (self.compiler is not None or not re.fullmatch("build/[a-f0-9]{64}", directory.as_posix())
                or directory not in self.dirs or self.rejected != 1
                or set(self.files) != {directory / "data", directory / "unit.dump"}
                or not 4096 + len(native.FIXTURE) <= self.free <= WINDOW):
            raise ValueError("Unexpected native stage")
        for path, size in self.files.items():
            if (self.base / path).stat().st_size != size:
                raise ValueError("Tree accounting mismatch")
        folder = self.base / directory
        if hashlib.sha256((folder / "unit.dump").read_bytes()).hexdigest() != directory.name:
            raise ValueError("Invalid compiler directory")
        source, output = directory / "unit.c", directory / "unit.s"
        self.put(source, native.FIXTURE)
        target = self.base / output
        with target.open("xb") as handle:
            identity = os.fstat(handle.fileno())
        limit = self.free
        self.files[output] = limit
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(Path(native.__file__).resolve()), "tree", str(limit)],
            cwd=folder, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TMPDIR": ".",
                             "F01_RUNNER_ENVIRONMENT": os.environ.get("F01_RUNNER_ENVIRONMENT", "")},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=15, check=True,
        )
        report = json.loads(result.stdout)
        info = target.lstat()
        if (not os.path.samestat(identity, info) or info.st_nlink != 1 or not 0 < info.st_size < limit
                or report["reserved_bytes"] != limit or report["overflow_rejected"] is not True
                or hashlib.sha256(target.read_bytes()).hexdigest() != report["assembly_sha256"]
                or (self.base / source).read_bytes() != native.FIXTURE):
            raise ValueError("Native compiler result mismatch")
        self.files[output] = info.st_size
        self.compiler = report

    def request(self, line: str, source: BinaryIO) -> bytes:
        parts = line.split(" ")
        if parts == ["free"]:
            return f"{self.free}\n".encode()
        if len(parts) not in (2, 3):
            raise ValueError("Invalid request")
        op, path = parts[0], self.path(parts[1])
        target = self.base / path
        if op == "mkdir" and len(parts) == 2:
            target.mkdir(mode=0o700)
            self.dirs.add(path)
        elif op == "put" and len(parts) == 3 and re.fullmatch("[1-9][0-9]{0,4}", parts[2]):
            size = int(parts[2])
            if size > WINDOW or len(data := source.read(size)) != size:
                raise ValueError("Invalid frame")
            return (self.put(path, data) + "\n").encode()
        elif op == "native" and len(parts) == 2:
            self.native_fixture(path)
        elif path not in self.files:
            raise ValueError("Unknown output")
        elif op == "release" and len(parts) == 3 and parts[2] == str(WINDOW) and self.files[path] >= WINDOW:
            with target.open("r+b") as output:
                output.truncate(self.files[path] - WINDOW)
                os.fsync(output.fileno())
            self.files[path] -= WINDOW
        elif op == "stat" and len(parts) == 2 and self.files[path] <= WINDOW:
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            return f"{self.files[path]} {digest}\n".encode()
        elif op == "get" and len(parts) == 2 and self.files[path] <= WINDOW:
            return target.read_bytes()
        elif op == "delete" and len(parts) == 2:
            target.unlink()
            del self.files[path]
        elif op == "rename" and len(parts) == 3:
            dest = self.path(parts[2])
            if dest in self.files or dest in self.dirs:
                raise ValueError("Destination exists")
            target.rename(self.base / dest)
            self.files[dest] = self.files.pop(path)
        else:
            raise ValueError("Unknown operation")
        return b"ok\n"


def exercise(container: str, root: Path, store: BinaryIO) -> dict:
    static = (root / "build" / "fixture.dump").stat().st_size
    available = native.TOTAL - static
    if (not re.fullmatch("[0-9a-f]{64}", container) or not 0 < static <= WINDOW
            or os.fstat(store.fileno()).st_size != available
            or not os.path.samestat((root / "blocks.bin").lstat(), os.fstat(store.fileno()))):
        raise ValueError("Invalid isolated storage")
    tree = Tree(root / "dynamic", available)
    (root / "blocks.bin").rename(tree.base / "blocks.bin")
    tree.files[Path("blocks.bin")] = available
    store.close()
    command = ["docker", "exec", "-i", container, "/bin/sh", "-eu", "-c", CLIENT]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(45, proc.kill)
        timer.start()
        try:
            if proc.stdout is None or proc.stdin is None:
                raise RuntimeError("Missing channel")
            for index in range(MAX_REQUESTS):
                header = proc.stdout.readline(512)
                if not header.endswith(b"\n"):
                    raise ValueError("Invalid frame header")
                if header == b"finish\n":
                    proc.stdin.write(b"ok\n")
                    proc.stdin.flush()
                    break
                proc.stdin.write(tree.request(header[:-1].decode("ascii"), proc.stdout))
                proc.stdin.flush()
            else:
                raise ValueError("Too many operations")
            if proc.stdout.read(1) or proc.wait(timeout=5) != 0:
                raise ValueError("Incomplete Docker tree test")
        finally:
            timer.cancel()
            timer.join()
            if proc.poll() is None:
                proc.kill()
    peak = static + tree.peak
    if peak != native.TOTAL or len(tree.files) != 3 or tree.rejected != 1 or tree.compiler is None:
        raise ValueError("Unexpected tree evidence")
    output, = (path for path in tree.files if path.name == "unit.dump")
    digest = hashlib.sha256((tree.base / output).read_bytes()).hexdigest()
    if output != Path("build", digest, "unit.dump"):
        raise ValueError("Output identity mismatch")
    return {"aggregate_peak_bytes": peak, "free_after_delete": tree.free, "requests": index + 1,
            "native_compiler": tree.compiler,
            "output_sha256": digest, "overflow_rejected": True, "native_mount": False}
