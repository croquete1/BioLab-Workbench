"""Offline checks for a proposed OpenMM binary + map delivery, never a build runner."""

from collections.abc import Callable
import hashlib
import io
import json
import re
import struct
import sys
from typing import BinaryIO

from scripts import f01_build_plan as build
from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_openmm_boundary import PREFIX, inventory
from scripts.f01_openmm_composition import MAX_IMAGE, TARGETS, elf_layout, image, offset, pe_layout
from scripts.f01_openmm_inputs import checked

COPYRIGHT = {"bytes": 30915,
             "sha256": "7cae559f4e0537313e94b5e3917f3f599062119cca72d3c9c5a24c143de36d92"}
ANCHORS = {"core": ("ReferenceConstantPotential", "ReferenceRMSDForce"),
           "cpu": ("CpuConstantPotentialForce",), "pme": ("CpuPmeKernelFactory",)}
HEADERS = ("jama_cholesky.h", "jama_eig.h")
REFERENCE = "platforms/reference/src/SimTKReference/"
SOURCES = {
    "ReferenceConstantPotential": (REFERENCE + "ReferenceConstantPotential.cpp", HEADERS[0]),
    "ReferenceRMSDForce": (REFERENCE + "ReferenceRMSDForce.cpp", HEADERS[1]),
    "ReferenceOrientationRestraintForce": (REFERENCE + "ReferenceOrientationRestraintForce.cpp", HEADERS[1]),
    "CpuConstantPotentialForce": ("platforms/cpu/src/CpuConstantPotentialForce.cpp", HEADERS[0]),
    "CpuPmeKernelFactory": ("plugins/cpupme/src/CpuPmeKernelFactory.cpp", None),
}
MAX_MAP = 32 * 1024 * 1024


def debian(stream: BinaryIO) -> dict:
    checked(stream, COPYRIGHT)
    files = inventory()["files"]
    for name in HEADERS:
        checked(stream, files[PREFIX + name])
    if stream.read(1):
        raise ValueError
    return {"debian_revision": "1ca606c334e0bcc59bd19d6032cdde91b6a472f3",
            "matched_headers": list(HEADERS), "rights_confirmed": False}


def proposal(system: str) -> dict:
    base = build.plan("openmm", system)
    flag = "/MAP:" if system == "windows-x64" else "-Map="
    return {"schema": "openmm-link-evidence-v2", "system": system,
            "base_plan_sha256": build.fingerprint(base), "execution_authorized": False,
            "targets": [{"role": role, "target": target,
                         "link_option": "LINKER:" + flag + target + ".map"}
                        for role, target in TARGETS.items()],
            "frames": ["image", "link-map", "object-dependencies-jsonl"],
            "dependency_fields": ["owner", "source", "sha256", "headers"],
            "source_rules": {key: list(value) for key, value in SOURCES.items()},
            "required_objects": {k: list(v) for k, v in ANCHORS.items()}}


def materials(system: str) -> list[dict]:
    return [*build.required_materials("openmm", system),
            {"uri": "file:openmm-link-evidence-v2.json",
             "digest": {"sha256": build.fingerprint(proposal(system))}}]


def address_check(system: str, binary: bytes) -> Callable[[list[bytes]], None]:
    if system == "windows-x64":
        opt, sections = pe_layout(binary)
        base, = struct.unpack_from("<Q", binary, opt + 24)
        size, = struct.unpack_from("<H", binary, opt - 4)

        def check_symbol(fields: list[bytes]) -> None:
            number, delta = (int(value, 16) for value in fields[0].split(b":"))
            if not 1 <= number <= len(sections):
                raise ValueError
            rva, _, length = sections[number - 1]
            virtual, = struct.unpack_from("<I", binary, opt + size + 40*(number-1) + 8)
            address = rva + delta
            if delta >= min(length, virtual) or base + address != int(fields[2], 16):
                raise ValueError
            offset(sections, address, 1)

        return check_symbol

    segments, _ = elf_layout(binary, check_memory=True)

    def check_range(fields: list[bytes]) -> None:
        address, size = int(fields[0], 16), int(fields[2], 16)
        if address + size > 1 << 64:
            raise ValueError
        offset(segments, address, size)

    return check_range


def mapped_objects(system: str, role: str, data: bytes, binary: bytes) -> list[str]:
    """Require input contributions in ELF maps or symbol owners in COFF maps."""
    return link_objects(system, data, binary, anchors=ANCHORS[role])


def link_objects(system: str, data: bytes, binary: bytes, *, anchors: tuple[str, ...] | None = None) -> list[str]:
    """Without a target-specific anchor list, check every recognised contribution."""
    windows = system == "windows-x64"
    header = (b"Address Publics by Value Rva+Base Lib:Object" if windows
              else b"VMA LMA Size Align Out In Symbol")
    required = {name.encode() for name in anchors or ()}
    missing = required.copy()
    owners: set[bytes] = set()
    total = 0
    check = address_check(system, binary)
    started = False
    for line in io.BytesIO(data):
        if len(line) > 65536:
            raise ValueError
        if not started:
            started = b" ".join(line.split()) == header
            continue
        if windows:
            fields = line.split(None, 3)
            if (len(fields) != 4 or not re.fullmatch(rb"[\da-fA-F]{4}:[\da-fA-F]{8}", fields[0])
                    or fields[0].startswith(b"0000:") or not re.fullmatch(rb"[\da-fA-F]{16}", fields[2])):
                continue
            source = fields[3].strip()
            owner = source.rsplit(b":", 1)[-1]
            ext = b".obj"
        else:
            fields = line.split(None, 4)
            if (len(fields) != 5 or not all(re.fullmatch(rb"[\da-fA-F]{1,16}", v) for v in fields[:3])
                    or not int(fields[2], 16) or not re.fullmatch(rb"[1-9]\d{0,9}", fields[3])):
                continue
            path, sep, section = fields[4].strip().rpartition(b":(")
            if not sep or not section.startswith(b".") or not section.endswith(b")"):
                continue
            source = path
            # ELF LLD prints archive.a(member.o) for extracted archive members.
            if path.endswith(b")") and b"(" in path:
                path = path.rsplit(b"(", 1)[1][:-1]
            owner = path.rsplit(b"/", 1)[-1]
            ext = b".o"
        if owner.endswith(ext):
            if source not in owners:
                total += len(source)
                if len(owners) >= 16384 or total > 1048576:
                    raise ValueError
                owners.add(source)
            name = owner.removesuffix(ext).removesuffix(b".cpp")
            if anchors is None or (name in required and (windows or not source.endswith(b")"))):
                check(fields)
                missing.discard(name)
    if missing or not owners:
        raise ValueError
    return [entry.decode("utf-8") for entry in sorted(owners)]


def source_path(path: object) -> str:
    if (not isinstance(path, str) or not re.fullmatch(r"[a-zA-Z0-9_+./-]{1,1024}", path)
            or any(part in ("", ".", "..") for part in path.split("/"))):
        raise ValueError
    return path


# Source groups selected by the pinned shared x64 CMake configuration.
CORE_DIRS = frozenset({
    "src", "openmmapi/src", "olla/src", "serialization/src", "platforms/reference/src",
    "platforms/reference/src/SimTKReference", "libraries/quern/src", "libraries/lepton/src",
    "libraries/sfmt/src", "libraries/lbfgs/src", "libraries/hilbert/src", "libraries/csha1/src",
    "libraries/irrxml/src", "libraries/vecmath/src", "libraries/asmjit/asmjit/core",
    "libraries/asmjit/asmjit/arm", "libraries/asmjit/asmjit/x86",
})


def target_sources(files: dict, role: str) -> set[str]:
    if role == "core":
        return {p for p in files if p.endswith(".cpp") and p.rpartition("/")[0] in CORE_DIRS}
    prefix = {"cpu": "platforms/cpu/src/", "pme": "plugins/cpupme/src/"}[role]
    return {p for p in files if p.startswith(prefix) and p.endswith((".cpp", ".c"))}


def inspect_text(system: str, role: str, link_map: bytes, dependencies: bytes, binary: bytes) -> dict:
    if b"\0" in link_map or b"\0" in dependencies:
        raise ValueError
    owners = mapped_objects(system, role, link_map, binary)
    remaining = set(owners)
    files = inventory()["files"]
    candidates = target_sources(files, role)
    sources = {}
    external_headers = {}
    allowed = {"core": set(HEADERS), "cpu": {HEADERS[0]}, "pme": set()}
    if role != "pme" and b"cpupmekernelfactory" in link_map.lower():
        raise ValueError
    seen_headers = set()
    for line in io.BytesIO(dependencies):
        if len(line) > 1024 * 1024 or not remaining:
            raise ValueError
        row = json.loads(line.decode("utf-8"), object_pairs_hook=build.unique_fields)
        if not isinstance(row, dict) or set(row) != {"owner", "source", "sha256", "headers"}:
            raise ValueError
        owner = row["owner"]
        if not isinstance(owner, str) or owner not in remaining:
            raise ValueError
        remaining.remove(owner)
        source = source_path(row["source"])
        if source not in candidates or files[source]["sha256"] != row["sha256"]:
            raise ValueError
        sources[owner] = source
        name = owner.rstrip(")").replace("\\", "/").rsplit("(", 1)[-1].rsplit("/", 1)[-1].rsplit(":", 1)[-1]
        stem = name.removesuffix(".obj").removesuffix(".o")
        filename = source.rsplit("/", 1)[-1]
        if stem not in (filename, filename.rsplit(".", 1)[0]) or not filename.endswith((".cpp", ".c", ".cc")):
            raise ValueError
        headers = row["headers"]
        if not isinstance(headers, dict):
            raise ValueError
        for path, digest in headers.items():
            leaf = source_path(path).rsplit("/", 1)[-1].lower()
            if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
                raise ValueError
            if path in files and files[path]["sha256"] != digest:
                raise ValueError
            if path not in files:
                if external_headers.setdefault(path, digest) != digest or len(external_headers) > 16384:
                    raise ValueError
            if leaf in ("jama_svd.h", "tnt_sparse_matrix_csr.h"):
                raise ValueError
            if leaf in HEADERS and (leaf not in allowed[role] or path != PREFIX + leaf):
                raise ValueError
            if leaf in HEADERS:
                seen_headers.add(leaf)
            if role != "pme" and "cpupmekernelfactory" in path.lower():
                raise ValueError
        key = stem.removesuffix(".cpp")
        if key in SOURCES:
            expected, header = SOURCES[key]
            if source != expected or (header and PREFIX + header not in headers):
                raise ValueError
    if remaining or seen_headers != allowed[role]:
        raise ValueError
    return {"mapped_objects": owners, "object_sources": sources,
            "unobserved_sources": sorted(candidates.difference(sources.values())),
            "unindexed_headers": sorted(external_headers), "composition_verified": False}


def delivery(stream: BinaryIO, system: str, key: str) -> tuple[dict, dict]:
    total = build.frame_length(stream, build.MAX_ARTIFACT)
    remaining = total
    digest = hashlib.sha256()

    def frame(bound: int) -> bytes:
        nonlocal remaining
        length = build.frame_length(stream, min(bound, remaining - 8))
        data = stream.read(length)
        if len(data) != length:
            raise ValueError
        remaining -= length + 8
        digest.update(length.to_bytes(8, "big"))
        digest.update(data)
        return data

    reports = {}
    seen = set()
    for role in TARGETS:
        binary = frame(MAX_IMAGE)
        report = image(binary, system, role)
        link_map = frame(MAX_MAP)
        deps = frame(MAX_MAP)
        report.update(inspect_text(system, role, link_map, deps, binary))
        del binary
        report["map_sha256"] = hashlib.sha256(link_map).hexdigest()
        report["deps_sha256"] = hashlib.sha256(deps).hexdigest()
        for field in ("sha256", "map_sha256", "deps_sha256"):
            if report[field] in seen:
                raise ValueError
            seen.add(report[field])
        reports[role] = report
    if remaining:
        raise ValueError
    return {"plan_sha256": key, "sha256": digest.hexdigest(), "bytes": total}, reports


def verify(stream: BinaryIO, system: str) -> dict:
    key = build.fingerprint(proposal(system))
    statements = json.loads(build.metadata_frame(stream).decode(), object_pairs_hook=build.unique_fields)
    first, reports = delivery(stream, system, key)
    second, _ = delivery(stream, system, key)
    if stream.read(1):
        raise ValueError
    result = build.check_pair(statements, [first, second], key, materials(system))
    return {**result, "images": reports, "final_linkage_verified": False,
            "independent_producers_verified": False}


def main() -> int:
    if sys.argv[1:] == ["--debian"]:
        result = debian(sys.stdin.buffer)
    elif len(sys.argv) == 3 and sys.argv[1] == "--proposal":
        profile = proposal(sys.argv[2])
        result = {"proposal": profile, "plan_sha256": build.fingerprint(profile),
                  "materials": materials(sys.argv[2])}
    elif len(sys.argv) == 2:
        result = verify(sys.stdin.buffer, sys.argv[1])
    else:
        raise ValueError
    return write_inventory_json({**result, "execution_authorized": False,
                                 "redistribution_authorized": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, struct.error, OverflowError, RecursionError):
        exit_cli(report_error("Entrega ou evidência documental divergente.", 1))
