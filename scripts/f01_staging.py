"""Compare reported RDKit staging deltas. No filesystem access or authorization."""

import argparse
import json
import re
import sys

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import SYSTEMS, fingerprint, plan, read_small, unique_fields
from scripts.f01_pins import staging_pins


def check_delta(data: bytes, system: str) -> dict[str, object]:
    record = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    key = fingerprint(plan("rdkit", system))
    if (not isinstance(record, dict) or set(record) != {"plan_sha256", "deltas"}
            or record["plan_sha256"] != key):
        raise ValueError
    deltas = record["deltas"]
    if not isinstance(deltas, list) or len(deltas) != 2 or deltas[0] != deltas[1]:
        raise ValueError
    pins = staging_pins(system)
    delta = deltas[0]
    if not isinstance(delta, dict) or set(delta) != set(pins):
        raise ValueError
    pending = []
    for path, (before, projected) in pins.items():
        row = delta[path]
        if (not isinstance(row, dict) or set(row) != {"before", "after", "mode"}
                or row["mode"] != "100644" or row["before"] != before
                or not isinstance(row["after"], str)
                or not re.fullmatch("[0-9a-f]{64}", row["after"])):
            raise ValueError
        if projected is None:
            pending.append(path)
        elif row["after"] != projected:
            raise ValueError
    # A matching pair of generated headers still needs an independent content review.
    return {"plan_sha256": key, "delta_sha256": fingerprint(delta),
            "reported_deltas_match": True, "pending_content_review": sorted(pending),
            "execution_authorized": False, "attestation_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("system", choices=SYSTEMS)
    args = parser.parse_args()
    try:
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise ValueError
        return write_inventory_json(check_delta(read_small(stream), args.system))
    except (ValueError, RecursionError, OSError):
        return report_error("Alterações incompatíveis com o plano RDKit.", 1)


if __name__ == "__main__":
    exit_cli(main())
