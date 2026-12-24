"""Supplemental Linux storage test for fixed output files. No upstream inputs."""
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile

TOTAL = 10 * 1024**3
CHUNK = 4 * 1024**2
GCC = "/usr/bin/gcc"
# Linux x86-64 syscall numbers. Landlock ABI 3 introduced TRUNCATE.
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
VERSION, PATH_BENEATH, NO_NEW_PRIVS = 1, 1, 38
WRITE_FILE, TRUNCATE = 1 << 1, 1 << 14
MUTATIONS = WRITE_FILE | sum(1 << bit for bit in range(5, 15))
EXECUTE, READ_FILE, READ_DIR = 1, 4, 8
FIXTURE = b"int f01_add(int x, int y) { return x + y; }\n"


class PathRule(ctypes.Structure):
    _layout_ = "ms"
    _pack_ = 1
    _fields_ = [("rights", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def layout(count: int) -> tuple[tuple[Path, ...], int]:
    if type(count) is not int or count not in (1, 2):
        raise ValueError("Invalid fixture layout")
    return tuple(Path(f"output-{index}.s") for index in range(count)), TOTAL // count


def restrict(paths: tuple[Path, ...], limit: int, *, compiler: bool = False) -> int:
    import resource

    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long

    def checked(value: int) -> int:
        if value < 0:
            raise OSError(ctypes.get_errno(), "Linux storage restriction failed")
        return value

    abi = checked(libc.syscall(CREATE_RULESET, None, 0, VERSION))
    if abi < 3:
        raise RuntimeError("Landlock ABI 3 required")
    access = [(path, WRITE_FILE | TRUNCATE) for path in paths]
    mask = ctypes.c_uint64(MUTATIONS | (EXECUTE | READ_FILE | READ_DIR if compiler else 0))
    if compiler:
        access.extend((Path(name), READ_FILE | READ_DIR)
                      for name in ("/usr/bin", "/usr/lib", "/usr/lib64") if Path(name).is_dir())
        access.extend((path, EXECUTE | READ_FILE) for path in (
            Path(GCC).resolve(strict=True), Path("/usr/libexec/gcc/x86_64-linux-gnu/13/cc1"),
            Path("/lib64/ld-linux-x86-64.so.2").resolve(strict=True)))
        access.extend([(Path("."), READ_FILE | READ_DIR), (Path("/etc/ld.so.cache"), READ_FILE),
                       (Path("/dev/null"), READ_FILE)])
    rules = checked(libc.syscall(CREATE_RULESET, ctypes.byref(mask), ctypes.sizeof(mask), 0))
    try:
        for path, rights in access:
            fd = os.open(path, os.O_PATH | os.O_NOFOLLOW)
            try:
                rule = PathRule(rights, fd)
                checked(libc.syscall(ADD_RULE, rules, PATH_BENEATH, ctypes.byref(rule), 0))
            finally:
                os.close(fd)
        checked(libc.prctl(NO_NEW_PRIVS, 1, 0, 0, 0))
        checked(libc.syscall(RESTRICT_SELF, rules, 0))
    finally:
        os.close(rules)
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (6 * 1024**3,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (180, 180))
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
    return abi


def _deny_sockets() -> None:
    sec = ctypes.CDLL("libseccomp.so.2")
    sec.seccomp_init.argtypes = [ctypes.c_uint32]
    sec.seccomp_init.restype = ctypes.c_void_p
    sec.seccomp_release.argtypes = [ctypes.c_void_p]
    sec.seccomp_release.restype = None
    sec.seccomp_load.argtypes = [ctypes.c_void_p]
    sec.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    sec.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    allow, deny = 0x7FFF0000, 0x00050000 | errno.EPERM
    context = sec.seccomp_init(allow)
    if not context:
        raise RuntimeError("Missing seccomp context")
    try:
        for name in (b"socket", b"socketpair", b"connect", b"io_uring_setup"):
            number = sec.seccomp_syscall_resolve_name(name)
            if number < 0 or sec.seccomp_rule_add(context, deny, number, 0) != 0:
                raise RuntimeError("Invalid seccomp rule")
        if sec.seccomp_load(context) != 0:
            raise RuntimeError("Cannot load seccomp")
    finally:
        sec.seccomp_release(context)


def compile_in_tree(limit: int) -> dict:
    """Run only the built-in source in a directory selected by the supervisor."""
    if (sys.platform != "linux" or os.uname().machine != "x86_64" or os.geteuid() == 0
            or os.environ.get("F01_RUNNER_ENVIRONMENT") != "github-hosted" or not 4096 <= limit <= 65536):
        raise ValueError("Invalid compiler profile")
    source, output = Path("unit.c"), Path("unit.s")
    _deny_sockets()
    abi = restrict((output,), limit, compiler=True)
    if source.read_bytes() != FIXTURE:
        raise ValueError("Unrecognised source")
    for action in (lambda: Path("/etc/passwd").open("rb"), lambda: Path("extra").open("xb"),
                   lambda: source.open("ab"), lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM)):
        try:
            handle = action()
        except PermissionError:
            continue
        handle.close()
        raise RuntimeError("Unexpected compiler capability")
    with output.open("r+b", buffering=0) as target:
        if target.write(bytes(limit)) != limit:
            raise RuntimeError("Short write")
        os.fsync(target.fileno())
        try:
            os.pwrite(target.fileno(), b"x", limit)
        except OSError as exc:
            if exc.errno != errno.EFBIG:
                raise
        else:
            raise RuntimeError("Compiler exceeded remaining quota")
    # The supervisor already supplied an empty stdin. Reopening /dev/null
    # through DEVNULL would request write access in the restricted worker.
    subprocess.run([GCC, "-nostdinc", "-S", "-pipe", str(source), "-o", str(output)],
                   check=True, timeout=10)
    assembly = output.read_bytes()
    if not 0 < len(assembly) < limit or b"f01_add" not in assembly:
        raise ValueError("Unexpected native output")
    return {"abi": abi, "reserved_bytes": limit, "overflow_rejected": True, "socket_denied": True,
            "read_outside_denied": True, "extra_file_denied": True, "source_write_denied": True,
            "assembly_sha256": hashlib.sha256(assembly).hexdigest()}


def fill(path: Path, limit: int) -> str:
    digest = hashlib.sha256()
    with path.open("r+b", buffering=0) as target:
        for offset in range(0, limit, CHUNK):
            if offset % (256 * 1024**2) == 0 and shutil.disk_usage(".").free < TOTAL:
                raise RuntimeError("Insufficient disk reserve")
            data = os.urandom(min(CHUNK, limit - offset))
            if target.write(data) != len(data):
                raise RuntimeError("Short write")
            digest.update(data)
        os.fsync(target.fileno())
        try:
            target.write(b"x")
        except OSError as exc:
            if exc.errno != errno.EFBIG:
                raise
        else:
            raise RuntimeError("File limit not enforced")
    return digest.hexdigest()


def worker(count: int) -> dict:
    if (sys.platform != "linux" or os.uname().machine != "x86_64" or os.geteuid() == 0
            or os.environ.get("F01_RUNNER_ENVIRONMENT") != "github-hosted"):
        raise RuntimeError("Requires disposable Linux x64 runner")
    paths, limit = layout(count)
    for path in paths:
        with path.open("xb"):
            pass
    abi = restrict(paths, limit)
    try:
        Path("denied").touch(exist_ok=False)
    except PermissionError:
        pass
    else:
        raise RuntimeError("Additional output accepted")
    hashes = [fill(path, limit) for path in paths]
    for path, digest in zip(paths, hashes, strict=True):
        with path.open("rb") as source:
            if path.stat().st_size != limit or hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise RuntimeError("Output verification failed")
    outputs = []
    for path in paths:
        subprocess.run([GCC, "-S", "-pipe", "-x", "c", "-", "-o", str(path)],
                       input=FIXTURE, timeout=15, check=True)
        if not 0 < path.stat().st_size <= 65536:
            raise RuntimeError("Unexpected assembly size")
        assembly = path.read_bytes()
        if b"f01_add" not in assembly:
            raise RuntimeError("Missing fixture symbol")
        outputs.append(hashlib.sha256(assembly).hexdigest())
    return {"abi": abi, "files": count, "bytes_per_file": limit, "verified_bytes": TOTAL,
            "overflow_rejected": True, "extra_file_rejected": True, "assembly_sha256": outputs}


def probe() -> dict:
    if os.environ.get("F01_RUNNER_ENVIRONMENT") != "github-hosted" or os.geteuid() == 0:
        raise RuntimeError("Unexpected runner")
    reports = []
    for count in (1, 2):
        with tempfile.TemporaryDirectory(prefix="f01-native-") as directory:
            if shutil.disk_usage(directory).free < 2 * TOTAL:
                raise RuntimeError("Insufficient free space")
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve()), str(count)],
                cwd=directory, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TMPDIR": directory,
                                    "F01_RUNNER_ENVIRONMENT": "github-hosted"},
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=240, check=True,
            )
            reports.append(json.loads(result.stdout))
    return {"layouts": reports, "dynamic_tree_verified": False, "execution_authorized": False}


if __name__ == "__main__":
    report = compile_in_tree(int(sys.argv[2])) if sys.argv[1] == "tree" else worker(int(sys.argv[1]))
    print(json.dumps(report, sort_keys=True))
