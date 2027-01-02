"""Relatórios de duas descrições protegidas, sem acesso à fila ativa."""
import json
import os
from pathlib import Path

from . import output_ledger, queue_compare, queue_recovery, queue_summary, workspace_output
from .output_ledger import _require

FOLDER = "queue-reports"
INPUTS = ("queue-before-v1.json", "queue-reopened-v1.json")


def _read(path: Path) -> bytes:
    info = path.lstat()
    output_ledger._check(info)
    _require(info.st_ino and 0 < info.st_size <= queue_summary.MAX_QUEUE_INPUT)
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


def _json(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def plan() -> dict[str, bytes]:
    directory = output_ledger._PROFILE.parent
    identity = output_ledger._folder(directory)
    paths = [directory / name for name in INPUTS]
    originals = [path.lstat() for path in paths]
    before = _read(paths[0])
    old = queue_summary.decode_snapshot(before)
    previous = queue_summary.summarize_queue(old)
    after = _read(paths[1])
    new = queue_summary.decode_snapshot(after)
    result = queue_recovery._diagnose(old, previous, new, synthetic=True)
    _require(result["outcome"] == "consistent")
    comparison = queue_compare._compare_validated(old["jobs"], new["jobs"], previous, result["observed"])
    for path, info, data in zip(paths, originals, (before, after), strict=True):
        workspace_output._owned_content(path, info, 1, data)
    workspace_output._directory(directory, identity)
    return {
        "atual.json": _json(result["observed"]),
        "comparacao.json": _json(comparison),
        "recuperacao.json": queue_recovery.render(result, "json"),
        "recuperacao.html": queue_recovery.render(result, "html"),
    }
