"""Static build-tool inventory. No installation, signature validation or execution."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import read_small, unique_fields
from scripts.f01_materials import resolve

INDEX = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-npm-tools.json"
INDEX_SHA256 = "0f19f16de80621ec6fb0340566c833536f315969e3d19ebc7df781cd94c99cd9"
LOCKS = {
    "rxjs": "8374266c90a1cd40f77440767c36f445e627c0d5b7c622ab4211ed77ac9ad0e8",
    "fp-ts": "8d71954fa82bd3f98f105867da9c6d592254d4198ce9c7f569e7a871df8ca459",
}
ROOTS = {
    "rxjs": (
        "typescript", "tslib", "shx", "npm-run-all", "fs-extra", "klaw-sync",
        "@angular-devkit/build-optimizer", "lodash", "rollup", "rollup-plugin-alias",
        "rollup-plugin-inject", "rollup-plugin-node-resolve", "google-closure-compiler-js",
    ),
    "fp-ts": (
        "typescript", "rimraf", "ts-node", "glob", "prettier", "vitest",
        "@effect/language-service", "@types/node", "@types/glob",
    ),
}


def index() -> dict:
    with INDEX.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != INDEX_SHA256:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)


def closure(packages: dict, project: str) -> set[str]:
    roots = ["node_modules/" + name for name in ROOTS[project]]
    if project == "rxjs":
        # No explicit types filter in the base TypeScript configuration.
        roots.extend(k for k in packages if k.startswith("node_modules/@types/")
                     and k.count("node_modules/") == 1)
    seen: set[str] = set()
    while roots:
        path = roots.pop()
        if path in seen:
            continue
        if path not in packages:
            raise ValueError
        seen.add(path)
        item = packages[path]
        for group in ("dependencies", "optionalDependencies", "peerDependencies"):
            for name in item.get(group, {}):
                target = resolve(packages, path, name)
                if target:
                    roots.append(target)
                elif name not in item.get("optionalDependencies", {}) and not (
                        group == "peerDependencies"
                        and item.get("peerDependenciesMeta", {}).get(name, {}).get("optional") is True):
                    raise ValueError
    return seen


def archive_key(path: str, item: dict) -> str:
    return path.rsplit("node_modules/", 1)[-1] + "@" + item["version"]


def inspect_lock(project: str, data: bytes) -> dict[str, object]:
    if hashlib.sha256(data).hexdigest() != LOCKS.get(project):
        raise ValueError
    packages = json.loads(data, object_pairs_hook=unique_fields)["packages"]
    selected = closure(packages, project)
    archives = index()["archives"]
    legacy = {path for path, row in packages.items() if path and row["integrity"].startswith("sha1-")}
    if any(archive_key(path, packages[path]) not in archives for path in legacy):
        raise ValueError
    return {
        "selected": sorted(selected),
        "legacy_selected": sorted(legacy & selected),
        "legacy_outside": sorted(legacy - selected),
        "insecure_urls": sorted(k for k, v in packages.items() if k and not
                                v["resolved"].startswith("https://registry.npmjs.org/")),
        "install_scripts": sorted(k for k in selected if packages[k].get("hasInstallScript")),
    }


def compare_archive(key: str, data: bytes) -> dict[str, str]:
    row = index()["archives"].get(key)
    digest = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
    if not row or len(data) != row["bytes"] or digest != row["integrity"]:
        raise ValueError
    return {"archive": key, "integrity": digest}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--lock", choices=LOCKS)
    mode.add_argument("--archive", metavar="NAME@VERSION")
    args = parser.parse_args()
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise ValueError
    data = read_small(stream)
    result = inspect_lock(args.lock, data) if args.lock else compare_archive(args.archive, data)
    return write_inventory_json({"observation": result, "execution_authorized": False,
                                 "signatures_verified": False, "build_provenance_verified": False})


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, RecursionError, OSError):
        exit_cli(report_error("Entrada divergente do inventário de ferramentas.", 1))
