"""Offline provenance and direct dependencies. Never load a target library."""

import hashlib
from pathlib import PurePosixPath
import re
import struct
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_openmm_boundary import BOUNDARY_SHA256, PREFIX, blob, inventory, pinned
from scripts.f01_openmm_inputs import checked

CONTRIBUTIONS = "bbfa5de35a5b7f15cbae75d70372daeaa3149e237698d72c3b4d9f1509614b81"
INCLUDE = re.compile(rb'^[ \t]*#[ \t]*include[ \t]*[<"]([^">\r\n]+)[">]', re.M)
TARGETS = {"core": "OpenMM", "cpu": "OpenMMCPU", "pme": "OpenMMPME"}
MAX_IMAGE = 128 * 1024 * 1024


def history(stream: BinaryIO) -> set[str]:
    changes = pinned("f01-openmm-boundary.json", BOUNDARY_SHA256)["changes"]
    records = pinned("f01-openmm-contributions.json", CONTRIBUTIONS)
    if set(records) != set(list(changes)[1:]):
        raise ValueError
    modified = set()
    for commit, record in sorted(records.items()):
        if commit not in (record["head"], record["merge"]):
            raise ValueError
        edits = changes[commit]
        if not edits.keys() <= record["files"].keys():
            raise ValueError
        for path, row in sorted(record["files"].items()):
            data = checked(stream, row)
            if path in edits:
                if blob(data) != edits[path]:
                    raise ValueError
                modified.add(path)
    return modified


def consumers(files: dict[str, bytes], modified: set[str]) -> dict[str, list[str]]:
    headers = {PurePosixPath(p).name: p for p in files if p.startswith(PREFIX)}
    edges = {}
    for path, data in files.items():
        names = {name.replace(b"\\", b"/").split(b"/")[-1].decode("ascii")
                 for name in INCLUDE.findall(data) if name.isascii()}
        edges[path] = {headers[name] for name in headers.keys() & names}
    result = {p: [] for p in sorted(modified)}
    for path in sorted(files):
        if path.startswith(PREFIX):
            continue
        pending = edges[path].copy()
        seen = set()
        while pending:
            header = pending.pop()
            seen.add(header)
            pending.update(edges[header] - seen)
        for header in modified & seen:
            result[header].append(path)
    return result


def sources(stream: BinaryIO) -> dict:
    modified = history(stream)
    files = {path: checked(stream, row) for path, row in sorted(inventory()["files"].items())}
    if stream.read(1):
        raise ValueError
    uses = {}
    for path, data in files.items():
        if not path.startswith(PREFIX):
            names = sorted(set(re.findall(rb"\b(?:JAMA|TNT)::\w+", data)))
            if names:
                uses[path] = [name.decode("ascii") for name in names]
    return {"include_consumers": consumers(files, modified), "qualified_names": uses,
            "files": len(files)}


def offset(segments: list[tuple[int, int, int]], address: int, length: int) -> int:
    hits = [start + address - base for base, start, size in segments
            if base <= address and address + length <= base + size]
    if len(hits) != 1:
        raise ValueError
    return hits[0]


def name_at(data: bytes, pos: int, limit: int) -> str:
    end = data.index(b"\0", pos, min(limit, pos + 256))
    name = data[pos:end].decode("ascii")
    if not re.fullmatch(r"[a-zA-Z0-9_+.-]+", name):
        raise ValueError
    return name


def pe_layout(data: bytes) -> tuple[int, list[tuple[int, int, int]]]:
    pe, = struct.unpack_from("<I", data, 60)
    magic, machine, count, _, _, _, size, flags = struct.unpack_from("<4sHHIIIHH", data, pe)
    opt = pe + 24
    if (data[:2] != b"MZ" or magic != b"PE\0\0" or machine != 0x8664 or not flags & 0x2000
            or not 1 <= count <= 96 or size < 240 or data[opt:opt+2] != b"\x0b\x02"):
        raise ValueError
    directories, = struct.unpack_from("<I", data, opt + 108)
    if directories != 16 or any(data[opt+216:opt+224]):  # Delay imports require separate review.
        raise ValueError
    sections = []
    for i in range(count):
        base, length, start = struct.unpack_from("<III", data, opt + size + 40*i + 12)
        if start + length > len(data):
            raise ValueError
        sections.append((base, start, length))
    return opt, sections


def pe_metadata(data: bytes) -> tuple[list[str], str | None]:
    opt, sections = pe_layout(data)
    exports, size = struct.unpack_from("<II", data, opt + 112)
    library = None
    if exports or size:
        if not exports or size < 40:
            raise ValueError
        directory = offset(sections, exports, size)
        rva, = struct.unpack_from("<I", data, directory + 12)
        if not exports + 40 <= rva < exports + size:
            raise ValueError
        library = name_at(data, directory + rva - exports, directory + size)
    addr, length = struct.unpack_from("<II", data, opt + 120)
    if not 20 <= length <= 1048576:
        raise ValueError
    start = offset(sections, addr, length)
    result = []
    for pos in range(start, start + length - 19, 20):
        if not any(data[pos:pos+20]):
            return result, library
        rva, = struct.unpack_from("<I", data, pos + 12)
        index = offset(sections, rva, 1)
        name = name_at(data, index, len(data))
        offset(sections, rva, len(name) + 1)
        result.append(name)
        if len(result) > 1024:
            raise ValueError
    raise ValueError


def elf_layout(data: bytes, *, check_memory: bool = False
               ) -> tuple[list[tuple[int, int, int]], tuple[int, int]]:
    if data[:7] != b"\x7fELF\x02\x01\x01" or struct.unpack_from("<HH", data, 16) != (3, 62):
        raise ValueError
    table, = struct.unpack_from("<Q", data, 32)
    width, count = struct.unpack_from("<HH", data, 54)
    if width != 56 or not 1 <= count <= 256:
        raise ValueError
    segments = []
    dynamic = []
    for i in range(count):
        kind, _, start, base, _, length = struct.unpack_from("<IIQQQQ", data, table + i*width)
        if start + length > len(data) or kind == 3:  # PT_INTERP
            raise ValueError
        if kind == 1:
            if check_memory:
                memory, = struct.unpack_from("<Q", data, table + i*width + 40)
                if memory < length or base + memory > 1 << 64:
                    raise ValueError
            segments.append((base, start, length))
        if kind == 2:
            dynamic.append((start, length))
    (start, length), = dynamic
    return segments, (start, length)


def elf_metadata(data: bytes) -> tuple[list[str], str | None]:
    segments, (start, length) = elf_layout(data)
    if not 16 <= length <= 65536 or length % 16:
        raise ValueError
    needed = []
    strings = {}
    for pos in range(start, start + length, 16):
        tag, value = struct.unpack_from("<QQ", data, pos)
        if tag == 0:
            break
        if tag == 1:
            needed.append(value)
        if tag in (5, 10, 14):
            if tag in strings:
                raise ValueError
            strings[tag] = value
    else:
        raise ValueError
    if not {5, 10} <= strings.keys() or len(needed) > 1024:
        raise ValueError
    base = offset(segments, strings[5], strings[10])
    def read_string(index: int) -> str:
        if index >= strings[10]:
            raise ValueError
        return name_at(data, base + index, base + strings[10])

    return [read_string(index) for index in needed], read_string(strings[14]) if 14 in strings else None


def pe_imports(data: bytes) -> list[str]:
    return pe_metadata(data)[0]


def elf_imports(data: bytes) -> list[str]:
    return elf_metadata(data)[0]


def image(data: bytes, system: str, role: str) -> dict:
    if system not in ("windows-x64", "linux-x64") or role not in TARGETS:
        raise ValueError
    windows = system == "windows-x64"
    imports, library = pe_metadata(data) if windows else elf_metadata(data)
    expected = TARGETS[role] + ".dll" if windows else "lib" + TARGETS[role] + ".so"
    if not library or (library.lower() != expected.lower() if windows else library != expected):
        raise ValueError
    local = {name.lower() if windows else name for name in imports if "openmm" in name.lower()}
    core = "openmm.dll" if windows else "libOpenMM.so"
    if not imports or local != (set() if role == "core" else {core}):
        raise ValueError
    return {"identity_verified": False, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "system": system, "declared_role": role, "internal_name": library,
            "direct_dependencies": sorted(imports)}


def main() -> int:
    if len(sys.argv) == 1:
        result = sources(sys.stdin.buffer)
    elif len(sys.argv) == 4 and sys.argv[1] == "--image":
        data = sys.stdin.buffer.read(MAX_IMAGE + 1)
        if len(data) > MAX_IMAGE:
            raise ValueError
        result = image(data, sys.argv[2], sys.argv[3])
    else:
        raise ValueError
    return write_inventory_json({**result, "final_linkage_verified": False,
                                 "execution_authorized": False, "redistribution_authorized": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, struct.error, OverflowError):
        exit_cli(report_error("Composição divergente ou formato não suportado.", 1))
