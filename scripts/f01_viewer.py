"""Offline Mol* smoke profile. No code loading, installation or execution."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json, write_output
from scripts.f01_build_plan import MAX_INPUT, read_small, unique_fields
from scripts.f01_materials import npm_set, viewer_lock
from scripts.f01_pins import NOTICES_SHA256, VIEWER_DERIVED, VIEWER_ORIGINALS

INDEX = Path(__file__).resolve().parents[1] / "docs" / "f01-viewer-notices.json"
ENTRY = "src/apps/viewer/index.ts"
JS = "build/viewer/molstar.js"
CSS = "build/viewer/molstar.css"
MAX_BYTES = 512 * 1024**2
REMOVE = {
    ENTRY: ("import './mvs.html';", "import './embedded.html';",
            "import './favicon.ico';", "import './index.html';"),
    "src/apps/viewer/extensions.ts": (
        "import { Backgrounds } from '../../extensions/backgrounds';",
        "import { Mp4Export } from '../../extensions/mp4-export';",
        "    'backgrounds': PluginSpec.Behavior(Backgrounds),",
        "    'mp4-export': PluginSpec.Behavior(Mp4Export),",
    ),
}


def index() -> dict[str, dict]:
    with INDEX.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != NOTICES_SHA256:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)


def compare_lock(data: bytes) -> dict[str, int]:
    packages = viewer_lock(data)["package-lock.json"]["packages"]
    records = index()
    if set(packages) - {""} != set(records):
        raise ValueError
    observations = []
    for path, record in records.items():
        if any(record[key] != packages[path][key] for key in ("version", "license", "integrity")):
            raise ValueError
        observations.append({key: record[key] for key in ("bytes", "integrity")})
    npm_set(json.dumps(observations).encode(), viewer=True)
    return {"paths": len(records), "mapped": sum(row["mapped"] for row in records.values()),
            "no_separate_notice": sum(not row["notices"] for row in records.values())}


def profile_patch(path: str, data: bytes) -> bytes:
    if path not in REMOVE or hashlib.sha256(data).hexdigest() != VIEWER_ORIGINALS[path]:
        raise ValueError
    lines = data.decode("utf-8").splitlines(keepends=True)
    updated = lines.copy()
    for line in REMOVE[path]:
        if updated.count(line + "\n") != 1:
            raise ValueError
        updated.remove(line + "\n")
    if hashlib.sha256("".join(updated).encode()).hexdigest() != VIEWER_DERIVED[path]:
        raise ValueError
    return "".join(difflib.unified_diff(lines, updated, "a/" + path, "b/" + path)).encode()


def package_path(path: str) -> str | None:
    # Parse the last dependency boundary. Never fall back to a known parent.
    if len(path) > 1024 or not re.fullmatch(r"[a-zA-Z0-9._@+/-]+", path):
        raise ValueError
    parts = path.split("/")
    if any(part in ("", ".", "..") or part.endswith(".") for part in parts):
        raise ValueError
    if not path.endswith((".ts", ".tsx", ".js", ".cjs", ".mjs", ".css", ".scss", ".json")):
        raise ValueError
    if path.startswith("src/"):
        if ("node_modules" in path.lower().split("/") or path.lower().startswith(
                ("src/extensions/mp4-export/", "src/extensions/backgrounds/"))):
            raise ValueError
        return None
    if parts[0] != "node_modules" or len(parts) < 3:
        raise ValueError
    pos = 0
    while True:
        if pos + 1 >= len(parts):
            raise ValueError
        pos += 3 if parts[pos + 1].startswith("@") else 2
        if pos >= len(parts):
            raise ValueError
        if parts[pos] != "node_modules":
            if any(part.lower() == "node_modules" for part in parts[pos:]):
                raise ValueError
            return "/".join(parts[:pos])
        # Next iteration consumes a nested node_modules/<name> segment.


def byte_count(value: object, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= MAX_BYTES:
        raise ValueError
    return value


def check_reachability(inputs: dict) -> None:
    seen = {ENTRY}
    pending = [ENTRY]
    while pending:
        for edge in inputs[pending.pop()]["imports"]:
            target = edge["path"]
            if target not in seen:
                seen.add(target)
                pending.append(target)
    if seen != inputs.keys():
        raise ValueError


def observe_output(stream: BinaryIO, length: int) -> dict[str, str | int]:
    remaining = length
    digest = hashlib.sha256()
    while remaining:
        chunk = stream.read(min(remaining, 65536))
        if not chunk:
            raise ValueError
        digest.update(chunk)
        remaining -= len(chunk)
    return {"bytes": length, "sha256": digest.hexdigest()}


def contributions(data: bytes, stream: BinaryIO | None = None) -> dict[str, object]:
    if len(data) > MAX_INPUT:
        raise ValueError
    meta = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(meta, dict) or set(meta) != {"inputs", "outputs"}:
        raise ValueError
    inputs, outputs = meta["inputs"], meta["outputs"]
    if (not isinstance(inputs, dict) or ENTRY not in inputs
            or not isinstance(outputs, dict) or set(outputs) != {JS, CSS}):
        raise ValueError
    records = index()
    owners = {}
    for path, item in inputs.items():
        owner = package_path(path)
        if owner and (owner not in records or not records[owner]["mapped"]):
            raise ValueError
        if not isinstance(item, dict) or not isinstance(item.get("imports"), list):
            raise ValueError
        byte_count(item.get("bytes"))
        for edge in item["imports"]:
            if (not isinstance(edge, dict) or not isinstance(edge.get("path"), str)
                    or not isinstance(edge.get("kind"), str) or not edge["kind"]
                    or edge.get("external", False) is not False or edge["path"] not in inputs):
                raise ValueError
        owners[path] = owner
    check_reachability(inputs)
    totals: dict[str, int] = {}
    for name, output in outputs.items():
        if (not isinstance(output, dict) or output.get("imports") != []
                or not isinstance(output.get("inputs"), dict) or not output["inputs"]):
            raise ValueError
        if name == JS and (output.get("entryPoint") != ENTRY or output.get("cssBundle") != CSS
                           or ENTRY not in output["inputs"]):
            raise ValueError
        length = byte_count(output.get("bytes"), 1)
        used = 0
        for path, item in output["inputs"].items():
            if path not in owners or not isinstance(item, dict) or set(item) != {"bytesInOutput"}:
                raise ValueError
            size = byte_count(item["bytesInOutput"])
            used += size
            owner = owners[path]
            if owner and size:
                totals[owner] = totals.get(owner, 0) + size
        if used > length:
            raise ValueError
    if not totals:
        raise ValueError
    result: dict[str, object] = {
        "metadata_sha256": hashlib.sha256(data).hexdigest(),
        "contributors": {key: {"bytes_in_output": totals[key], "archive": records[key]}
                         for key in sorted(totals)},
        "bundle_verified": False,
    }
    if stream is not None:
        observed = {}
        for name in (JS, CSS):
            # Independent framing prevents a short JS file consuming CSS bytes.
            length = outputs[name]["bytes"]
            if stream.read(8) != length.to_bytes(8, "big"):
                raise ValueError
            observed[name] = observe_output(stream, length)
        if stream.read(1):
            raise ValueError
        result["outputs"] = observed
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--patch", choices=REMOVE)
    mode.add_argument("--lock", action="store_true")
    mode.add_argument("--metafile", action="store_true")
    mode.add_argument("--outputs", action="store_true")
    mode.add_argument("--notice", metavar="LOCK_PATH")
    args = parser.parse_args()
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    if args.outputs:
        header = stream.read(8)
        length = int.from_bytes(header, "big")
        if len(header) != 8 or not 0 < length <= MAX_INPUT:
            raise ValueError
        data = stream.read(length)
        if len(data) != length:
            raise ValueError
    else:
        data = read_small(stream)
    if args.patch:
        return write_output(profile_patch(args.patch, data))
    if args.notice is not None:
        digest = hashlib.sha256(data).hexdigest()
        record = index().get(args.notice)
        if not record or digest not in record["notices"].values():
            raise ValueError
        result = {"package": args.notice, "notice_sha256": digest}
    else:
        result = compare_lock(data) if args.lock else contributions(data, stream if args.outputs else None)
    return write_inventory_json({"observation": result, "rights_verified": False,
                                 "execution_authorized": False, "attestation_verified": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada inválida ou fora do perfil Mol*.", 1))
