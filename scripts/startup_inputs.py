"""Leitura limitada de entradas fixas da instalação protegida."""
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import os
from pathlib import Path

from . import output_ledger, workspace_output
from .output_ledger import _require


def _read(path: Path, limit: int) -> bytes:
    info = path.lstat()
    output_ledger._check(info)
    _require(info.st_ino and 0 < info.st_size <= limit)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags | getattr(os, "O_NONBLOCK", 0))
    try:
        _require(os.path.samestat(info, os.fstat(fd)))
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(info.st_size + 1)
        _require(len(data) == info.st_size)
    finally:
        os.close(fd)
    workspace_output._owned_content(path, info, 1, data)
    return data


@contextmanager
def inputs(names: tuple[str, ...]) -> Iterator[Callable[[str, int], bytes]]:
    directory = output_ledger._PROFILE.parent
    identity = output_ledger._folder(directory)
    originals = {name: (directory / name).lstat() for name in names}
    payloads = {}

    def read(name: str, limit: int) -> bytes:
        _require(name in originals and name not in payloads)
        path = directory / name
        data = _read(path, limit)
        _require(os.path.samestat(originals[name], path.lstat()))
        payloads[name] = data
        return data

    yield read
    _require(payloads.keys() == originals.keys())
    for name, info in originals.items():
        workspace_output._owned_content(directory / name, info, 1, payloads[name])
    workspace_output._directory(directory, identity)
