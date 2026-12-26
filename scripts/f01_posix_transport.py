"""Single-connection NBD bridge. Only the Docker pipes use length-bounded zlib frames."""
import struct
import sys
import zlib

READ, WRITE, DISCONNECT, FLUSH = range(4)
FUA = 1
MAX_IO = 32 * 1024**2
MAX_REQUESTS = 500_000
REQUEST = struct.Struct(">IHHQQI")
REPLY = struct.Struct(">IIQ")
HELLO = struct.Struct(">8sQQI124x")
LENGTH = struct.Struct(">I")


def greeting(size: int) -> bytes:
    # NBD oldstyle, fixed export. Advertise only HAS_FLAGS, SEND_FLUSH, SEND_FUA.
    return HELLO.pack(b"NBDMAGIC", 0x420281861253, size, 1 | 4 | 8)


def decode(header: bytes, size: int) -> tuple[int, int, int, int, int]:
    if len(header) != REQUEST.size:
        raise ValueError("Missing disconnect or short request")
    magic, flags, op, ticket, offset, length = REQUEST.unpack(header)
    if magic != 0x25609513 or flags not in ((0, FUA) if op == WRITE else (0,)):
        raise ValueError("Unsupported NBD request")
    if op in (READ, WRITE):
        if not 0 < length <= MAX_IO or offset + length > size or offset % 512 or length % 512:
            raise ValueError("Invalid NBD range")
    elif op not in (FLUSH, DISCONNECT) or length or offset:
        raise ValueError("Unsupported NBD operation")
    return flags, op, ticket, offset, length


def frame(data: bytes) -> bytes:
    if not 0 < len(data) <= MAX_IO:
        raise ValueError("Unexpected NBD payload size")
    compressed = zlib.compress(data, level=1)
    if len(compressed) >= len(data):
        return LENGTH.pack(0) + data
    return LENGTH.pack(len(compressed)) + compressed


def receive(stream, length: int) -> tuple[bytes, int]:
    if not 0 < length <= MAX_IO:
        raise ValueError("Unexpected NBD payload size")
    prefix = stream.read(LENGTH.size)
    if len(prefix) != LENGTH.size:
        raise ValueError("Truncated frame prefix")
    count, = LENGTH.unpack(prefix)
    if count >= length:
        raise ValueError("Invalid frame length")
    data = stream.read(count or length)
    if len(data) != (count or length):
        raise ValueError("Truncated frame")
    if count:
        decoder = zlib.decompressobj()
        try:
            data = decoder.decompress(data, length + 1)
        except zlib.error as exc:
            raise ValueError("Corrupt frame") from exc
        if len(data) != length or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError("Invalid compressed frame")
    return data, LENGTH.size + (count or length)


def bridge(peer, incoming, outgoing) -> None:
    import _socket

    hello = incoming.read(HELLO.size)
    if len(hello) != HELLO.size:
        raise ValueError("Truncated NBD greeting")
    size = HELLO.unpack(hello)[2]
    if hello != greeting(size):
        raise ValueError("Invalid NBD greeting")
    peer.sendall(hello)
    for _ in range(MAX_REQUESTS):
        header = peer.recv(REQUEST.size, _socket.MSG_WAITALL)
        _, op, ticket, _, length = decode(header, size)
        outgoing.write(header)
        if op == WRITE:
            data = peer.recv(length, _socket.MSG_WAITALL)
            if len(data) != length:
                raise ValueError("Short NBD write")
            outgoing.write(frame(data))
        outgoing.flush()
        if op == DISCONNECT:
            if incoming.read(1):
                raise ValueError("Trailing pipe data")
            return
        response = incoming.read(REPLY.size)
        if response != REPLY.pack(0x67446698, 0, ticket):
            raise ValueError("Unexpected NBD reply")
        peer.sendall(response)
        if op == READ:
            peer.sendall(receive(incoming, length)[0])
    raise ValueError("Too many NBD requests")


def main() -> None:
    # CPython's built-in Unix sockets allow a minimal appliance without site packages.
    import _socket
    import os

    os.umask(0o077)
    path = "/dev/shm/io"
    listener = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
    try:
        listener.bind(path)
        listener.listen(1)
        descriptor, _ = listener._accept()
    finally:
        listener.close()
    os.unlink(path)
    peer = _socket.socket(fileno=descriptor)
    try:
        bridge(peer, sys.stdin.buffer, sys.stdout.buffer)
    finally:
        peer.close()


if __name__ == "__main__":
    main()
