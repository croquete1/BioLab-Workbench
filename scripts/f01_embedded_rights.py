"""Documentary inventory of OpenMM CPU notices and excluded build archives."""

import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import EMBEDDED_SHA256, MAX_TOOL, SOURCES, digest_stream
from scripts.f01_builder_rights import RIGHTS_SHA256, pinned
from scripts.f01_openmm_inputs import checked
from scripts.f01_source_trust import TRUST_SHA256

FACTORY = "plugins/cpupme/src/CpuPmeKernelFactory.cpp"
HILBERT = b"Hilbert Curve implementation copyright 1998, Rice University"
REQUIRED = (
    FACTORY, "docs-source/licenses/LGPL.txt", "docs-source/licenses/GPL.txt",
    "docs-source/licenses/Licenses.txt", "libraries/pocketfft/include/pocketfft_hdronly.h",
    "platforms/reference/include/ReferencePME.h", "platforms/reference/src/SimTKReference/ReferencePME.cpp",
    "serialization/src/dtoa.cpp", "serialization/src/g_fmt.cpp",
    "libraries/asmjit/asmjit/LICENSE.md", "libraries/sfmt/LICENSE.txt",
)


def inventory() -> dict:
    doc = pinned("f01-embedded-rights.json", EMBEDDED_SHA256)
    source = SOURCES["openmm"]
    if doc["commit"] != source.commit or doc["tree"] != source.tree:
        raise ValueError
    files = doc["files"]
    if len(files) != 747 or not set(REQUIRED) <= files.keys():
        raise ValueError
    for path in REQUIRED:
        if files[path]["sha256"] != source.files.get(path):
            raise ValueError
    excluded = pinned("f01-builder-rights.json", RIGHTS_SHA256)["packages"]
    archives = pinned("f01-source-trust.json", TRUST_SHA256)["archives"]
    if len(excluded) != 106 or doc["excluded_archives"] != {k: archives[k]["sha256"] for k in excluded}:
        raise ValueError
    return doc


def inspect_headers(data: bytes) -> bool:
    header = data[:6500].lower()
    return b"gnu lesser general public license" in header


def verify(stream: BinaryIO, files: dict) -> dict:
    lesser = []
    for path, row in sorted(files.items()):
        data = checked(stream, row)
        if path in ("libraries/hilbert/src/hilbert.cpp", "docs-source/licenses/Licenses.txt"):
            if HILBERT not in data:
                raise ValueError
        if path.endswith((".cpp", ".h", ".hpp", ".c")) and inspect_headers(data):
            lesser.append(path)
        if path == FACTORY and not all(token in data[:6500] for token in (
            b"either version 3", b"any later version",
        )):
            raise ValueError
    if stream.read(1) or lesser != [FACTORY]:
        raise ValueError
    return {"files": len(files), "lgpl_headers": lesser, "final_linkage_verified": False,
            "hilbert_display_verified": False}


def check_archive(stream: BinaryIO, excluded: dict[str, str]) -> dict:
    digest, size = digest_stream(stream, MAX_TOOL)
    if digest in excluded.values():
        raise ValueError
    return {"bytes": size, "sha256": digest, "excluded_archive_match": False}


def main() -> int:
    if sys.argv[1:] not in ([], ["--check-archive"]):
        raise ValueError
    doc = inventory()
    if len(sys.argv) == 2:
        result = check_archive(sys.stdin.buffer, doc["excluded_archives"])
    else:
        result = verify(sys.stdin.buffer, doc["files"])
    return write_inventory_json({**result, "execution_authorized": False,
                                 "redistribution_authorized": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError):
        exit_cli(report_error("Material excluído ou evidência documental divergente.", 1))
