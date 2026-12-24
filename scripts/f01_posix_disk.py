"""Single-use, fixed-size NBD backend on inherited pipes. No client path, mount or device."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import tempfile
from typing import BinaryIO, Iterator

from scripts.f01_sandbox import BUILD_SCRATCH

BLOCK = 4096
# One flex group, no backup, journal or resize area. Kernel ext4 reserves 4096 more blocks.
OVERHEAD = 4301 + 4096
BLOCKS = BUILD_SCRATCH // BLOCK + OVERHEAD
SIZE = BLOCKS * BLOCK
MAX_IO = 32 * 1024**2
MAX_REQUESTS = 500_000
READ, WRITE, DISCONNECT, FLUSH = range(4)
FUA = 1
REQUEST = struct.Struct(">IHHQQI")
REPLY = struct.Struct(">IIQ")
# NBD oldstyle, fixed export. Advertise only HAS_FLAGS, SEND_FLUSH, SEND_FUA.
GREETING = struct.pack(">8sQQI124x", b"NBDMAGIC", 0x420281861253, SIZE, 1 | 4 | 8)


def check_disk(store: BinaryIO) -> None:
    info = os.fstat(store.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 0
            or info.st_size != SIZE or info.st_blocks * 512 < SIZE):
        raise ValueError("Missing physical reservation")


@contextmanager
def volume() -> Iterator[BinaryIO]:
    with tempfile.TemporaryDirectory(prefix="f01-posix-") as directory:
        if shutil.disk_usage(directory).free < 2 * SIZE:
            raise OSError("Insufficient space for POSIX test")
        path = Path(directory) / "scratch.img"
        with path.open("x+b") as store:
            store.truncate(SIZE)
            subprocess.run(
                ["/usr/sbin/mke2fs", "-q", "-t", "ext4", "-F", "-b", str(BLOCK), "-N", "65536",
                 "-G", "128", "-m", "0", "-O", "^resize_inode,^has_journal,^orphan_file,sparse_super2",
                 "-E", "nodiscard,lazy_itable_init=1,num_backup_sb=0", path.name, str(BLOCKS)],
                cwd=directory, env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin"}, stdin=subprocess.DEVNULL,
                timeout=30, check=True,
            )
            if not os.path.samestat(path.lstat(), os.fstat(store.fileno())):
                raise ValueError("Image replaced")
            path.unlink()
            os.posix_fallocate(store.fileno(), 0, SIZE)
            os.fsync(store.fileno())
            check_disk(store)
            yield store
            check_disk(store)


class Coverage:
    """Compare actual reads with prior writes. Count each verified block once."""

    def __init__(self, blocks: int):
        self.hashes = bytearray(blocks * 32)
        self.written = bytearray(blocks)
        self.verified = bytearray(blocks)

    def transfer(self, offset: int, data: bytes, *, writing: bool) -> None:
        end = offset + len(data)
        if writing and offset % BLOCK:
            self.written[offset // BLOCK] = 0
        if writing and end % BLOCK:
            self.written[end // BLOCK] = 0
        view = memoryview(data)
        for index in range((offset + BLOCK - 1) // BLOCK, end // BLOCK):
            if not writing and not self.written[index]:
                continue
            start = index * BLOCK - offset
            digest = hashlib.sha256(view[start:start+BLOCK]).digest()
            slot = slice(index * 32, (index + 1) * 32)
            if writing:
                self.hashes[slot] = digest
                self.written[index] = 1
            elif self.hashes[slot] != digest:
                raise ValueError("Disk read differs from written bytes")
            else:
                self.verified[index] = 1


def decode(header: bytes) -> tuple[int, int, int, int, int]:
    if len(header) != REQUEST.size:
        raise ValueError("Missing disconnect or short request")
    magic, flags, op, ticket, offset, length = REQUEST.unpack(header)
    if magic != 0x25609513 or flags not in ((0, FUA) if op == WRITE else (0,)):
        raise ValueError("Unsupported NBD request")
    if op in (READ, WRITE):
        if not 0 < length <= MAX_IO or offset + length > SIZE or offset % 512 or length % 512:
            raise ValueError("Invalid NBD range")
    elif op not in (FLUSH, DISCONNECT) or length or offset:
        raise ValueError("Unsupported NBD operation")
    return flags, op, ticket, offset, length


def sync(store: BinaryIO) -> None:
    store.flush()
    os.fsync(store.fileno())


def send(target: BinaryIO, data: bytes) -> None:
    if target.write(data) != len(data):
        raise OSError("Short write")


def serve(reader: BinaryIO, writer: BinaryIO, store: BinaryIO) -> dict[str, int]:
    check_disk(store)
    coverage = Coverage(BLOCKS)
    send(writer, GREETING)
    writer.flush()
    totals = [0, 0]
    flushes = 0
    for number in range(1, MAX_REQUESTS + 1):
        flags, op, ticket, offset, length = decode(reader.read(REQUEST.size))
        if op == DISCONNECT:
            sync(store)
            verified = coverage.verified.count(1) * BLOCK
            if not flushes or min(totals) < BUILD_SCRATCH or verified < BUILD_SCRATCH:
                raise ValueError("Incomplete POSIX disk coverage")
            return {"read_bytes": totals[READ], "written_bytes": totals[WRITE],
                    "distinct_blocks_verified_bytes": verified, "requests": number, "flushes": flushes}
        reply = b""
        if op in (READ, WRITE):
            totals[op] += length
            if totals[op] > 2 * SIZE:
                raise ValueError("Excessive disk traffic")
            store.seek(offset)
            data = (store if op == READ else reader).read(length)
            if len(data) != length:
                raise ValueError("Truncated transfer")
            if op == WRITE:
                send(store, data)
            else:
                reply = data
            coverage.transfer(offset, data, writing=op == WRITE)
        if op == FLUSH or flags == FUA:
            sync(store)
            flushes += 1
        send(writer, REPLY.pack(0x67446698, 0, ticket))
        if reply:
            send(writer, reply)
        writer.flush()
    raise ValueError("Too many disk requests")
