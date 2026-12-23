"""Compare package declarations and candidate notices. No license grant is inferred."""

import hashlib
import io
from pathlib import PurePosixPath
import re
import sys
import tarfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_openmm_inputs import checked
from scripts.f01_source_recovery import RECOVERY_SHA256, pinned
from scripts.f01_source_trust import TRUST_SHA256, metadata, values

RIGHTS_SHA256 = "5e9e6fe94c05dec0f1ba97d8a298aecb983a89eb060fe9a1701b25ab59bfeb59"
MAX_TEXT = 2 * 1024**2
MAX_EXPANDED = 768 * 1024**2
NOTICE = re.compile(r"(?:copying|licen[cs]es?|copyright|notice|artistic|legal|authors)(?:[._-].*)?", re.I)
HINT = re.compile(rb"licen[cs]e|copyright|redistribut|same terms|public domain", re.I)


def record(data: bytes) -> dict:
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def content(archive: tarfile.TarFile, entry: tarfile.TarInfo, limit: int) -> bytes:
    if not entry.isfile() or not 0 < entry.size <= limit:
        raise ValueError
    with archive.extractfile(entry) as file:
        data = file.read(limit + 1)
    if len(data) != entry.size:
        raise ValueError
    return data


def package(raw: bytes, key: str, expected_metadata: str) -> dict:
    fields = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
        for entry in archive:
            if entry.name in (".PKGINFO", ".BUILDINFO"):
                if entry.name in fields:
                    raise ValueError
                fields[entry.name] = content(archive, entry, MAX_TEXT)
    if set(fields) != {".PKGINFO", ".BUILDINFO"}:
        raise ValueError
    pkg = fields[".PKGINFO"]
    build = fields[".BUILDINFO"]
    row = metadata(pkg)
    if row["id"] != key or record(pkg)["sha256"] != expected_metadata or not row["licenses"]:
        raise ValueError
    for field in ("pkgname", "pkgver", "pkgbase", "arch"):
        if values(pkg, field) != values(build, "pkgarch" if field == "arch" else field):
            raise ValueError
    base, = values(build, "pkgbase")
    digest, = values(build, "pkgbuild_sha256sum")
    size, = values(pkg, "size")
    return {"licenses": row["licenses"], "source": base + "-" + row["version"] + ".src.tar.zst",
            "recipe": digest, "installed_bytes": int(size)}


def scan_texts(stream: BinaryIO, *, perl_module: bool = False) -> dict:
    notices = {}
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for number, entry in enumerate(archive):
            if number >= 100000 or entry.offset_data + entry.size > MAX_EXPANDED:
                raise ValueError
            path = PurePosixPath(entry.name)
            module = perl_module and path.suffix.lower() in (".pm", ".pod")
            if not entry.isfile() or not entry.size or len(path.parts) > (7 if module else 3):
                continue
            if NOTICE.fullmatch(path.name):
                kind = "attribution" if path.name.lower().startswith("authors") else "notice"
            elif path.name.lower().startswith("readme") or module:
                kind = "embedded"
            else:
                continue
            data = content(archive, entry, MAX_TEXT)
            if kind == "embedded" and not HINT.search(data):
                continue
            if entry.name in notices:
                raise ValueError
            notices[entry.name] = dict(record(data), kind=kind)
    return notices


def source(raw: bytes, recipe: str) -> dict:
    result = {}
    recipes = []
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|zst") as archive:
        for entry in archive:
            if (entry.name.startswith("filesystem/") and entry.isfile() and entry.size
                    and not entry.name.endswith(("PKGBUILD", ".SRCINFO"))):
                data = content(archive, entry, MAX_TEXT)
                if HINT.search(data):
                    result.setdefault("packaging", {})[entry.name] = dict(record(data), kind="embedded")
            if entry.name.endswith("/PKGBUILD"):
                recipes.append(record(content(archive, entry, MAX_TEXT))["sha256"])
            if entry.name.endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tgz")):
                if entry.name in result:
                    raise ValueError
                data = content(archive, entry, 96 * 1024**2)
                result[entry.name] = scan_texts(
                    io.BytesIO(data), perl_module=entry.name.startswith("perl-"),
                )
    if recipes != [recipe]:
        raise ValueError
    return result


def classify(row: dict, evidence: dict) -> str:
    if row["installed_bytes"] == 0:
        return "empty_payload"
    kinds = {item["kind"] for group in evidence["texts"].values() for item in group.values()}
    if "notice" in kinds or "supplement" in evidence:
        return "source_notice"
    if "embedded" in kinds:
        return "embedded_review"
    return "declaration_only"


def review_flags(row: dict) -> list[str]:
    labels = row["licenses"]
    flags = []
    if any(not label.startswith("spdx:") for label in labels):
        flags.append("legacy_label")
    if len(labels) > 1:
        flags.append("multiple_labels")
    if any("LicenseRef-" in label or " WITH " in label for label in labels):
        flags.append("specific_terms")
    if any("AGPL-" in label for label in labels):
        flags.append("agpl_review")
    if row["source"].startswith("perl-io-socket-ssl-"):
        flags.append("embedded_public_suffix_list")
    if row["source"].startswith("pacman-mirrors-"):
        flags.append("repository_license_differs")
    return flags


def verify(stream: BinaryIO) -> dict:
    doc = pinned("f01-builder-rights.json", RIGHTS_SHA256)
    payloads = pinned("f01-source-recovery.json", RECOVERY_SHA256)["payloads"]
    archives = pinned("f01-source-trust.json", TRUST_SHA256)["archives"]
    targets = {k for k, row in payloads.items() if not row["notices"]}
    if targets != doc["packages"].keys():
        raise ValueError
    recipes = {}
    counts = {}
    for key in sorted(targets):
        pin = archives[key]
        row = package(checked(stream, pin), key, pin["metadata_sha256"])
        name = row["source"]
        if name not in doc["sources"] or recipes.setdefault(name, row["recipe"]) != row["recipe"]:
            raise ValueError
        status = classify(row, doc["sources"][name])
        counts[status] = counts.get(status, 0) + 1
        if dict(row, evidence=status, review=review_flags(row)) != doc["packages"][key]:
            raise ValueError
    if recipes.keys() != doc["sources"].keys():
        raise ValueError
    for name, row in sorted(doc["sources"].items()):
        raw = checked(stream, row)
        checked(stream, row["signature"])
        if source(raw, recipes[name]) != row["texts"]:
            raise ValueError
        if "supplement" in row:
            checked(stream, row["supplement"])
    if stream.read(1):
        raise ValueError
    return {"packages": len(targets), "sources": len(recipes), "evidence": counts,
            "execution_authorized": False, "redistribution_authorized": False,
            "signatures_reverified": False}


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise ValueError
        exit_cli(write_inventory_json(verify(sys.stdin.buffer)))
    except (OSError, ValueError, tarfile.TarError, EOFError):
        exit_cli(report_error("Evidência de licenças ausente ou divergente.", 1))
