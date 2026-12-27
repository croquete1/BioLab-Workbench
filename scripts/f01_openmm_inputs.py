"""Offline Windows OpenMM input review. Does not run CMake or package code."""

import hashlib
import io
from pathlib import Path
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import fingerprint, native_reference, plan, recipe
from scripts.f01_platform import CLANG64_MEMBERS_SHA256, CLANG64_SHA256, pinned_document

DOCS = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data"
INPUTS_SHA256 = "68580c6aab47c573b01d49ea5e39043de2cc296072cf25c3969236fc02ef1ca2"
BASE_PLAN = "6c2860c7d96717014df14144f07a9360f82e1dbdca271d615b864c081fa46914"
TEST_REQUIREMENTS = (
    "BUILD_TESTING", "OPENMM_BUILD_REFERENCE_TESTS", "OPENMM_BUILD_CPU_LIB",
    "OPENMM_BUILD_CPU_TESTS", "OPENMM_BUILD_PME_PLUGIN",
)


def review_delta() -> dict[str, str]:
    if fingerprint(plan("openmm", "windows-x64")) != BASE_PLAN:
        raise ValueError
    args = recipe("openmm", "windows-x64")["configure"]
    flags = dict(arg[2:].split("=", 1) for arg in args if arg.startswith("-D"))
    return {key: "ON" for key in TEST_REQUIREMENTS if flags.get(key) != "ON"}


def tool_review(manifest_tool: dict) -> dict:
    selection = native_reference("openmm", "windows-x64")["selection"]
    with (DOCS / "f01-clang64-members.json").open("rb") as file:
        members = pinned_document(file, CLANG64_MEMBERS_SHA256)["members"]
    candidates = {
        "CMAKE_C_COMPILER": "clang.exe", "CMAKE_CXX_COMPILER": "clang++.exe",
        "CMAKE_AR": "llvm-ar.exe", "CMAKE_LINKER": "ld.lld.exe",
        "CMAKE_RC_COMPILER": "windres.exe",
    }
    if {key for key, path in selection.items() if path.startswith("llvm/")} != set(candidates) | {"CMAKE_MT"}:
        raise ValueError
    paths = {key: "clang64/bin/" + name for key, name in candidates.items()}
    if not set(paths.values()) <= members.keys():
        raise ValueError
    paths["CMAKE_MT"] = manifest_tool["path"]
    return {"candidates": paths, "imports_unverified": ["CMAKE_MT"],
            "external": sorted(set(selection) - set(candidates) - {"CMAKE_MT"})}


def checked(stream: BinaryIO, row: dict) -> bytes:
    data = stream.read(row["bytes"])
    if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError
    return data


def check_buildinfo(data: bytes, name: str, version: str, source: str, digest: str) -> None:
    fields = {}
    for line in data.decode("utf-8").splitlines():
        key, sep, value = line.partition(" = ")
        if key in {"pkgname", "pkgver", "pkgbase", "pkgbuild_sha256sum"}:
            if key in fields or not sep:
                raise ValueError
            fields[key] = value
    if fields != {
        "pkgname": "mingw-w64-clang-x86_64-" + name,
        "pkgver": version,
        "pkgbase": source.removesuffix("-" + version + ".src.tar.zst"),
        "pkgbuild_sha256sum": digest,
    } or not source.endswith("-" + version + ".src.tar.zst"):
        raise ValueError


def verify(stream: BinaryIO) -> dict:
    with (DOCS / "f01-openmm-inputs.json").open("rb") as file:
        doc = pinned_document(file, INPUTS_SHA256)
    with (DOCS / "f01-clang64.json").open("rb") as file:
        packages = pinned_document(file, CLANG64_SHA256)["packages"]
    sources = doc["sources"]
    binaries = doc["binaries"]
    if packages.keys() != binaries.keys() or {r["source"] for r in binaries.values()} != sources.keys():
        raise ValueError
    checked(stream, doc["manifest_tool"])
    for _, row in sorted(doc["openmm"].items()):
        checked(stream, row)
    for name, row in sorted(binaries.items()):
        source = row["source"]
        check_buildinfo(checked(stream, row), name, packages[name]["version"],
                        source, sources[source]["pkgbuild"])
    for name, row in sorted(sources.items()):
        raw = checked(stream, row)
        checked(stream, row["signature"])
        # Digest pins precede parsing. No extraction, shell or signature trust decision.
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
            hashes = []
            for entry in archive:
                if entry.name.endswith("/PKGBUILD"):
                    if not entry.isfile() or not 0 < entry.size <= 1024 * 1024:
                        raise ValueError
                    with archive.extractfile(entry) as content:
                        hashes.append(hashlib.sha256(content.read()).hexdigest())
            if hashes != [row["pkgbuild"]]:
                raise ValueError
    if stream.read(1):
        raise ValueError
    return {"sources": len(sources), "binaries": len(binaries), "openmm_files": len(doc["openmm"]),
            "tool_review": tool_review(doc["manifest_tool"]), "review_only_delta": review_delta(), "base_plan": BASE_PLAN,
            "execution_authorized": False, "redistribution_authorized": False,
            "build_verified": False, "signatures_reverified": False}


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise ValueError
        exit_cli(write_inventory_json(verify(sys.stdin.buffer)))
    except (ValueError, OSError, tarfile.TarError):
        exit_cli(report_error("Entradas OpenMM ausentes ou divergentes.", 1))
