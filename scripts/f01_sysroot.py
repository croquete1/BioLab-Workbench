"""Compare the Ubuntu amd64 reference set without installing or mounting packages."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import read_small, unique_fields
from scripts.f01_toolchain import check_member_header, compare_members

INDEX_SHA256 = "b0c9cc3d778ac1ced8ac5859c1809345ec434c4caffc765c73a1de77e7bac91a"
ROOTS = ("libstdc++-13-dev", "libc6-dev", "zlib1g-dev")
DOC = "./usr/share/doc/"

# Each .changes also binds its .buildinfo. Keep this inventory separate from the sysroot.
BUILD_RECORDS = {
    "gcc-13_13.3.0-6ubuntu2~24.04.2_amd64.buildinfo": (
        53277, "104034655f141cefeec26e4b10905a746aece91efbe87c6f5f6bdb24e607fe1b"),
    "gcc-13_13.3.0-6ubuntu2~24.04.2_amd64.changes": (
        47528, "9cdca133899e1837423720af72dfd9c4782c55ed9ba725ff785435c8de1801e8"),
    "gcc-14_14.2.0-4ubuntu2~24.04.2_amd64.buildinfo": (
        77042, "2c0bb42dc4744d6f94cbc93672662605c1f0823531ad4eb98b233d2c866489c8"),
    "gcc-14_14.2.0-4ubuntu2~24.04.2_amd64.changes": (
        73497, "8a28b99dc5ad5cc630bedf7875de0b8aad12ad0ad1156d6482bdf0bfdfba8608"),
    "glibc_2.39-0ubuntu8.13_amd64.buildinfo": (
        17646, "09c3e19d4bdcb451c27e6e6798a70c77a63493326ce3aebf728bc62efdbbee48"),
    "glibc_2.39-0ubuntu8.13_amd64.changes": (
        11534, "60b7684b059cb2177139896db37c698eb87343de88d368280ccb29ce6ab1dea3"),
    "libxcrypt_4.4.36-4build1_amd64.buildinfo": (
        6589, "a473a6176b8d8f5804cd945f42ed5fba692ee32a722f16f66d5af5b87160104d"),
    "libxcrypt_4.4.36-4build1_amd64.changes": (
        2189, "b0c81154474bd3c5b5837b0c8f4cc1ff877b2eba0bbe88fa80ef9af542ca3b19"),
    "linux_6.8.0-155.155_amd64.buildinfo": (
        19407, "290d24dc20d3f74341376be52446a85b286528df6e1800765ab5efcd33fd48c0"),
    "linux_6.8.0-155.155_amd64.changes": (
        11837, "14f9bc05fe7cac27deb4b89a91756f8f1ab4d3f239358228bb32a2564ccceeac"),
    "rpcsvc-proto_1.4.2-0ubuntu7_amd64.buildinfo": (
        5950, "aec4feccad36ce31961d6c2c29179932e7fea83e27aaa81dfd5632c3e9394f3f"),
    "rpcsvc-proto_1.4.2-0ubuntu7_amd64.changes": (
        1540, "7ba2f945f3280ecc942e915e74d42f5a886ee94b972a348c43551470e45f031a"),
    "zlib_1.3.dfsg-3.1ubuntu2.3_amd64.buildinfo": (
        11074, "47fe3b13739affac5f7323f7d5f33e4aca0998d109667e1fe749ed96b2e8e3df"),
    "zlib_1.3.dfsg-3.1ubuntu2.3_amd64.changes": (
        6069, "5ef004e3c8063c7326576f470c1a04b02f1bf1fbfca2f081358f1784c6f9c118"),
}


OPERATORS = {"=": "eq", ">=": "ge", ">>": "gt", "<<": "lt"}


def check_version(actual: str, operator: str, required: str) -> None:
    if (sys.platform != "linux" or operator not in OPERATORS
            or not all(re.fullmatch(r"[0-9][0-9a-zA-Z.+:~-]*", v) for v in (actual, required))):
        raise ValueError
    try:
        subprocess.run(["/usr/bin/dpkg", "--compare-versions", actual, OPERATORS[operator], required],
                       check=True, timeout=3, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, env={"LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError from error


# Restricted to the syntax of the pinned amd64 index, not a Debian resolver.
DEPENDENCY = re.compile(
    r"([a-z0-9][a-z0-9+.-]+)(?: \((=|>=|>>|<<) ([0-9][0-9a-zA-Z.+:~-]*)\))?"
)


def selected_dependencies(field: str) -> list[tuple[str, str, str]]:
    if not field:
        return []
    selected = []
    for group in field.split(","):
        for index, option in enumerate(group.split("|")):
            match = DEPENDENCY.fullmatch(option.strip())
            if not match:
                raise ValueError
            if index == 0:
                selected.append(match.groups(""))
    return selected


def check_packages(rows: dict, *, versions: bool = False) -> None:
    # Only the first alternative of the pinned Depends fields was selected.
    todo = list(ROOTS)
    seen = set()
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        if name not in rows:
            raise ValueError
        seen.add(name)
        row = rows[name]
        if row["arch"] not in ("all", "amd64"):
            raise ValueError
        depends = selected_dependencies(row["depends"])
        notices = row["copyright"]
        direct = DOC + name + "/copyright"
        if notices.keys() == {direct}:
            digest = notices[direct]
            if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError
        else:
            # Only GCC packages share notices in this pinned Ubuntu inventory.
            alias = "alias:" + DOC + name
            target = notices.get(alias)
            if (notices.keys() != {alias} or target not in ("gcc-13-base", "gcc-14-base")
                    or target not in rows or rows[target]["version"] != row["version"]
                    or DOC + target + "/copyright" not in rows[target]["copyright"]
                    or (target, "=", row["version"]) not in depends):
                raise ValueError
        for dep, operator, required in depends + selected_dependencies(row["pre"]):
            if dep not in rows:
                raise ValueError
            actual = rows[dep]["version"]
            if operator == "=" and required != actual:
                raise ValueError
            if versions and operator:
                check_version(actual, operator, required)
            todo.append(dep)
    if seen != rows.keys():
        raise ValueError


def reference(stream: BinaryIO, *, versions: bool = False) -> dict[str, tuple[int, str]]:
    raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)
    rows = doc["packages"]
    check_packages(rows, versions=versions)
    members = {row["file"]: (row["size"], row["sha256"]) for row in rows.values()}
    for pocket, (release, size, index, length) in doc["indexes"].items():
        members[f"dists/{pocket}/InRelease"] = (size, release)
        members[f"dists/{pocket}/main/binary-amd64/Packages.xz"] = (length, index)
    return members


def record_checksums(raw: bytes) -> dict[str, tuple[int, str]]:
    lines = raw.decode("utf-8").splitlines()
    header = "Checksums-Sha256:"
    if lines.count(header) != 1:
        raise ValueError
    entries = {}
    for line in lines[lines.index(header) + 1:]:
        if not line.startswith(" "):
            break
        digest, size, name = line.split()
        if name in entries or not re.fullmatch("[0-9a-f]{64}", digest) or not re.fullmatch("[0-9]+", size):
            raise ValueError
        entries[name] = (int(size), digest)
    if not entries:
        raise ValueError
    return entries


def compare_records(stream: BinaryIO, members: dict[str, tuple[int, str]]) -> int:
    # The pinned pool directory identifies the source package, not the binary name.
    groups: dict[str, dict[str, tuple[int, str]]] = {}
    for path, identity in members.items():
        if path.startswith("pool/"):
            source, filename = path.rsplit("/", 2)[1:]
            groups.setdefault(source, {})[filename] = identity
    total = 0
    seen = set()
    for name, (size, digest) in sorted(BUILD_RECORDS.items()):
        check_member_header(stream, name, size)
        raw = stream.read(size)
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError
        source = name.partition("_")[0]
        stem, suffix = name.rsplit(".", 1)
        if source not in groups or (source, suffix) in seen:
            raise ValueError
        seen.add((source, suffix))
        expected = groups[source].copy()
        if suffix == "changes":
            info = stem + ".buildinfo"
            if info not in BUILD_RECORDS:
                raise ValueError
            expected[info] = BUILD_RECORDS[info]
        if not expected.items() <= record_checksums(raw).items():
            raise ValueError
        total += size
    if stream.read(1) or seen != {(s, ext) for s in groups for ext in ("buildinfo", "changes")}:
        raise ValueError
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("reference", "compare", "build-records"))
    parser.add_argument("--check-versions", action="store_true", help="Require Linux dpkg comparisons")
    args = parser.parse_args()
    with (Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-sysroot.json").open("rb") as stream:
        members = reference(stream, versions=args.check_versions)
    result: dict[str, object] = {
        "version_constraints_checked": args.check_versions,
        "execution_authorized": False, "signature_verified": False, "rights_verified": False,
        "isolation_verified": False, "compatibility_verified": False,
    }
    if args.mode == "build-records":
        result["compared_bytes"] = compare_records(sys.stdin.buffer, members)
        result["records"] = len(BUILD_RECORDS)
        result["attestation_verified"] = False
    elif args.mode == "reference":
        result["members"] = members
    else:
        result["compared_bytes"] = compare_members(sys.stdin.buffer, members)
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, OSError):
        exit_cli(report_error("Materiais Linux divergentes ou indisponíveis.", 1))
