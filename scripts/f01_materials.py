"""Offline observations for F01. No extraction, package imports or approval."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import BinaryIO

from scripts.f01_pins import INDEX_SHA256, VIEWER_DIGESTS, VIEWER_SET_SHA256
from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import SOURCES, check_material, read_small, unique_fields

INDEX = Path(__file__).resolve().parents[1] / "docs" / "f01-openmm-exclusions.json"
NPM_COUNT = 734
NPM_BYTES = 239_689_030
MAX_NPM_BYTES = 5_092_084
NPM_SET_SHA256 = "da8b408b4c0ee41abb77fee19fd05093085dab7ff532e3263b0ee9afc4c84788"
MAX_BLOB = 512 * 1024**2

DIRECT_DIGESTS = {
    "package.json": "06a1ef4e5edf8bca92e489432c7ee5e81bb3f90dbb6715e5c71aff05f249e741",
    "package-lock.json": "280d41e42bdca84ee31785e2c464ddd0d1d5187fbc24f50ebfcc4560612bd9f6",
}
VIEWER_ROOTS = (
    "argparse", "esbuild", "esbuild-sass-plugin", "sass", "react", "react-dom",
    "immutable", "io-ts", "mutative", "react-markdown", "remark-gfm", "rxjs", "tslib",
)


def resolve(packages: dict, parent: str, dependency: str) -> str | None:
    while True:
        path = f"{parent}/node_modules/{dependency}" if parent else f"node_modules/{dependency}"
        if path in packages:
            return path
        if not parent:
            return None
        parent = parent.rpartition("/node_modules/")[0]


def viewer_roots(direct_sass: bool) -> tuple[str, ...]:
    if direct_sass:
        return tuple(name for name in VIEWER_ROOTS if name != "esbuild-sass-plugin")
    return VIEWER_ROOTS


def viewer_paths(packages: dict, *, direct_sass: bool = False) -> list[str]:
    pending = ["node_modules/" + name for name in viewer_roots(direct_sass)]
    seen: set[str] = set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        item = packages[path]
        optional = item.get("optionalDependencies", {})
        peers = item.get("peerDependenciesMeta", {})
        for kind in ("dependencies", "optionalDependencies", "peerDependencies"):
            for name in item.get(kind, {}):
                target = resolve(packages, path, name)
                if target:
                    pending.append(target)
                elif name not in optional and not (
                        kind == "peerDependencies" and peers.get(name, {}).get("optional") is True):
                    raise ValueError
    return sorted(seen)

def viewer_lock(data: bytes, *, direct_sass: bool = False) -> dict[str, object]:
    check_material(SOURCES["molstar"], "package-lock.json", data)
    packages = json.loads(data)["packages"]
    paths = viewer_paths(packages, direct_sass=direct_sass)
    names = {path.split("node_modules/")[-1] for path in paths}
    if len(paths) != (164 if direct_sass else 198) or names.intersection({"glob", "minimatch", "@scarf/scarf", "jest"}):
        raise ValueError
    manifest = {
        "name": "biolab-viewer-inputs", "version": "0.0.0", "private": True,
        "dependencies": {name: packages["node_modules/" + name]["version"] for name in viewer_roots(direct_sass)},
    }
    # Keep upstream integrity and nesting. The new project has no devDependencies.
    selected = {path: {key: value for key, value in packages[path].items() if key != "dev"}
                for path in paths}
    lock = {
        "name": manifest["name"], "version": manifest["version"], "lockfileVersion": 3,
        "requires": True, "packages": {"": manifest, **selected},
    }
    result = {"package.json": manifest, "package-lock.json": lock}
    for name, item in result.items():
        encoded = json.dumps(item, sort_keys=True, separators=(",", ":")).encode("ascii")
        if hashlib.sha256(encoded).hexdigest() != (DIRECT_DIGESTS if direct_sass else VIEWER_DIGESTS)[name]:
            raise ValueError
    return result


def exclusion_rows() -> list[dict]:
    with INDEX.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError
    return json.loads(raw)


def exclusions() -> dict[str, int]:
    return {entry["git_blob"]: entry["size"] for entry in exclusion_rows()}


def read_prefix(stream: BinaryIO, limit: int) -> bytes:
    data = bytearray()
    while len(data) < limit:
        chunk = stream.read(min(limit - len(data), 65536))
        if not chunk:
            break
        data.extend(chunk)
    return bytes(data)


def inspect_blob(stream: BinaryIO) -> dict[str, object]:
    blocked = exclusions()
    # Only buffer up to the largest excluded file. Git hashes include the byte length.
    data = read_prefix(stream, max(blocked.values()) + 1)
    if not data:
        raise ValueError
    size = len(data)
    if size in blocked.values():
        header = f"blob {size}\0".encode("ascii")
        # Git object identity is used for rejection only, never for establishing trust.
        blob = hashlib.sha1(header + data, usedforsecurity=False).hexdigest()
        if blob in blocked:
            raise ValueError
    digest = hashlib.sha256(data)
    while chunk := stream.read(65536):
        size += len(chunk)
        if size > MAX_BLOB:
            raise ValueError
        digest.update(chunk)
    return {"bytes": size, "sha256": digest.hexdigest(), "excluded_blob_match": False}


def npm_archive(stream: BinaryIO) -> dict[str, object]:
    data = read_prefix(stream, MAX_NPM_BYTES + 1)
    if not data or len(data) > MAX_NPM_BYTES:
        raise ValueError
    integrity = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
    return {"bytes": len(data), "integrity": "sha512-" + integrity}


def npm_set(data: bytes, *, viewer: bool = False) -> dict[str, object]:
    count, size_total, expected = (
        (198, 198_929_177, VIEWER_SET_SHA256) if viewer
        else (NPM_COUNT, NPM_BYTES, NPM_SET_SHA256)
    )
    rows = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError
    seen: dict[str, int] = {}
    total = 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"integrity", "bytes"}:
            raise ValueError
        size, sri = row["bytes"], row["integrity"]
        if (type(size) is not int or not 0 < size <= MAX_NPM_BYTES
                or not isinstance(sri, str) or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", sri)
                or sri in seen):
            raise ValueError
        seen[sri] = size
        total += size
    canonical = "".join(f"{key} {seen[key]}\n" for key in sorted(seen)).encode("ascii")
    if total != size_total or hashlib.sha256(canonical).hexdigest() != expected:
        raise ValueError
    report: dict[str, object] = {
        "set_sha256": expected, "distinct_integrities": len(seen), "total_bytes": total,
        "reported_integrities_match": True,
    }
    if viewer:
        report["archive_inventory"] = canonical.decode("ascii")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("npm-archive", "npm-set", "viewer-set", "openmm-blob", "viewer-lock"))
    args = parser.parse_args()
    try:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise ValueError
        if args.mode == "viewer-lock":
            result = viewer_lock(read_small(stream))
        elif args.mode == "openmm-blob":
            result = inspect_blob(stream)
        elif args.mode in ("npm-set", "viewer-set"):
            result = npm_set(read_small(stream), viewer=args.mode == "viewer-set")
        else:
            result = npm_archive(stream)
        return write_inventory_json({"observation": result, "execution_authorized": False,
                                     "rights_verified": False, "attestation_verified": False})
    except (OSError, ValueError, RecursionError):
        return report_error("Material inválido, divergente ou excluído.", 1)


if __name__ == "__main__":
    exit_cli(main())
