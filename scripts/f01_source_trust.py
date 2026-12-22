"""Offline cross-check of MSYS2 builder records. Does not execute package code."""

import hashlib
import io
import re
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_openmm_inputs import INPUTS_SHA256, checked
from scripts.f01_source_coverage import COVERAGE_SHA256, DOCS
from scripts.f01_platform import pinned_document
from scripts.f01_windows_providers import pinned_inputs

TRUST_SHA256 = "359db6a43418b7b504fcab65b6701f97683a190c2952c18d13be954e3888b50c"


def values(data: bytes, field: str) -> list[str]:
    prefix = field + " = "
    return [line[len(prefix):] for line in data.decode("utf-8").splitlines() if line.startswith(prefix)]


def metadata(raw: bytes) -> dict:
    name, = values(raw, "pkgname")
    version, = values(raw, "pkgver")
    arch, = values(raw, "arch")
    return {"id": f"{name}-{version}-{arch}", "name": name, "version": version,
            "provides": values(raw, "provides"), "depends": values(raw, "depend"),
            "licenses": values(raw, "license"), "conflicts": values(raw, "conflict")}


def numeric_order(version: str, expected: str) -> int:
    # Only compare the numeric forms observed here, never infer an order across epochs.
    upstream, release = version.rsplit("-", 1)
    target, _, revision = expected.partition("-")
    if upstream.rpartition("~")[0] != target.rpartition("~")[0]:
        raise ValueError
    parts = []
    for value in (upstream, target):
        if not re.fullmatch(r"(?:[0-9]+~)?[0-9]+(?:[.][0-9]+)*", value):
            raise ValueError
        parts.append(tuple(map(int, value.rpartition("~")[2].split("."))))
    if parts[0] == parts[1] and revision:
        if not release.isdecimal() or not revision.isdecimal():
            raise ValueError
        return int(release) - int(revision)
    return (parts[0] > parts[1]) - (parts[0] < parts[1])


def check_requirement(requirement: str, package: dict) -> None:
    # Only the two constraint forms used by this frozen graph are supported.
    if "=" not in requirement:
        return
    name, expected = requirement.split("=", 1)
    if package["name"] != name.removesuffix(">") or not expected:
        raise ValueError
    version = package["version"]
    upstream = version.rsplit("-", 1)[0]
    if not name.endswith(">"):
        if expected != (version if "-" in expected else upstream):
            raise ValueError
        return
    if numeric_order(version, expected) < 0:
        raise ValueError


def check_conflicts(installed: list[str], packages: dict) -> int:
    providers = {}
    for key in installed:
        row = packages[key]
        for alias in [row["name"], *row["provides"]]:
            providers.setdefault(alias.split("=")[0], set()).add(key)
    count = 0
    for key in installed:
        for declaration in packages[key]["conflicts"]:
            match = re.fullmatch(r"([^<>=]+)(?:(<=?)([^<>=]+))?", declaration)
            if not match:
                raise ValueError
            name, operator, limit = match.groups()
            count += 1
            for other in providers.get(name, set()) - {key}:
                candidate = packages[other]
                if not operator or candidate["name"] != name:
                    raise ValueError
                order = numeric_order(candidate["version"], limit)
                if order < 0 or (order == 0 and operator == "<="):
                    raise ValueError
    return count


def resolve(roots: list[str], installed: list[str], packages: dict) -> dict:
    # Preserve the individual builder's installed set, including older compiler releases.
    providers = {}
    missing = []
    for key in installed:
        if key not in packages:
            missing.append(key)
            continue
        row = packages[key]
        for alias in [row["name"], *row["provides"]]:
            providers.setdefault(alias.split("=")[0], set()).add(key)

    def lookup(name: str) -> str:
        matches = providers.get(name, set())
        if len(matches) != 1:
            raise ValueError
        return next(iter(matches))

    direct = {name: lookup(name) for name in roots}
    pending = list(direct.values())
    seen = set()
    unresolved = set()
    constrained = set()
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        for requirement in packages[key]["depends"]:
            name = requirement.split("=")[0].rstrip(">")
            if name != requirement:
                constrained.add(requirement)
            if len(providers.get(name, ())) != 1:
                unresolved.add(requirement)
            else:
                target = lookup(name)
                check_requirement(requirement, packages[target])
                pending.append(target)
    return {"direct": direct, "reachable_names_with_versions": len(seen),
            "unavailable_archives": sorted(missing), "unresolved": sorted(unresolved),
            "checked_constraints": sorted(constrained)}


def verify_signers(stream: BinaryIO, signatures: dict, coverage: dict) -> None:
    expected = {(name, path) for name, row in coverage.items()
                for path, item in row["sources"].items() if not item["checksum_declared"]}
    if {(k, r["signature"]) for k, r in signatures.items()} != expected:
        raise ValueError
    for name, row in sorted(signatures.items()):
        raw = checked(stream, row["metadata"])
        if hashlib.sha256(raw).hexdigest() != coverage[name]["metadata_sha256"]:
            raise ValueError
        if row["fingerprint"] not in values(raw.replace(b"\t", b""), "validpgpkeys"):
            raise ValueError


def check_imports(imports: dict[str, list[str]]) -> None:
    _, system = pinned_inputs()
    bundled = {"libllvm-23.dll": 33, "libc++.dll": 7}
    if set(imports) - set(system) != set(bundled):
        raise ValueError
    for name, symbols in imports.items():
        if not symbols or len(set(symbols)) != len(symbols):
            raise ValueError
        if name in bundled:
            if len(symbols) != bundled[name]:
                raise ValueError
        elif not set(symbols) <= set(system[name]):
            raise ValueError
    if sum(len(group) for name, group in imports.items() if name in system) != 39:
        raise ValueError


def verify(stream: BinaryIO) -> dict:
    with (DOCS / "f01-source-trust.json").open("rb") as source:
        doc = pinned_document(source, TRUST_SHA256)
    with (DOCS / "f01-source-coverage.json").open("rb") as source:
        coverage = pinned_document(source, COVERAGE_SHA256)
    with (DOCS / "f01-openmm-inputs.json").open("rb") as source:
        builders = pinned_document(source, INPUTS_SHA256)["binaries"]
    check_imports(doc["manifest_imports"])
    verify_signers(stream, doc["signatures"], coverage)
    packages = {}
    for key, row in sorted(doc["archives"].items()):
        raw = checked(stream, row)
        checked(stream, {"bytes": row["signature_bytes"], "sha256": row["signature_sha256"]})
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
            for entry in archive:
                if entry.name != ".PKGINFO":
                    continue
                if not entry.isfile() or not 0 < entry.size <= 1024**2:
                    raise ValueError
                with archive.extractfile(entry) as file:
                    data = file.read()
                if hashlib.sha256(data).hexdigest() != row["metadata_sha256"]:
                    raise ValueError
                packages[key] = metadata(data)
                break
            else:
                raise ValueError
        if packages[key]["id"] != key:
            raise ValueError
    direct = set()
    installed = set()
    for name, row in sorted(builders.items()):
        info = checked(stream, row)
        pkg = checked(stream, doc["owners"][name]["metadata"])
        roots = values(pkg, "makedepend") + values(pkg, "checkdepend")
        environment = values(info, "installed")
        result = resolve(roots, environment, packages)
        if result != doc["owners"][name]["resolution"]:
            raise ValueError
        installed.update(environment)
        direct.update(result["direct"].values())
    if stream.read(1) or not packages.keys() <= installed:
        raise ValueError
    return {"direct": len(direct), "installed": len(installed), "archives": len(packages),
            "missing": sorted(installed - packages.keys()), "signatures_reverified": False,
            "execution_authorized": False, "redistribution_authorized": False, "build_verified": False}


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise ValueError
        exit_cli(write_inventory_json(verify(sys.stdin.buffer)))
    except (OSError, ValueError, tarfile.TarError):
        exit_cli(report_error("Registos de construção ausentes ou divergentes.", 1))
