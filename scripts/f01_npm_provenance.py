"""Compare npm bytes with the reviewed snapshot. No trust or execution decisions."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import read_small, unique_fields
from scripts.f01_materials import MAX_NPM_BYTES
from scripts.f01_native import PROFILES, inventory
from scripts.f01_viewer import index

SNAPSHOT = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-npm-provenance.json"
SHA256 = "3c725123da94546c5b37af94980319a492f806f927496d68b75b22141aeb1e7f"


def snapshot() -> dict:
    with SNAPSHOT.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)


def coverage(lock: bytes) -> dict[str, object]:
    records = snapshot()
    paths = set()
    for profile in PROFILES.values():
        members = inventory(lock, profile)["paths"]
        if not isinstance(members, list):
            raise ValueError
        paths.update(members)
        if records[profile.package]["verified_source"]["payload_sha256"] != profile.provenance:
            raise ValueError
    if paths != records.keys():
        raise ValueError
    return {
        "archives": len(records),
        "registry_signatures": sum(len(row["signatures"]) for row in records.values()),
        "without_source_statement": sorted(k for k, v in records.items() if not v["provenance"]),
    }


def compare_archive(path: str, data: bytes) -> dict[str, str]:
    record = snapshot().get(path)
    if not record:
        raise ValueError
    row = index()[path]
    sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if (len(data) != row["bytes"] or sri != row["integrity"]
            or hashlib.sha256(data).hexdigest() != record["sha256"]):
        raise ValueError
    name = path.rsplit("node_modules/", 1)[-1]
    return {"path": path, "sha256": record["sha256"],
            "registry_message": f"{name}@{row['version']}:{sri}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--coverage", action="store_true")
    mode.add_argument("--archive", metavar="LOCK_PATH")
    args = parser.parse_args()
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    if args.coverage:
        result = coverage(read_small(stream))
    else:
        result = compare_archive(args.archive, stream.read(MAX_NPM_BYTES + 1))
    return write_inventory_json({"observation": result, "signatures_reverified": False,
                                 "rights_verified": False, "execution_authorized": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada divergente do inventário npm.", 1))
