"""Compare Windows platform observations offline without opening paths from input."""

import argparse
import hashlib
import json
import sys
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import frame_length, llvm_reference, unique_fields
from scripts.f01_toolchain import compare_members

CATALOG_BYTES = 17_954_732
CATALOG_SHA256 = "f0a50ea157222c29abd5ea6ff01bfc3c33b04e011c5e45ee2ca38ef0778e5643"
# The three catalog size fields differ from the hashed VSIX downloads.
VSIX_BYTES = {
    "852382a9aa73502b7849c1bcadfb603ba7175c4e8b60e6aba03c7de711d4ece5": 2_116_223,
    "f01f701a7bcd9587a340898c851424f6a52bb913a70c185ff0d5bf0288c5831a": 50_776_097,
    "f4ad3cee4ef18e9f36382399261de27be6910ab3467178d7e687377ec841306d": 26_607_271,
}
PACKAGES = {
    "Microsoft.VC.14.44.17.14.CRT.Headers.base": ("14.44.35220", 1),
    "Microsoft.VC.14.44.17.14.CRT.x64.Desktop.base": ("14.44.35226", 1),
    "Microsoft.VC.14.44.17.14.Tools.HostX64.TargetX64.base": ("14.44.35229", 1),
    "Win11SDK_10.0.26100": ("10.0.26100.15", 229),
}


def catalog(stream: BinaryIO, *, framed: bool = False) -> dict[str, tuple[int, str]]:
    raw = stream.read(CATALOG_BYTES if framed else CATALOG_BYTES + 1)
    if len(raw) != CATALOG_BYTES or hashlib.sha256(raw).hexdigest() != CATALOG_SHA256:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)
    result = {}
    seen = set()
    for package in doc["packages"]:
        name = package["id"]
        if name not in PACKAGES:
            continue
        if name in seen or (package["version"], len(package["payloads"])) != PACKAGES[name]:
            raise ValueError
        seen.add(name)
        for payload in package["payloads"]:
            label = name + "/" + payload["fileName"].replace("\\", "/")
            if label in result:
                raise ValueError
            digest = payload["sha256"].lower()
            result[label] = (VSIX_BYTES.get(digest, payload["size"]), digest)
    if seen != PACKAGES.keys():
        raise ValueError
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("catalog", "packages", "sample"))
    args = parser.parse_args()
    stream = sys.stdin.buffer
    result: dict[str, object] = {
        "mode": args.mode, "execution_authorized": False, "signature_verified": False,
        "provenance_verified": False, "rights_verified": False, "isolation_verified": False,
    }
    if args.mode == "sample":
        sample = llvm_reference("windows-x64")["sdk_observation"]
        members = {k: (v["bytes"], v["sha256"]) for k, v in sample.items()}
    else:
        if args.mode == "packages" and frame_length(stream, CATALOG_BYTES) != CATALOG_BYTES:
            raise ValueError
        members = catalog(stream, framed=args.mode == "packages")
    if args.mode == "catalog":
        result["expected_payloads"] = members
    else:
        result["compared_bytes"] = compare_members(stream, members)
    result["members"] = len(members)
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, OSError):
        exit_cli(report_error("Observação de plataforma divergente ou indisponível.", 1))
