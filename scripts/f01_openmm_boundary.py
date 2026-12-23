"""Replay pinned source comparisons without extracting or running upstream code."""

import hashlib
import io
from pathlib import PurePosixPath
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import BOUNDARY_SHA256, plan
from scripts.f01_embedded_rights import inventory
from scripts.f01_openmm_inputs import checked
from scripts.f01_source_recovery import pinned

PREFIX = "libraries/jama/include/"


def blob(data: bytes) -> str:
    # Git object identity only. All input streams are pinned separately by SHA-256.
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


def members(data: bytes, paths: set[str]) -> dict[str, bytes]:
    result = {}
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for item in archive:
            if item.name not in paths:
                continue
            if not item.isfile() or item.name in result or not 0 < item.size <= 1048576:
                raise ValueError
            source = archive.extractfile(item)
            if source is None:
                raise ValueError
            with source:
                result[item.name] = source.read()
    if result.keys() != paths:
        raise ValueError
    return result


def originals(stream: BinaryIO, packages: dict, paths: set[str]) -> dict[str, bytes]:
    result = {}
    for url in sorted(packages):
        package = packages[url]
        materials = {name: checked(stream, row)
                     for name, row in sorted(package["files"].items())}
        descriptor = next(data for name, data in materials.items() if name.endswith(".dsc"))
        for name, data in materials.items():
            if name.endswith(".dsc"):
                continue
            line = f" {hashlib.sha256(data).hexdigest()} {len(data)} {name}"
            if line.encode() not in descriptor.splitlines():
                raise ValueError
            if ".debian." in name:
                notice = members(data, {"debian/copyright"})["debian/copyright"]
                if hashlib.sha256(notice).hexdigest() != package["copyright_sha256"]:
                    raise ValueError
                continue
            library, version = name.split(".orig.")[0].split("_")
            folder = library.removeprefix("lib")
            prefix = f"{library}-{version}/src/{folder}/"
            wanted = {prefix + PurePosixPath(p).name for p in paths
                      if PurePosixPath(p).name.startswith(folder)}
            for path, content in members(data, wanted).items():
                result[PREFIX + PurePosixPath(path).name] = content
    return result


def compare(initial: dict, final: dict, changes: dict) -> list[str]:
    first, *rest = changes.values()
    if {k: blob(v) for k, v in initial.items()} != first:
        raise ValueError
    expected = first.copy()
    for change in rest:
        expected.update(change)
    if {k: blob(v) for k, v in final.items()} != expected or final.keys() != initial.keys():
        raise ValueError
    return sorted(k for k in initial if initial[k] != final[k])


def partition(system: str, paths: list[str]) -> dict:
    """Check a proposed three-library split, never a complete release manifest."""
    if system not in ("windows-x64", "linux-x64"):
        raise ValueError
    windows = system == "windows-x64"

    def library(name: str) -> str:
        return name + ".dll" if windows else "lib" + name + ".so"

    core = "lib/" + library("OpenMM")
    cpu = "lib/plugins/" + library("OpenMMCPU")
    pme = "lib/plugins/" + library("OpenMMPME")
    if len(paths) != 3 or set(paths) != {core, cpu, pme}:
        raise ValueError
    return {"core_cpu": [core, cpu], "separate_plugin": [pme]}


def check_recipe(options: list[str]) -> None:
    for key in ("BUILD_TESTING", "OPENMM_BUILD_CPU_TESTS", "OPENMM_BUILD_REFERENCE_TESTS",
                "OPENMM_BUILD_CPU_LIB", "OPENMM_BUILD_PME_PLUGIN",
                "OPENMM_BUILD_SHARED_LIB", "OPENMM_BUILD_STATIC_LIB"):
        value = "OFF" if key == "OPENMM_BUILD_STATIC_LIB" else "ON"
        if [arg for arg in options if arg.startswith("-D" + key + "=")
                or arg.startswith("-D" + key + ":")] != [f"-D{key}={value}"]:
            raise ValueError


def verify(stream: BinaryIO) -> dict:
    manifest = pinned("f01-openmm-boundary.json", BOUNDARY_SHA256)
    doc = inventory()
    paths = {p for p in doc["files"] if p.startswith(PREFIX)}
    if doc["commit"] != manifest["commit"] or len(paths) != 26:
        raise ValueError
    initial = originals(stream, manifest["debian"], paths)
    final = {p: checked(stream, doc["files"][p]) for p in sorted(paths)}
    changed = compare(initial, final, manifest["changes"])
    for path, row in sorted(manifest["cmake"].items()):
        if doc["files"].get(path, row) != row:
            raise ValueError
        checked(stream, row)
    for system in ("windows-x64", "linux-x64"):
        check_recipe(plan("openmm", system)["recipe"]["configure"])
    if stream.read(1):
        raise ValueError
    return {"imported": len(initial), "modified": changed, "identical": len(paths) - len(changed),
            "cmake_files": len(manifest["cmake"]), "final_linkage_verified": False,
            "execution_authorized": False, "redistribution_authorized": False}


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--partition":
            paths = sys.stdin.buffer.read(1025)
            if len(paths) > 1024:
                raise ValueError
            result = partition(sys.argv[2], paths.decode("ascii").splitlines())
            result.update(final_linkage_verified=False, execution_authorized=False,
                          redistribution_authorized=False)
        elif not sys.argv[1:]:
            result = verify(sys.stdin.buffer)
        else:
            raise ValueError
        exit_cli(write_inventory_json(result))
    except (OSError, ValueError, tarfile.TarError):
        exit_cli(report_error("Evidência de origem ou de construção divergente.", 1))
