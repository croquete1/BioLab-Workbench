"""Replay a pinned npm comparison from a source digest manifest and a signed archive."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import metadata_frame, read_small, unique_fields
from scripts.f01_materials import MAX_NPM_BYTES
from scripts.f01_npm_provenance import compare_archive, snapshot

REPORT = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-npm-sources.json"
SHA256 = "015fc7a297be599e97a26db386ad3c0f78d0a758dd98dd104504a79480acfedc"


def observations() -> dict:
    with REPORT.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError
    rows = json.loads(raw, object_pairs_hook=unique_fields)
    if rows.keys() != {path for path, row in snapshot().items() if not row["provenance"]}:
        raise ValueError
    return rows


def compare_files(files: dict[str, str], sources: dict) -> dict[str, object]:
    if not files or files.keys() != sources.keys():
        raise ValueError
    checks = []
    changed = []
    exact = absent = js_exact = js_total = 0
    for name in sorted(files):
        digest, source = files[name], sources[name]
        if source is None:
            absent += 1
        elif not isinstance(source, str) or not re.fullmatch("[0-9a-f]{64}", source):
            raise ValueError
        elif source == digest:
            exact += 1
        else:
            changed.append(name)
        if name.endswith((".js", ".cjs", ".mjs")):
            js_total += 1
            js_exact += int(source == digest)
        checks.append([name, digest, source])
    raw = json.dumps(checks, separators=(",", ":")).encode("ascii")
    return {"files": len(files), "changed": changed, "exact": exact, "absent_count": absent,
            "js_exact": js_exact, "js_total": js_total,
            "comparison_sha256": hashlib.sha256(raw).hexdigest()}


def replay(path: str, stream: BinaryIO) -> dict[str, object]:
    row = observations().get(path)
    if not row:
        raise ValueError
    sources = json.loads(metadata_frame(stream).decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(sources, dict) or len(sources) != row["files"]:
        raise ValueError
    data = stream.read(MAX_NPM_BYTES + 1)
    # No archive parser sees bytes before size, SHA-512 and SHA-256 match.
    compare_archive(path, data)
    files: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if member.isdir():
                continue
            root, _, name = member.name.partition("/")
            if (not member.isfile() or not root or not name or name in files
                    or name not in sources or member.size > 10_000_000):
                raise ValueError
            content = archive.extractfile(member)
            if content is None:
                raise ValueError
            with content:
                files[name] = hashlib.sha256(content.read()).hexdigest()
    result = compare_files(files, sources)
    if any(row[key] != value for key, value in result.items()):
        raise ValueError
    return {"observation": result, "commit": row["commit"], "method": row["method"],
            "build_provenance_verified": False, "execution_authorized": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("lock_path")
    args = parser.parse_args()
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    return write_inventory_json(replay(args.lock_path, stream))


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError, tarfile.TarError):
        exit_cli(report_error("Entrada divergente da comparação npm.", 1))
