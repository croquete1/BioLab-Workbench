"""Check the frozen MSYS2 source payloads without executing the recipes."""

import hashlib
import io
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import digest_stream
from scripts.f01_clang64_coverage import COVERAGE_SHA256 as BINARY_COVERAGE_SHA256
from scripts.f01_openmm_inputs import DOCS, INPUTS_SHA256, checked
from scripts.f01_platform import pinned_document

GIT_SOURCE = "mingw-w64::git+https://git.code.sf.net/p/mingw-w64/mingw-w64#commit=38da246f8b5ba7bf4a8c7f01fca63febd2de53a1"
GIT_BYTES = 141035520
GIT_SHA256 = "d0ea6ec2d56a34e37f16274873926cea86c1159b1b910d33140f7b7bba2af661"
COVERAGE_SHA256 = "cac57fad4c5c8864097374c31799f839ddfe23b08e8b19205695524018638d31"


def match_sources(metadata: str, files: dict[str, str]) -> dict:
    entries = []
    sums = []
    for line in metadata.splitlines():
        key, _, value = line.strip().partition(" = ")
        if key == "source":
            entries.append(value)
        elif key == "sha256sums":
            sums.append(value)
        elif key.startswith(("source_", "sha256sums_")):
            raise ValueError
    if not entries or len(entries) != len(sums):
        raise ValueError
    matches = {}
    for entry, expected in zip(entries, sums, strict=True):
        if entry == GIT_SOURCE:
            name = "mingw-w64"
            actual = GIT_SHA256
        else:
            name = entry.rsplit("/", 1)[-1]
            actual = files.get(name)
        if not actual or name in matches:
            raise ValueError
        if expected == "SKIP":
            if not name.endswith((".sig", ".asc")):
                raise ValueError
        elif actual != expected:
            raise ValueError
        matches[name] = {"sha256": actual, "checksum_declared": expected != "SKIP"}
    return matches


def inspect_archive(raw: bytes, recipe_hash: str) -> dict:
    files = {}
    metadata = None
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
        for entry in archive:
            if entry.isdir():
                continue
            _, sep, name = entry.name.partition("/")
            if not sep or name in files or not entry.isfile() or not 0 < entry.size <= 200 * 1024**2:
                raise ValueError
            with archive.extractfile(entry) as content:
                if name == ".SRCINFO":
                    if entry.size > 65536:
                        raise ValueError
                    data = content.read()
                    metadata = data.decode("utf-8")
                    files[name] = hashlib.sha256(data).hexdigest()
                else:
                    files[name], _ = digest_stream(content, entry.size, framed=True)
    if not metadata or files.get("PKGBUILD") != recipe_hash:
        raise ValueError
    matched = match_sources(metadata, files)
    return {"sources": matched, "metadata_sha256": files[".SRCINFO"],
            "other_files": {k: v for k, v in files.items() if k not in matched and k not in (".SRCINFO", "PKGBUILD")}}


def check_install_sources(stream: BinaryIO, archive: dict) -> None:
    with (DOCS / "f01-clang64-coverage.json").open("rb") as source:
        binary = pinned_document(source, BINARY_COVERAGE_SHA256)
    clang = checked(stream, binary["packages"]["libxml2"]["excluded_install"])
    ucrt = archive["other_files"]["libxml2-UCRT64.install"]
    if not clang.startswith(b"MINGW_INSTALL=clang64\n"):
        raise ValueError
    if hashlib.sha256(clang.replace(b"clang64", b"ucrt64", 1)).hexdigest() != ucrt:
        raise ValueError


def coverage(stream: BinaryIO) -> dict:
    with (DOCS / "f01-openmm-inputs.json").open("rb") as source:
        rows = pinned_document(source, INPUTS_SHA256)["sources"]
    result = {}
    for name, row in sorted(rows.items()):
        result[name] = inspect_archive(checked(stream, row), row["pkgbuild"])
        if "mingw-w64" in result[name]["sources"]:
            digest, _ = digest_stream(stream, GIT_BYTES, framed=True)
            if digest != GIT_SHA256:
                raise ValueError
    check_install_sources(stream, result["mingw-w64-libxml2-2.15.4-3.src.tar.zst"])
    if stream.read(1):
        raise ValueError
    return result


def main() -> int:
    if len(sys.argv) != 1:
        raise ValueError
    with (DOCS / "f01-source-coverage.json").open("rb") as source:
        expected = pinned_document(source, COVERAGE_SHA256)
    if coverage(sys.stdin.buffer) != expected:
        raise ValueError
    return write_inventory_json({"archives": len(expected), "build_verified": False,
                                 "execution_authorized": False, "redistribution_authorized": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, tarfile.TarError):
        exit_cli(report_error("Fontes internas ausentes ou divergentes.", 1))
