"""Conferir o lote F01 sem executar candidatos nem gerar autorizações."""
import argparse
import hashlib
from http.client import HTTPException
import json
import sys
from typing import BinaryIO
from urllib.error import HTTPError
from urllib.request import Request

from scripts import f01_artifact_smoke as smoke
from scripts import f01_build_plan as builds
from scripts import f01_materials as materials

# Ordem fixa Linux, Windows. Uma mudança exige rever o lote antes de o reutilizar.
SYSTEMS = ("linux", "windows")
PLANS = {
    "rdkit": (
        "c47bd99ff2b176128fb5736bf7b88a752bf0e49ec6d20caf304905aee27440c2",
        "4630eaace5751f855811a1d3740ac79cea55d72e3d7bac1f355af45869393858",
    ),
    "molstar": (
        "6cca2cb9ad8f00b0421538ceb184e947c26d26567c670e9ad987fbdbfb950e9e",
        "0dd0a95652de149170453330a4d29814d5d9ff148181b83802e9ba3b71e842be",
    ),
    "openmm": (
        "29a3657e5289664ae59697f8dee0359ee85f47b1526cdd84dbe8449c433ccfe5",
        "6c2860c7d96717014df14144f07a9360f82e1dbdca271d615b864c081fa46914",
    ),
}
SCOPES = (
    "f6d7482f50e1b4e9252ee3f5f9a75ba0f47b971b00cb4eb89f62a71524a83aad",
    "9cb56be9893a5f660518d518360e4fb4cf1bd5ca69edbd057a957dbef40a69d3",
)


def check_sources(stream: BinaryIO) -> dict:
    """Conferir inventários e ficheiros fixados, sem extrair a árvore."""
    plans = batch()["builds"]
    reports = {}
    for candidate in sorted(PLANS):
        source = builds.SOURCES[candidate]
        tree = builds.metadata_frame(stream)
        builds.check_material(source, "git-tree", tree)
        entries = {}
        for row in tree.removesuffix(b"\0").split(b"\0"):
            header, path = row.decode("utf-8").split("\t", 1)
            mode, kind, oid = header.split()
            if kind != "blob" or path in entries or mode not in {"100644", "100755", "120000"}:
                raise ValueError("entrada Git inesperada")
            entries[path] = (mode, oid)
        prefix = "wrappers/python/openmm/app/data/"
        resources = {}
        if candidate == "openmm":
            resources = {path.removeprefix(prefix): oid for path, (_, oid) in entries.items()
                         if path.startswith(prefix)}
            rows = materials.exclusion_rows()
            if (not resources or len(resources) != len(rows)
                    or resources != {row["path"]: row["git_blob"] for row in rows}):
                raise ValueError("exclusões OpenMM divergentes")
        excluded = set(resources.values())
        aliases = sorted(path for path, (_, oid) in entries.items()
                         if oid in excluded and not path.startswith(prefix))
        total = 0
        for path in sorted(source.files):
            mode, oid = entries.get(path, (None, None))
            if mode not in ("100644", "100755") or oid in excluded:
                raise ValueError("material não regular, ausente ou excluído")
            data = builds.metadata_frame(stream)
            builds.check_material(source, path, data)
            # SHA-1 identifica o objeto Git. O SHA-256 independente acima fixa os bytes.
            blob = hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False)
            if blob.hexdigest() != oid:
                raise ValueError("material divergente da árvore")
            total += len(data)
        reports[candidate] = {
            "commit": source.commit, "entries": len(entries), "files": len(source.files),
            "bytes": total, "excluded_aliases": aliases,
            "excluded_paths": len(resources), "excluded_blobs": len(excluded),
            "symlinks": sum(mode == "120000" for mode, _ in entries.values()),
            "plans": [item["sha256"] for item in plans if item["plan"]["candidate"] == candidate],
        }
    if stream.read(1):
        raise ValueError("bytes adicionais")
    return {"sources": reports, "execution": "NOT_RUN", "execution_authorized": False,
            "attestation_verified": False}


def registry_status(url: str) -> str:
    """Apenas disponibilidade HTTP. Nem um 200 autentica o produtor."""
    try:
        with smoke._open_without_redirects(Request(url), timeout=10) as response:
            if response.status == 200 and response.read(1):
                return "REVIEW_REQUIRED"
    except HTTPError as exc:
        exc.close()
        if exc.code == 404:
            return "HTTP_404"
    except (OSError, HTTPException, smoke.ArtifactError):
        pass
    return "UNKNOWN"


def batch(*, check_registries: bool = False) -> dict:
    if (builds.SOURCES.keys() != PLANS.keys() or set(smoke.RDKIT_WHEELS) != set(SYSTEMS)
            or set(builds.SYSTEMS) != {f"{system}-x64" for system in SYSTEMS}):
        raise ValueError("Cobertura do lote divergente")
    plans = []
    scopes = []
    urls = {"molstar": "https://registry.npmjs.org/-/npm/v1/attestations/molstar@5.14.0"}
    for index, system in enumerate(SYSTEMS):
        for candidate, pins in PLANS.items():
            document = builds.plan(candidate, f"{system}-x64")
            digest = builds.fingerprint(document)
            if digest != pins[index] or document["execution_authorized"] is not False:
                raise ValueError(f"Rever plano {candidate}/{system}")
            plans.append({"sha256": digest, "plan": document})
        scope = smoke.scope_document(system)
        digest = builds.fingerprint(scope)
        if digest != SCOPES[index] or scope["eligibility"]["smoke_enabled"] is not False:
            raise ValueError(f"Rever âmbito RDKit/{system}")
        scopes.append({"sha256": digest, "scope": scope})
        filename = scope["platforms"][system]["filename"]
        urls[f"rdkit-{system}"] = f"https://pypi.org/integrity/rdkit/2026.9.3/{filename}/provenance"

    return {
        "schema": "f01-review-batch-v1", "execution": "NOT_RUN",
        "builds": plans, "smoke_scopes": scopes,
        "registries": {
            key: {"url": url, "status": registry_status(url) if check_registries else "NOT_CHECKED"}
            for key, url in urls.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-registries", action="store_true")
    mode.add_argument("--check-sources", action="store_true")
    options = parser.parse_args()
    try:
        result = (check_sources(sys.stdin.buffer) if options.check_sources
                  else batch(check_registries=options.check_registries))
        print(json.dumps(result, sort_keys=True))
    except (ValueError, OSError):
        parser.error("Lote F01 inválido ou divergente dos materiais fixados")
