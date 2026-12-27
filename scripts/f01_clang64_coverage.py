"""Static coverage of the pinned CLANG64 archives. Never extract or install files."""

import hashlib
import io
from pathlib import Path
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import digest_stream, fingerprint
from scripts.f01_platform import CLANG64_MEMBERS_SHA256, CLANG64_SHA256, pinned_document

DOCS = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data"
COVERAGE_SHA256 = "f9a3490c8d93d73d6ee3ae86170bfd7bbf83712b187adc9c01566519a1d10db3"
LINK_INPUTS = frozenset("clang64/lib/" + name for name in (
    "crtbegin.o", "crtend.o", "dllcrt2.o", "libmingw32.a", "libmingwex.a",
    "libmsvcrt.a", "libc++.dll.a", "libc++abi.a", "libunwind.dll.a",
    "libomp.dll.a", "libwinpthread.dll.a", "libpthread.dll.a", "libuser32.a",
    "libadvapi32.a", "libshell32.a",
))


def notice(path: str) -> bool:
    return path.startswith("clang64/share/licenses/") or Path(path).stem.casefold() in {
        "license", "copying", "copyright", "notice",
    }


def scan(stream: BinaryIO, package: dict, occupied: set[str]) -> dict:
    raw = stream.read(package["bytes"])
    if len(raw) != package["bytes"] or hashlib.sha256(raw).hexdigest() != package["sha256"]:
        raise ValueError
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
        return scan_members(archive, occupied)


def scan_members(archive: tarfile.TarFile, occupied: set[str]) -> dict:
    files = {}
    total = 0
    for member in archive:
        if member.isdir():
            continue
        path = member.name
        total += member.size
        if not member.isfile() or total > 512 * 1024 * 1024 or path in files:
            raise ValueError
        if path.startswith("clang64/"):
            if path.casefold() in occupied:
                raise ValueError
            occupied.add(path.casefold())
        elif path not in {".BUILDINFO", ".MTREE", ".PKGINFO", ".INSTALL"}:
            raise ValueError
        with archive.extractfile(member) as content:
            if member.size:
                digest, size = digest_stream(content, member.size)
            else:
                digest, size = hashlib.sha256(b"").hexdigest(), 0
        if size != member.size:
            raise ValueError
        files[path] = {"sha256": digest, "bytes": size}
    return files


def import_groups(members: dict) -> dict[str, list[str]]:
    # Declared imports only. A shared DLL can occur in both groups.
    graph = {path.split("/")[-1].casefold(): row["imports"]
             for path, row in members.items() if path.startswith("clang64/bin/")}

    def reachable(roots: list[str]) -> list[str]:
        seen = set()
        pending = roots.copy()
        while pending:
            key = pending.pop()
            if key not in seen:
                seen.add(key)
                pending.extend(dep for dep in graph[key] if dep in graph)
        return sorted(seen)

    return {
        "tools": reachable([name for name in graph if name.endswith(".exe")]),
        "runtime_candidates": reachable([
            "libc++.dll", "libunwind.dll", "libomp.dll", "libwinpthread-1.dll",
        ]),
    }


def coverage(stream: BinaryIO) -> dict:
    with (DOCS / "f01-clang64.json").open("rb") as source:
        packages = pinned_document(source, CLANG64_SHA256)["packages"]
    with (DOCS / "f01-clang64-members.json").open("rb") as source:
        remaining = pinned_document(source, CLANG64_MEMBERS_SHA256)["members"]
    groups = import_groups(remaining)
    occupied = set()
    summary = {}
    additions = {}
    for name, package in sorted(packages.items()):
        files = scan(stream, package, occupied)
        payload = {key: value for key, value in files.items() if key.startswith("clang64/")}
        summary[name] = {
            "files": len(payload), "bytes": sum(row["bytes"] for row in payload.values()),
            "manifest_sha256": fingerprint(payload),
            "notices": sorted(key for key in payload if notice(key)),
            "excluded_install": files.get(".INSTALL"),
        }
        for path, row in payload.items():
            previous = remaining.pop(path, None)
            if previous is not None:
                if previous["package"] != name or any(previous[k] != v for k, v in row.items()):
                    raise ValueError
            elif path in LINK_INPUTS or notice(path):
                additions[path] = dict(row, package=name)
    if remaining or stream.read(1) or not LINK_INPUTS.issubset(additions):
        raise ValueError
    return {"imports": groups, "packages": summary, "additional": additions, "redistribution_authorized": False,
            "execution_authorized": False, "build_verified": False}


def main() -> int:
    if len(sys.argv) != 1:
        raise ValueError
    with (DOCS / "f01-clang64-coverage.json").open("rb") as source:
        expected = pinned_document(source, COVERAGE_SHA256)
    if coverage(sys.stdin.buffer) != expected:
        raise ValueError
    return write_inventory_json(expected)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, tarfile.TarError):
        exit_cli(report_error("Cobertura CLANG64 indisponível ou divergente.", 1))
