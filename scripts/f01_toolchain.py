"""Offline observations for pinned native toolchain members, never execution."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import (
    SYSTEMS, TOOLS, digest_stream, fingerprint, frame_length, metadata_frame,
    plan, read_small, tools_for, unique_fields,
)

INDEX = Path(__file__).resolve().parents[1] / "docs" / "f01-toolchain.json"
SHA256 = "c03e28179c876a090350440ec4922d0455a7b47dedc5b3995af2dcf7110dd609"
CANDIDATES = ("rdkit", "openmm")


def reference(candidate: str, system: str) -> dict:
    if candidate not in CANDIDATES or system not in SYSTEMS:
        raise ValueError
    with INDEX.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)[system]
    if any(TOOLS[system].get(name) != digest for name, digest in doc["archives"].items()):
        raise ValueError
    active = tools_for(candidate, system)
    roles = {name.split("-")[0] for name in doc["archives"] if name in active}
    expected = {"cmake", "ninja", "cpython"}
    selection = doc["selection"]
    if candidate == "rdkit":
        expected.add("numpy")
        selection["Python_EXECUTABLE"] = selection.pop("PYTHON_EXECUTABLE")
    else:
        selection = {k: v for k, v in selection.items() if not k.startswith("Python_")}
    if roles != expected:
        raise ValueError
    members = {k: v for k, v in doc["members"].items() if v[0] in roles}
    return {"plan_sha256": fingerprint(plan(candidate, system)), "selection": selection,
            "members": members}


def compare(stream: BinaryIO, ref: dict) -> int:
    header = json.loads(metadata_frame(stream).decode("utf-8"), object_pairs_hook=unique_fields)
    if header != {"plan_sha256": ref["plan_sha256"], "selection": ref["selection"]}:
        raise ValueError
    total = 0
    for path, (_, size, expected) in sorted(ref["members"].items()):
        encoded = path.encode("ascii")
        if frame_length(stream, 1024) != len(encoded) or stream.read(len(encoded)) != encoded:
            raise ValueError
        if frame_length(stream, size) != size:
            raise ValueError
        digest, length = digest_stream(stream, size, framed=True)
        if digest != expected:
            raise ValueError
        total += length
    if stream.read(1):
        raise ValueError
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate", choices=CANDIDATES)
    parser.add_argument("system", choices=SYSTEMS)
    parser.add_argument("mode", choices=("reference", "compare"))
    args = parser.parse_args()
    ref = reference(args.candidate, args.system)
    result: dict[str, object] = {
        "execution_authorized": False, "isolation_verified": False,
        "host_resolution_verified": False, "attestation_verified": False,
    }
    if args.mode == "reference":
        result["reference"] = ref
    else:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise ValueError
        result.update(compared_bytes=compare(stream, ref), members=len(ref["members"]),
                      plan_sha256=ref["plan_sha256"])
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada divergente das ferramentas do plano.", 1))
