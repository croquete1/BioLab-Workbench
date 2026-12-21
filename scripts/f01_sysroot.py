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
from scripts.f01_toolchain import compare_members

INDEX_SHA256 = "b0c9cc3d778ac1ced8ac5859c1809345ec434c4caffc765c73a1de77e7bac91a"
ROOTS = ("libstdc++-13-dev", "libc6-dev", "zlib1g-dev")
DOC = "./usr/share/doc/"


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
                    or f"{target} (= {row['version']})" not in row["depends"].split(", ")):
                raise ValueError
        for field in ("depends", "pre"):
            for group in filter(None, row[field].split(",")):
                parts = group.partition("|")[0].split()
                dep = parts[0].partition(":")[0]
                if dep not in rows:
                    raise ValueError
                if len(parts) != 1:
                    if len(parts) != 3 or not parts[1].startswith("(") or not parts[2].endswith(")"):
                        raise ValueError
                    operator, required = parts[1][1:], parts[2][:-1]
                    actual = rows[dep]["version"]
                    if operator not in OPERATORS or (operator == "=" and required != actual):
                        raise ValueError
                    if versions:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("reference", "compare"))
    parser.add_argument("--check-versions", action="store_true", help="Require Linux dpkg comparisons")
    args = parser.parse_args()
    with (Path(__file__).resolve().parents[1] / "docs" / "f01-sysroot.json").open("rb") as stream:
        members = reference(stream, versions=args.check_versions)
    result: dict[str, object] = {
        "version_constraints_checked": args.check_versions,
        "execution_authorized": False, "signature_verified": False, "rights_verified": False,
        "isolation_verified": False, "compatibility_verified": False,
    }
    if args.mode == "reference":
        result["members"] = members
    else:
        result["compared_bytes"] = compare_members(sys.stdin.buffer, members)
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, OSError):
        exit_cli(report_error("Materiais Linux divergentes ou indisponíveis.", 1))
