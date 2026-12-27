"""Static ESM comparison for two candidate Mol* profiles. Never load modules."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import digest_stream, frame_length, read_small, unique_fields
from scripts.f01_viewer import contributions, package_path

REPORT = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-esm.json"
SHA256 = "1005032c21271c0700f307b7ac926d2d21a848f6c2a473b06afca5b9bdd52c6c"
PROFILES = ("es2015", "default")
PREFIX = "node_modules/"
PACKAGES = frozenset(("rxjs", "fp-ts", "io-ts", "tslib"))
MAX_MODULE = 64 * 1024
SOURCE_SHA256 = "60a1918fde11a0900dec6f9004b27b4c9d3a550c489621222d0fb97ac6d1571b"


def profile(name: str) -> dict:
    with REPORT.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if name not in PROFILES or hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)[name]


def measure_files(stream: BinaryIO, paths: list[str], limit: int) -> tuple[dict[str, str], int]:
    total = 0
    hashes = {}
    for path in paths:
        expected = path.encode("ascii")
        if frame_length(stream, 1024) != len(expected) or stream.read(len(expected)) != expected:
            raise ValueError
        size = frame_length(stream, limit)
        digest, length = digest_stream(stream, size, framed=True)
        hashes[path] = digest
        total += length
    if stream.read(1):
        raise ValueError
    return hashes, total


def compare_modules(stream: BinaryIO, files: dict) -> int:
    hashes, total = measure_files(stream, sorted(files), MAX_MODULE)
    if any(digest != files[path]["sha256"] for path, digest in hashes.items()):
        raise ValueError
    return total


def source_paths(files: dict) -> dict[str, str]:
    # Both variants share the same source set. Normalize only the output keys.
    result = {}
    for path in files:
        key = path.replace("rxjs/dist/esm5/", "rxjs/dist/esm/")
        for prefix in ("rxjs/dist/esm/", "fp-ts/es6/"):
            if key.startswith(prefix):
                source = key.split("/")[0] + "/src/" + key[len(prefix):-3] + ".ts"
                if source in result:
                    raise ValueError
                result[source] = key
    return result


def compare_sources(stream: BinaryIO, paths: dict[str, str]) -> int:
    hashes, total = measure_files(stream, sorted(paths), 1_000_000)
    normalized = {paths[path]: digest for path, digest in hashes.items()}
    raw = json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode("ascii")
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError
    return total


def compare_graph(data: bytes, reference: dict) -> str:
    # Preserve the viewer checks on all other packages, CSS and outputs.
    observation = contributions(data)
    inputs = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)["inputs"]
    selected = set()
    for path in inputs:
        owner = package_path(path)
        if owner and owner.rsplit(PREFIX, 1)[-1] in PACKAGES:
            selected.add(path)
    files = reference["files"]
    if selected != {PREFIX + path for path in files}:
        raise ValueError
    roots = set()
    for path, item in inputs.items():
        edges = {edge["path"] for edge in item["imports"]}
        if path in selected:
            expected = files[path.removeprefix(PREFIX)]["imports"]
            if edges != {PREFIX + target for target in expected}:
                raise ValueError
        else:
            roots.update(edges & selected)
        if any(edge["kind"] != "import-statement" for edge in item["imports"]
               if edge["path"] in selected):
            raise ValueError
    if roots != {PREFIX + path for path in reference["roots"]}:
        raise ValueError
    return str(observation["metadata_sha256"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("mode", choices=("modules", "sources", "metafile"))
    args = parser.parse_args()
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    reference = profile(args.profile)
    result: dict[str, object] = {
        "profile": args.profile, "modules": len(reference["files"]),
        "execution_authorized": False, "build_provenance_verified": False,
        "bundle_verified": False,
    }
    if args.mode == "modules":
        result["compared_bytes"] = compare_modules(stream, reference["files"])
    elif args.mode == "sources":
        paths = source_paths(reference["files"])
        result["sources"] = len(paths)
        result["compared_bytes"] = compare_sources(stream, paths)
    else:
        result["metadata_sha256"] = compare_graph(read_small(stream), reference)
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada divergente do perfil ESM.", 1))
