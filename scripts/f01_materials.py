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

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import SOURCES, check_material, read_small, unique_fields

INDEX = Path(__file__).resolve().parents[1] / "docs" / "f01-openmm-exclusions.json"
INDEX_SHA256 = "920049fd6bdadfed57169a0fac436ad0de4cb06c18a38a04d5d47a867e41cda4"
NPM_COUNT = 734
NPM_BYTES = 239_689_030
MAX_NPM_BYTES = 5_092_084
NPM_SET_SHA256 = "da8b408b4c0ee41abb77fee19fd05093085dab7ff532e3263b0ee9afc4c84788"
MAX_BLOB = 512 * 1024**2
VIEWER_DIGESTS = {
    "package.json": "017f5e7fe61e3e4abd8c76da903506b59f28f9683641f96b381aeae803b3889f",
    "package-lock.json": "d40889eefb7590de4895c59fe31cdea8464ca9fa3fcdd9c9f3fba55028177ef0",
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


def viewer_paths(packages: dict) -> list[str]:
    pending = ["node_modules/" + name for name in VIEWER_ROOTS]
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

def viewer_lock(data: bytes) -> dict[str, object]:
    check_material(SOURCES["molstar"], "package-lock.json", data)
    packages = json.loads(data)["packages"]
    paths = viewer_paths(packages)
    names = {path.split("node_modules/")[-1] for path in paths}
    if len(paths) != 198 or names.intersection({"glob", "minimatch", "@scarf/scarf", "jest"}):
        raise ValueError
    manifest = {
        "name": "biolab-viewer-inputs", "version": "0.0.0", "private": True,
        "dependencies": {name: packages["node_modules/" + name]["version"] for name in VIEWER_ROOTS},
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
        if hashlib.sha256(encoded).hexdigest() != VIEWER_DIGESTS[name]:
            raise ValueError
    return result


def exclusions() -> dict[str, int]:
    with INDEX.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError
    return {entry["git_blob"]: entry["size"] for entry in json.loads(raw)}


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


def npm_set(data: bytes) -> dict[str, object]:
    rows = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(rows, list) or len(rows) != NPM_COUNT:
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
    if total != NPM_BYTES or hashlib.sha256(canonical).hexdigest() != NPM_SET_SHA256:
        raise ValueError
    return {"distinct_integrities": len(seen), "total_bytes": total,
            "reported_integrities_match": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("npm-archive", "npm-set", "openmm-blob", "viewer-lock"))
    args = parser.parse_args()
    try:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise ValueError
        if args.mode == "viewer-lock":
            result = viewer_lock(read_small(stream))
        elif args.mode == "openmm-blob":
            result = inspect_blob(stream)
        elif args.mode == "npm-set":
            result = npm_set(read_small(stream))
        else:
            result = npm_archive(stream)
        return write_inventory_json({"observation": result, "execution_authorized": False,
                                     "rights_verified": False, "attestation_verified": False})
    except (OSError, ValueError, RecursionError):
        return report_error("Material inválido, divergente ou excluído.", 1)


if __name__ == "__main__":
    exit_cli(main())
