"""Static Mol* archive observations. No installation, extraction or signature verification."""

import argparse
import base64
from dataclasses import dataclass
import hashlib
import json
import re
import sys

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import read_small, unique_fields
from scripts.f01_materials import MAX_NPM_BYTES, resolve
from scripts.f01_viewer import direct_inputs, index


@dataclass(frozen=True)
class Profile:
    platform: str
    inventory: str
    binary: str
    provenance: str

    @property
    def package(self) -> str:
        return "node_modules/@esbuild/" + self.platform + "-x64"


PROFILES = {
    "linux-x64": Profile(
        "linux",
        "dc010a48ee993d663d92c78b13fdd38806cbed699829256bdfc43e9fb77b1e25",
        "e1698a3d5c6c0798fee4fd3b5cc816651f460c63d390a7a26ea4beb0b1884100",
        "998446c8bc50ef27c1c10cc53b760ccc55ea8329a8829b54941c9470f049a6e8",
    ),
    "windows-x64": Profile(
        "win32",
        "f8a32be76b06debaab18388c41079d5b68f08be1f6a458e61286949ed9645ee4",
        "c7bee37877d0aa6a046e52783fa0a2cf1a9ce5579d68bb3083bda99d4bff18ef",
        "dd3beb3cc0da09aca06f9db772b658952717b26423777150e11658f287d7ef81",
    ),
}


def closure(packages: dict, profile: Profile) -> list[str]:
    # The full project's optional flags do not describe the reduced roots.
    native = packages.get(profile.package, {})
    if native.get("cpu") != ["x64"] or native.get("os") != [profile.platform]:
        raise ValueError
    seen: set[str] = set()
    pending = ["", profile.package]
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        for group in ("dependencies", "peerDependencies"):
            for name in packages[path].get(group, {}):
                target = resolve(packages, path, name)
                if not target:
                    raise ValueError
                pending.append(target)
    return sorted(seen - {""})


def inventory(data: bytes, profile: Profile) -> dict[str, object]:
    packages = direct_inputs(data)["package-lock.json"]["packages"]
    paths = closure(packages, profile)
    rows = index()
    if any(row["mapped"] and path not in paths for path, row in rows.items()):
        raise ValueError
    lines = []
    for path in paths:
        row = rows[path]
        if (row["integrity"] != packages[path]["integrity"]
                or (not row["notices"] and path != profile.package)):
            raise ValueError
        lines.append(f"{path} {row['integrity']} {row['bytes']}\n")
    if hashlib.sha256("".join(lines).encode("ascii")).hexdigest() != profile.inventory:
        raise ValueError
    return {"paths": paths, "inventory_sha256": profile.inventory,
            "archive_bytes": sum(rows[path]["bytes"] for path in paths)}


def provenance(data: bytes, profile: Profile) -> dict[str, str]:
    # Pin the complete decoded statement, not the mutable registry response.
    try:
        docs = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)["attestations"]
        if not isinstance(docs, list) or len(docs) != 2:
            raise ValueError
        matches = []
        for doc in docs:
            envelope = doc["bundle"]["dsseEnvelope"]
            payload = base64.b64decode(envelope["payload"], validate=True)
            if hashlib.sha256(payload).hexdigest() == profile.provenance:
                if envelope["payloadType"] != "application/vnd.in-toto+json":
                    raise ValueError
                matches.append(json.loads(payload, object_pairs_hook=unique_fields))
        if len(matches) != 1:
            raise ValueError
        statement = matches[0]
        sri = index()[profile.package]["integrity"]
        digest = base64.b64decode(sri.removeprefix("sha512-"), validate=True).hex()
        name = f"pkg:npm/%40esbuild/{profile.platform}-x64@0.28.2"
        if statement["subject"] != [{"name": name, "digest": {"sha512": digest}}]:
            raise ValueError
        return {"statement_sha256": profile.provenance, "subject": name}
    except (KeyError, TypeError) as error:
        raise ValueError from error


def check_bytes(data: bytes, profile: Profile, *, archive: bool) -> dict[str, str]:
    digest = hashlib.sha256(data).hexdigest()
    if archive:
        row = index()[profile.package]
        sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
        if len(data) != row["bytes"] or sri != row["integrity"]:
            raise ValueError
    elif digest != profile.binary:
        raise ValueError
    return {"archive_sha256" if archive else "binary_sha256": digest}


GO_PATHS = {
    "linux": "7330ecccdec38507e10a0d6b7fa3704362bfc50aeb3d7216db722de0f7eb0474",
    "win32": "2fbcd87af69fe3be462625c66e7999ee59e1067c387dded37210ae156da553ca",
}


def go_paths(data: bytes, profile: Profile) -> dict[str, object]:
    result = check_bytes(data, profile, archive=False)
    paths = sorted(set(re.findall(
        rb"(?<=\x00)(?:vendor/)?golang\.org/x/[a-zA-Z0-9_@./-]+\.go(?=\x00)", data,
    )))
    digest = hashlib.sha256(b"\n".join(paths) + b"\n").hexdigest()
    if not paths or digest != GO_PATHS[profile.platform]:
        raise ValueError
    return {**result, "paths_sha256": digest, "paths": [p.decode("ascii") for p in paths],
            "composition_verified": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("system", choices=PROFILES)
    parser.add_argument("mode", choices=("inventory", "provenance", "archive", "binary", "go-paths"))
    args = parser.parse_args()
    profile = PROFILES[args.system]
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    if args.mode == "inventory":
        result = inventory(read_small(stream), profile)
    elif args.mode == "provenance":
        result = provenance(read_small(stream), profile)
    else:
        limit = MAX_NPM_BYTES if args.mode == "archive" else 12 * 1024**2
        data = stream.read(limit + 1)
        if not data or len(data) > limit:
            raise ValueError
        if args.mode == "go-paths":
            result = go_paths(data, profile)
        else:
            result = check_bytes(data, profile, archive=args.mode == "archive")
    return write_inventory_json({"observation": result, "package": profile.package,
                                 "execution_authorized": False, "attestation_verified": False,
                                 "rights_verified": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada inválida ou divergente do perfil nativo.", 1))
