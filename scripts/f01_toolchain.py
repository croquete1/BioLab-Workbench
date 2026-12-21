"""Offline observations for pinned native toolchain members, never execution."""

import argparse
import json
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import (
    SYSTEMS, digest_stream, fingerprint, frame_length, metadata_frame,
    native_reference, plan, read_small, recipe, tools_for, unique_fields,
)

CANDIDATES = ("rdkit", "openmm")


def reference(candidate: str, system: str) -> dict:
    doc = native_reference(candidate, system)
    active = tools_for(candidate, system)
    roles = {name.split("-")[0] for name in doc["archives"] if name in active}
    expected = {"cmake", "ninja", "cpython"}
    selection = doc["selection"]
    if candidate == "rdkit":
        expected.add("numpy")
    if roles != expected:
        raise ValueError
    roles.add("llvm")
    members = {k: v for k, v in doc["members"].items() if v[0] in roles}
    return {"plan_sha256": fingerprint(plan(candidate, system)), "selection": selection,
            "members": members}


def compare(stream: BinaryIO, ref: dict) -> int:
    header = json.loads(metadata_frame(stream).decode("utf-8"), object_pairs_hook=unique_fields)
    if header != {"plan_sha256": ref["plan_sha256"], "selection": ref["selection"]}:
        raise ValueError
    return compare_members(stream, {k: (size, digest) for k, (_, size, digest) in ref["members"].items()})


def compare_members(stream: BinaryIO, members: dict[str, tuple[int, str]]) -> int:
    total = 0
    for name, (size, digest) in sorted(members.items()):
        label = name.encode("utf-8")
        if frame_length(stream, len(label)) != len(label) or stream.read(len(label)) != label:
            raise ValueError
        if frame_length(stream, size) != size:
            raise ValueError
        if digest_stream(stream, size, framed=True) != (digest, size):
            raise ValueError
        total += size
    if stream.read(1):
        raise ValueError
    return total


def check_cache(data: bytes, candidate: str, system: str) -> int:
    """Compare declared cache values only. CMake can also use non-cache variables."""
    spec = recipe(candidate, system)
    command = spec["configure"]
    if not isinstance(command, list):
        raise ValueError
    expected = dict(arg[2:].split("=", 1) for arg in command if arg.startswith("-D"))
    expected.update(CMAKE_COMMAND=command[0], CMAKE_CTEST_COMMAND=spec["expected_ctest"],
                    CMAKE_GENERATOR="Ninja")
    seen = set()
    text = data.decode("utf-8").replace("\r\n", "\n")
    if "\x00" in text or "\r" in text:
        raise ValueError
    for line in text.split("\n"):
        if not line or line.startswith(("#", "//")):
            continue
        field, sep, value = line.partition("=")
        key, colon, kind = field.rpartition(":")
        if key.startswith('"') and key.endswith('"'):
            key = key[1:-1]
        if (not sep or not colon or not key or key.strip() != key or key in seen
                or kind not in {"BOOL", "STRING", "PATH", "FILEPATH", "INTERNAL", "UNINITIALIZED", "STATIC"}):
            raise ValueError
        seen.add(key)
        if key.startswith("CMAKE_PROJECT_") and key.endswith(("_INCLUDE", "_INCLUDE_BEFORE")):
            raise ValueError
        if key.startswith(("CMAKE_C_COMPILER_", "CMAKE_CXX_COMPILER_")):
            suffix = key.rsplit("_", 1)[1]
            if suffix in {"AR", "RANLIB"} and expected.get("CMAKE_" + suffix) != value:
                raise ValueError
        if key in expected and value != expected[key]:
            raise ValueError
        if key in {"_Python_EXECUTABLE", "_Python_LIBRARY_RELEASE", "_Python_INCLUDE_DIR",
                   "_Python_NumPy_INCLUDE_DIR"}:
            public = key[1:].removesuffix("_RELEASE")
            if expected.get(public) != value:
                raise ValueError
        if value and (key.startswith(("CMAKE_SYSROOT_", "CMAKE_FIND_ROOT_PATH_"))
                      or key in {"CMAKE_SYSROOT", "CMAKE_FIND_ROOT_PATH", "CMAKE_PREFIX_PATH",
                                 "CMAKE_PROGRAM_PATH", "CMAKE_INCLUDE_PATH", "CMAKE_LIBRARY_PATH",
                                 "CMAKE_VS_WINDOWS_TARGET_PLATFORM_VERSION", "CMAKE_WINDOWS_KITS_10_DIR",
                                 "CMAKE_C_COMPILER_EXTERNAL_TOOLCHAIN", "CMAKE_CXX_COMPILER_EXTERNAL_TOOLCHAIN",
                                 "CMAKE_C_LINKER_LAUNCHER", "CMAKE_CXX_LINKER_LAUNCHER"}):
            raise ValueError
        if key in {"CMAKE_TOOLCHAIN_FILE", "CMAKE_PROJECT_INCLUDE", "CMAKE_PROJECT_INCLUDE_BEFORE",
                   "CMAKE_PROJECT_TOP_LEVEL_INCLUDES", "CMAKE_C_COMPILER_LAUNCHER",
                   "CMAKE_CXX_COMPILER_LAUNCHER"} and value:
            raise ValueError
    if not expected.keys() <= seen:
        raise ValueError
    return len(expected)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate", choices=CANDIDATES)
    parser.add_argument("system", choices=SYSTEMS)
    parser.add_argument("mode", choices=("reference", "compare", "cache"))
    args = parser.parse_args()
    ref = reference(args.candidate, args.system)
    result: dict[str, object] = {
        "execution_authorized": False, "isolation_verified": False,
        "host_resolution_verified": False, "attestation_verified": False,
    }
    if args.mode == "reference":
        result["reference"] = ref
    else:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise ValueError
        result["plan_sha256"] = ref["plan_sha256"]
        if args.mode == "cache":
            result["cache_fields"] = check_cache(read_small(stream), args.candidate, args.system)
        else:
            result.update(compared_bytes=compare(stream, ref), members=len(ref["members"]))
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada divergente das ferramentas do plano.", 1))
