"""Replay historical lockfile observations. Never authorize installation."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import read_small, unique_fields
from scripts.f01_npm_tools import LOCKS, archive_key, index, inspect_lock

REPORT = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-npm-history.json"
SHA256 = "c157367deeff0bcb7ec9ebc5b43b2c5d8b0c43f75b1c121a9dc19275fc57f265"
MAX_LOCK = 6_000_000


def observations() -> dict:
    with REPORT.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)


def matches(data: bytes, filename: str, rows: dict) -> list[str]:
    text = data.decode("utf-8")
    found = set()

    def consider(key: str, digest: str) -> None:
        if key in rows and rows[key]["integrity"] == digest:
            found.add(key)

    if filename == "package-lock.json":
        lock = json.loads(text, object_pairs_hook=unique_fields)
        if lock.get("lockfileVersion") == 1:
            pending = [lock["dependencies"]]
            while pending:
                for name, entry in pending.pop().items():
                    consider(name + "@" + entry["version"], entry.get("integrity", ""))
                    pending.append(entry.get("dependencies", {}))
        packages = lock.get("packages", {})
        for path, entry in packages.items():
            name = path.rsplit("node_modules/", 1)[-1]
            if path.startswith("node_modules/") and entry.get("name", name) == name:
                consider(name + "@" + entry.get("version", ""), entry.get("integrity", ""))
    elif filename == "yarn.lock":
        pattern = (r'^  version "([^"\n]+)"\n  resolved "https://registry\.(?:npmjs\.org|yarnpkg\.com)/'
                   r'([^/\n]+)/-/([^/"\n]+)\.tgz(?:#[0-9a-f]{40})?"\n  integrity (sha512-\S+)$')
        for version, name, stem, digest in re.findall(pattern, text, re.MULTILINE):
            if stem == name + "-" + version:
                consider(name + "@" + version, digest)
    elif filename == "pnpm-lock.yaml":
        pattern = (r"^  /?([a-z0-9._-]+)[@/]([0-9a-z.+-]+):\n"
                   r"    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}$")
        for name, version, digest in re.findall(pattern, text, re.MULTILINE):
            consider(name + "@" + version, digest)
    else:
        raise ValueError
    return sorted(found)


def replay(repo: str, data: bytes) -> dict[str, object]:
    record = observations().get(repo)
    if not record or hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError
    # The format readers only cover the exact pinned files.
    found = matches(data, record["path"], index()["archives"])
    if found != record["matches"]:
        raise ValueError
    return {"repo": repo, "commit": record["commit"], "matches": found}


def coverage(project: str, data: bytes) -> dict[str, list[str]]:
    selected = inspect_lock(project, data)["legacy_selected"]
    if not isinstance(selected, list):
        raise ValueError
    packages = json.loads(data, object_pairs_hook=unique_fields)["packages"]
    owners: dict[str, set[str]] = defaultdict(set)
    for repo, record in observations().items():
        for key in record["matches"]:
            owners[key].add(repo.split("/")[0].lower())
    keys = {archive_key(path, packages[path]) for path in selected}
    return {key: sorted(owners[key]) for key in sorted(keys)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--repo")
    mode.add_argument("--project", choices=LOCKS)
    args = parser.parse_args()
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    if args.project:
        result = coverage(args.project, read_small(stream))
    else:
        data = stream.read(MAX_LOCK + 1)
        if len(data) > MAX_LOCK:
            raise ValueError
        result = replay(args.repo, data)
    return write_inventory_json({"observation": result, "signatures_reverified": False,
                                 "build_provenance_verified": False, "execution_authorized": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada divergente do histórico npm.", 1))
