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
    return {"schema": "openmm-link-evidence-v1", "system": system,
            "base_plan_sha256": build.fingerprint(base), "execution_authorized": False,
            "targets": [{"role": role, "target": target,
                         "link_option": "LINKER:" + flag + target + ".map"}
                        for role, target in TARGETS.items()],
            "frames": ["image", "link-map", "compiler-dependencies"],
            "required_objects": {k: list(v) for k, v in ANCHORS.items()}}


def materials(system: str) -> list[dict]:
    return [*build.required_materials("openmm", system),
            {"uri": "file:openmm-link-evidence-v1.json",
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
    windows = system == "windows-x64"
    header = (b"Address Publics by Value Rva+Base Lib:Object" if windows
              else b"VMA LMA Size Align Out In Symbol")
    required = {name.encode() for name in ANCHORS[role]}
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
            if name in required and (windows or not source.endswith(b")")):
                check(fields)
                missing.discard(name)
    if missing:
        raise ValueError
    return [entry.decode("utf-8") for entry in sorted(owners)]


def inspect_text(system: str, role: str, link_map: bytes, dependencies: bytes, binary: bytes) -> list[str]:
    if b"\0" in link_map or b"\0" in dependencies:
        raise ValueError
    owners = mapped_objects(system, role, link_map, binary)
    suffix = rb"\.obj" if system == "windows-x64" else rb"\.o"
    for name in ANCHORS[role]:
        token = rb"(?<![\w.-])" + name.encode() + rb"(?:\.cpp)?" + suffix + rb"(?![\w.-])"
        if not re.search(token, dependencies):
            raise ValueError
    if role != "pme" and any(b"cpupmekernelfactory" in data.lower()
                             for data in (link_map, dependencies)):
        raise ValueError
    names = {m.lower() for m in re.findall(
        rb"(?<![\w.-])(?:jama_(?:svd|cholesky|eig)|tnt_sparse_matrix_csr)\.h(?![\w.-])",
        dependencies, re.I)}
    if names & {b"jama_svd.h", b"tnt_sparse_matrix_csr.h"}:
        raise ValueError
    expected = {"core": set(HEADERS), "cpu": {HEADERS[0]}, "pme": set()}
    if names & {h.encode() for h in HEADERS} != {h.encode() for h in expected[role]}:
        raise ValueError
    return owners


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
        report["mapped_objects"] = inspect_text(system, role, link_map, deps, binary)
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
