"""Preparar contratos e conferir evidência offline. Nunca executar nem autorizar builds."""
import argparse
import hashlib
import json
import re
import sys
from typing import BinaryIO

from scripts import f01_batch as batch, f01_build_plan as build
from scripts import f01_openmm_delivery as native, f01_producer as producer
from scripts import f01_staging as staging
from scripts import f01_viewer_pair as viewer

MAX_COMPONENTS = 4096
MAX_DOCUMENTS_BYTES = 64 * 1024 * 1024
EVIDENCE = {
    "rdkit": ["wheel", "link-maps", "object-dependencies", "staging-delta"],
    "molstar": ["viewer-metafile-js-css"],
    "openmm": ["private-native-images-maps-dependencies"],
}


def contract(candidate: str, system: str, revision: str, origin: producer.Origin) -> dict:
    base = build.plan(candidate, system)
    if build.fingerprint(base) != batch.PLANS[candidate][batch.SYSTEMS.index(system.removesuffix("-x64"))]:
        raise ValueError("Plano divergente")
    if candidate == "openmm":
        profile, materials = native.proposal(system), native.materials(system)
    elif candidate == "molstar":
        profile, materials = viewer.profile(system), viewer.materials(system)
    else:
        profile, materials = base, build.required_materials(candidate, system)
    if len({item["uri"] for item in materials}) != len(materials):
        raise ValueError("Materiais ambíguos")
    return {
        "schema": "f01-preflight-v1", "candidate": candidate, "system": system,
        "base_plan_sha256": build.fingerprint(base), "profile": profile, "materials": materials,
        "requirements": base["requirements"], "pending": base["pending"],
        "frames": EVIDENCE[candidate] + ["sbom", "resource-inventory", "isolation-report"],
        "private_required": candidate == "openmm",
        "producer": producer.producer_profile(candidate, system, revision, origin, build.fingerprint(profile)),
        "execution_authorized": False,
    }


def inspect_graph(record: dict, expected: dict) -> set[str]:
    if (not isinstance(record, dict) or set(record) != {"contract_sha256", "root", "components"}
            or record["contract_sha256"] != build.fingerprint(expected)):
        raise ValueError("Contrato divergente")
    nodes = record["components"]
    if not isinstance(nodes, dict) or not 0 < len(nodes) <= MAX_COMPONENTS:
        raise ValueError("Inventário inválido")
    documents: set[str] = set()
    covered: set[str] = set()
    for key, node in nodes.items():
        if (not re.fullmatch("[0-9a-f]{64}", key) or not isinstance(node, dict)
                or set(node) != {"dependencies", "materials", "license", "notice", "rights"}):
            raise ValueError("Componente inválido")
        for field in ("dependencies", "materials"):
            items = node[field]
            if (not isinstance(items, list) or not all(isinstance(item, str) for item in items)
                    or len(items) != len(set(items))):
                raise ValueError("Lista ambígua")
        if not node["materials"] or key in node["dependencies"] or not set(node["dependencies"]) <= nodes.keys():
            raise ValueError("Origem ou dependência em falta")
        covered.update(node["materials"])
        for field in ("license", "notice", "rights"):
            digest = node[field]
            if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError("Documento em falta")
            documents.add(digest)
    root = record["root"]
    if not isinstance(root, str) or root not in nodes:
        raise ValueError("Raiz inválida")
    seen = set()
    pending = [root]
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            pending.extend(nodes[key]["dependencies"])
    if seen != nodes.keys() or covered != {item["uri"] for item in expected["materials"]}:
        raise ValueError("Componente desligado ou materiais divergentes")
    return documents


def frame_digest(stream: BinaryIO, name: str, expected: dict) -> str:
    key = expected["producer"]["plan_sha256"]
    if name == "private-native-images-maps-dependencies":
        measured, _ = native.delivery(stream, expected["system"], key)
        return measured["sha256"]
    if name == "staging-delta":
        data = build.metadata_frame(stream)
        staging.check_delta(data, expected["system"])
        return hashlib.sha256(data).hexdigest()
    length = build.frame_length(stream, build.MAX_ARTIFACT)
    if name == "viewer-metafile-js-css":
        measured = viewer.measure(stream, key)
        if measured["bytes"] != length:
            raise ValueError("Tamanho do viewer divergente")
        return measured["sha256"]
    return build.digest_stream(stream, length, framed=True)[0]


def inspect(stream: BinaryIO, expected: dict) -> dict:
    if expected["private_required"]:
        producer.Origin(**expected["producer"]["origin"]).require_separate_owner(producer.LOCAL)
    record = producer.decode(build.metadata_frame(stream))
    documents = inspect_graph(record, expected)
    hashes = {}
    for name in expected["frames"]:
        digest = frame_digest(stream, name, expected)
        if digest in hashes.values():
            raise ValueError("Bloco repetido")
        hashes[name] = digest
    if record["root"] != next(iter(hashes.values())):
        raise ValueError("Raiz diferente do artefacto")
    remaining = MAX_DOCUMENTS_BYTES
    for digest in sorted(documents):
        data = build.metadata_frame(stream)
        remaining -= len(data)
        if remaining < 0 or not data.strip() or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Documento divergente")
    if stream.read(1):
        raise ValueError("Dados adicionais")
    manifest = {"contract_sha256": record["contract_sha256"], "graph_sha256": build.fingerprint(record),
                "frames": hashes, "document_sha256": sorted(documents)}
    return {"manifest": manifest, "manifest_sha256": build.fingerprint(manifest),
            "documents": len(documents), "components": len(record["components"]),
            "rights_confirmed": False, "composition_verified": False, "producer_qualified": False,
            "attestation_verified": False, "execution_authorized": False, "redistribution_authorized": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate", choices=EVIDENCE)
    parser.add_argument("system", choices=build.SYSTEMS)
    parser.add_argument("revision")
    parser.add_argument("--origin", nargs=3, metavar=("REPO", "REPO_ID", "OWNER_ID"))
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    try:
        origin = producer.Origin(*args.origin) if args.origin else producer.LOCAL
        if args.origin:
            origin.require_separate_owner(producer.LOCAL)
        expected = contract(args.candidate, args.system, args.revision, origin)
        print(json.dumps(inspect(sys.stdin.buffer, expected) if args.inspect else expected, sort_keys=True))
    except (ValueError, RecursionError, OSError):
        parser.error("Evidência ou perfil F01 inválido")
