"""Review a separate MSYS revision-2 scenario. Never change the recorded builds."""

from dataclasses import dataclass
import hashlib
import io
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_openmm_inputs import DOCS, INPUTS_SHA256, checked
from scripts.f01_platform import pinned_document
from scripts.f01_source_coverage import COVERAGE_SHA256, inspect_archive
from scripts.f01_source_trust import TRUST_SHA256, check_conflicts, metadata, resolve, values

RECOVERY_SHA256 = "058659ec1ebac5adb9312ff4624316604170ccfb82099885f5a59e7c72e6e940"
ALTERNATIVES = {
    "curl-8.24.0-1-x86_64": "curl-8.24.0-2-x86_64",
    "libcurl-8.24.0-1-x86_64": "libcurl-8.24.0-2-x86_64",
    "libpsl-0.23.3-1-x86_64": "libpsl-0.23.3-2-x86_64",
}


def pinned(name: str, digest: str) -> dict:
    with (DOCS / name).open("rb") as file:
        return pinned_document(file, digest)


def check_sources(files: dict[str, bytes]) -> None:
    for base, upstream, patches, algorithm in (
        ("curl-8.24.0", "curl-8.24.0.tar.xz", ["0001-wcurl-force-cygwin-curl.patch"], hashlib.sha256),
        ("libpsl-0.23.3", "libpsl-0.23.3.tar.gz",
         ["0.16.0-install-dafsa.patch", "0.16.1-make-dafsa-setlocale.patch"], hashlib.sha512),
    ):
        name = base.split("-")[0]
        original = files[name + ".old"]
        raw = files[base + "-2.src.tar.zst"]
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
            parts = {}
            for entry in archive:
                if entry.name in (name + "/" + upstream, name + "/PKGBUILD"):
                    if not entry.isfile() or not 0 < entry.size <= 16 * 1024**2:
                        raise ValueError
                    with archive.extractfile(entry) as content:
                        parts[entry.name] = content.read()
        for data in [parts[name + "/" + upstream], *(files[path] for path in patches)]:
            if algorithm(data).hexdigest().encode("ascii") not in original:
                raise ValueError
        digest = hashlib.sha256(parts[name + "/PKGBUILD"]).hexdigest()
        inspect_archive(raw, digest)
        for package in ([base, "lib" + base] if name == "curl" else [base]):
            record = files[package + "-2.newbuild"]
            if values(record, "pkgbuild_sha256sum") != [digest] or values(record, "pkgbase") != [name]:
                raise ValueError


def scenario(installed: list[str], missing: list[str]) -> list[str]:
    if not missing or set(installed).intersection(ALTERNATIVES) != set(missing):
        raise ValueError
    proposed = [ALTERNATIVES.get(item, item) for item in installed]
    if len(set(proposed)) != len(installed):
        raise ValueError
    return proposed


@dataclass(frozen=True)
class Payload:
    files: set[str]
    directories: set[str]
    notices: dict[str, str]
    install_script: bool


def read_payload(stream: BinaryIO, metadata_digest: str, mode: str = "r|zst") -> Payload:
    files = set()
    regular = set()
    targets = set()
    directories = set()
    notices = {}
    controls = set()
    with tarfile.open(fileobj=stream, mode=mode) as archive:
        for member in archive:
            path = member.name
            if any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in path.split("/")):
                raise ValueError
            if ":" in path or chr(92) in path:
                raise ValueError
            if member.isdir():
                directories.add(path.casefold())
                continue
            if path in {".BUILDINFO", ".INSTALL", ".MTREE", ".PKGINFO"}:
                if path in controls or not member.isfile():
                    raise ValueError
                controls.add(path)
                if path == ".PKGINFO":
                    if member.size > 1024**2:
                        raise ValueError
                    with archive.extractfile(member) as content:
                        if hashlib.sha256(content.read()).hexdigest() != metadata_digest:
                            raise ValueError
                continue
            if member.isfile():
                regular.add(path)
                leaf = path.rsplit("/", 1)[-1].casefold().split(".")[0]
                if "/share/licenses/" in path or leaf in {"license", "copying", "copyright", "notice"}:
                    with archive.extractfile(member) as content:
                        notices[path] = hashlib.file_digest(content, "sha256").hexdigest()
            elif member.islnk():
                targets.add(member.linkname)
            else:
                raise ValueError
            if path.casefold() in files:
                raise ValueError
            files.add(path.casefold())
    if ".PKGINFO" not in controls or not targets <= regular:
        raise ValueError
    return Payload(files, directories, notices, ".INSTALL" in controls)


def check_layout(proposed: list[str], paths: dict[str, Payload]) -> int:
    occupied = set()
    directories = set()
    for key in proposed:
        if not occupied.isdisjoint(paths[key].files):
            raise ValueError
        occupied.update(paths[key].files)
        directories.update(paths[key].directories)
    if not occupied.isdisjoint(directories):
        raise ValueError
    for path in occupied | directories:
        parent = path.rpartition("/")[0]
        while parent:
            if parent in occupied:
                raise ValueError
            parent = parent.rpartition("/")[0]
    return len(occupied)


def review(stream: BinaryIO, *, archives: bool = False) -> dict:
    pins = pinned("f01-source-recovery.json", RECOVERY_SHA256)
    trust = pinned("f01-source-trust.json", TRUST_SHA256)
    builders = pinned("f01-openmm-inputs.json", INPUTS_SHA256)["binaries"]
    sources = pinned("f01-source-coverage.json", COVERAGE_SHA256)
    zlib = sources["mingw-w64-zlib-1.4-3.src.tar.zst"]["sources"]["zlib-1.4.tar.xz"]
    if pins["zlib"]["sha256"] != zlib["sha256"] or checked(stream, pins["zlib"]) != checked(stream, pins["zlib"]):
        raise ValueError
    check_sources({name: checked(stream, row) for name, row in sorted(pins["source_files"].items())})
    packages = {}
    for key, size in sorted(pins["metadata_bytes"].items()):
        digest = trust["archives"][key]["metadata_sha256"]
        item = metadata(checked(stream, {"bytes": size, "sha256": digest}))
        if item["id"] != key:
            raise ValueError
        packages[key] = item
    paths = {}
    if archives:
        for key in sorted(packages):
            row = trust["archives"][key]
            paths[key] = read_payload(io.BytesIO(checked(stream, row)), row["metadata_sha256"])
        actual = {key: {"notices": payload.notices, "install_script": payload.install_script}
                  for key, payload in paths.items()}
        if actual != pins["payloads"]:
            raise ValueError
    results = {}
    environments = {}
    for owner, row in sorted(trust["owners"].items()):
        previous = row["resolution"]
        missing = previous["unavailable_archives"]
        if not missing:
            continue
        installed = values(checked(stream, builders[owner]), "installed")
        proposed = scenario(installed, missing)
        roots = list(previous["direct"])
        result = resolve(roots, proposed, packages)
        if result["direct"] != previous["direct"]:
            raise ValueError
        # Include the replaced tools even if they were merely present in the environment.
        roots.extend(packages[ALTERNATIVES[n]]["name"] for n in missing)
        expanded = resolve(roots, proposed, packages)
        if expanded["unavailable_archives"] or expanded["unresolved"]:
            raise ValueError
        results[owner] = expanded["reachable_names_with_versions"]
        complete = resolve([packages[k]["name"] for k in proposed], proposed, packages)
        if complete["unresolved"] or complete["reachable_names_with_versions"] != len(proposed):
            raise ValueError
        environments[owner] = {
            "packages": len(proposed), "conflicts_checked": check_conflicts(proposed, packages),
            "paths_checked": check_layout(proposed, paths) if archives else None,
        }
    if stream.read(1) or len(results) != 5:
        raise ValueError
    return {"notice_files": sum(len(p.notices) for p in paths.values()) if archives else None,
            "install_scripts": sum(p.install_script for p in paths.values()) if archives else None,
            "environments": environments, "alternative_reachable": results, "historical_missing": sorted(ALTERNATIVES),
            "signatures_reverified": False, "build_verified": False,
            "execution_authorized": False, "redistribution_authorized": False}


if __name__ == "__main__":
    try:
        if sys.argv[1:] not in ([], ["--archives"]):
            raise ValueError
        exit_cli(write_inventory_json(review(sys.stdin.buffer, archives=len(sys.argv) == 2)))
    except (OSError, ValueError, tarfile.TarError):
        exit_cli(report_error("Materiais de recuperação divergentes.", 1))
