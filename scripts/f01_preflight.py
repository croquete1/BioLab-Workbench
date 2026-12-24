"""Preparar contratos e conferir evidência offline. Nunca executar nem autorizar builds."""
import argparse
from contextlib import ExitStack
import hashlib
import io
import json
import re
import sys
import zipfile
from typing import BinaryIO

from scripts import f01_batch as batch, f01_build_plan as build
from scripts import f01_openmm_delivery as native, f01_producer as producer
from scripts import f01_sigstore as sigstore
from scripts import f01_staging as staging
from scripts import f01_artifact_smoke as smoke
from scripts.f01_openmm_composition import elf_metadata, pe_metadata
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
        "schema": "f01-preflight-v3", "candidate": candidate, "system": system,
        "base_plan_sha256": build.fingerprint(base), "profile": profile, "materials": materials,
        "requirements": base["requirements"], "pending": base["pending"],
        "frames": EVIDENCE[candidate] + ["sbom", "resource-inventory", "isolation-report"],
        "private_required": candidate == "openmm",
        "producer": producer.producer_profile(candidate, system, revision, origin, build.fingerprint(profile)),
        "execution_authorized": False,
    }


def own_inventory(expected: dict, snapshot: dict) -> dict:
    """Compare GitHub exports without trusting them as attestations."""
    try:
        repo, branch, tree = (snapshot[k] for k in ("repository", "branch", "tree"))
        profile = expected["producer"]
        if (profile["origin"] != vars(producer.LOCAL)
                or repo["full_name"] != producer.LOCAL.repository
                or str(repo["id"]) != producer.LOCAL.repository_id
                or str(repo["owner"]["id"]) != producer.LOCAL.owner_id
                or repo["default_branch"] != "main" or branch["name"] != "main"
                or branch["protected"] is not True or branch["commit"]["sha"] != profile["revision"]
                or tree["sha"] != branch["commit"]["commit"]["tree"]["sha"]
                or tree["truncated"] is not False or not isinstance(tree["tree"], list)):
            raise ValueError
        path = ".github/workflows/" + profile["workflow"]
        entries = [item for item in tree["tree"] if item["path"] == path]
        if entries and (len(entries) != 1 or entries[0]["type"] != "blob"
                        or entries[0]["mode"] not in ("100644", "100755")
                        or not re.fullmatch("[0-9a-f]{40}", entries[0]["sha"])):
            raise ValueError
        return {"contract_sha256": build.fingerprint(expected), "path": path,
                "workflow_blob": entries[0]["sha"] if entries else None,
                "separate_owner_required": expected["private_required"],
                "producer_qualified": False, "execution_authorized": False}
    except (KeyError, TypeError) as exc:
        raise ValueError("Incomplete inventory") from exc


def rights_record(record: dict, key: str) -> dict:
    node = record["components"][key]
    return {"schema": "f01-rights-v1", "contract_sha256": record["contract_sha256"],
            "root": record["root"], "component": key, "scope": "private-review-only",
            "dependencies": sorted(node["dependencies"]), "materials": sorted(node["materials"]),
            "license": node["license"], "notice": node["notice"], "evidence": node["rights"]}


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
    sources = {node[field] for node in nodes.values() for field in ("license", "notice")}
    if any(node["rights"] in sources for node in nodes.values()):
        raise ValueError("A avaliação de direitos requer evidência separada")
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
    for key in nodes:
        documents.add(build.fingerprint(rights_record(record, key)))
    return documents


def wheel_inventory(data: bytes, system: str) -> dict:
    spec = smoke.RDKIT_WHEELS[system.removesuffix("-x64")]
    if not 0 < len(data) <= smoke.MAX_ARCHIVE_BYTES:
        raise ValueError("Tamanho de wheel inválido")
    source = io.BytesIO(data)
    smoke.inspect_wheel_structure(source, len(data), spec)
    images = {}
    with zipfile.ZipFile(source) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            with archive.open(info) as member:
                magic = member.read(4)
                if not magic.startswith((b"MZ", b"\x7fELF")):
                    if re.search(r"\.(dll|pyd|so)(\.\d+)*$", info.filename, re.I):
                        raise ValueError("Imagem nativa inválida")
                    continue
                binary = magic + member.read()
            imports, _ = (pe_metadata if spec.platform == "windows" else elf_metadata)(binary)
            images[info.filename] = {"sha256": hashlib.sha256(binary).hexdigest(),
                                     "imports": sorted(imports)}
    if not images:
        raise ValueError("Sem imagens nativas")
    return images


def rdkit_frames(stream: BinaryIO, expected: dict, record: dict) -> tuple[dict[str, str], int]:
    length = build.frame_length(stream, smoke.MAX_ARCHIVE_BYTES)
    data = stream.read(length)
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != length or digest != record["root"]:
        raise ValueError("Raiz RDKit divergente")
    images = wheel_inventory(data, expected["system"])
    nodes = record["components"]
    maps = {}
    remaining = build.frame_length(stream, build.MAX_ARTIFACT)
    block = producer.ReviewStream(stream)
    owners = {}
    owner_budget = build.MAX_INPUT
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for path in sorted(images):
            size = build.frame_length(block, min(remaining - 8, native.MAX_MAP))
            link_map = block.read(size)
            if len(link_map) != size:
                raise ValueError("Mapa truncado")
            maps[path] = hashlib.sha256(link_map).hexdigest()
            owners[path] = native.link_objects(expected["system"], link_map, archive.read(path))
            owner_budget -= sum(len(owner.encode("utf-8")) + 68 for owner in owners[path])
            if owner_budget < 0:
                raise ValueError("Índice de objetos excede o limite de metadados")
            remaining -= size + 8
    if remaining:
        raise ValueError("Mapas excedentes")
    deps = build.metadata_frame(stream)
    rows = producer.decode(deps)
    if not isinstance(rows, dict) or rows.keys() != images.keys():
        raise ValueError("Cobertura nativa incompleta")
    for path, image in images.items():
        key = image["sha256"]
        row = rows[path]
        if (key not in nodes[digest]["dependencies"] or not isinstance(row, dict)
                or set(row) != {"sha256", "map_sha256", "imports", "objects"}
                or row["sha256"] != key or row["map_sha256"] != maps[path]
                or not isinstance(row["imports"], dict) or sorted(row["imports"]) != image["imports"]
                or not isinstance(row["objects"], dict) or sorted(row["objects"]) != owners[path]
                or not all(isinstance(item, str) for item in (*row["objects"].values(), *row["imports"].values()))
                or set(row["objects"].values()) | set(row["imports"].values()) != set(nodes[key]["dependencies"])):
            raise ValueError("Ligação da imagem ao grafo divergente")
    return {"wheel": digest, "link-maps": block.digest.hexdigest(),
            "object-dependencies": hashlib.sha256(deps).hexdigest()}, length


def frame_digest(stream: BinaryIO, name: str, expected: dict, record: dict,
                 documents: set[str]) -> tuple[str, int]:
    key = expected["producer"]["plan_sha256"]
    nodes = record["components"]
    direct = nodes[record["root"]]["dependencies"]
    if name == "private-native-images-maps-dependencies":
        measured, reports = native.delivery(stream, expected["system"], key)
        for role, report in reports.items():
            image = report["sha256"]
            if image not in direct or (role != "core" and reports["core"]["sha256"] not in nodes[image]["dependencies"]):
                raise ValueError("Imagem OpenMM sem ligação ao grafo")
        return measured["sha256"], measured["bytes"]
    if name == "staging-delta":
        data = build.metadata_frame(stream)
        staging.check_delta(data, expected["system"])
        return hashlib.sha256(data).hexdigest(), len(data)
    length = build.frame_length(stream, build.MAX_ARTIFACT)
    if name == "viewer-metafile-js-css":
        measured, report = viewer._inspect(stream, key)
        if measured["bytes"] != length:
            raise ValueError("Tamanho do viewer divergente")
        for item in report["contributors"].values():
            archive = item["archive"]
            component = build.fingerprint(archive)
            notices = set(archive["notices"].values())
            if component not in nodes or nodes[component]["notice"] not in notices:
                raise ValueError("Contribuição do viewer sem aviso correspondente")
            documents.update(notices)
        return measured["sha256"], measured["bytes"]
    return build.digest_stream(stream, length, framed=True)


def isolation_digest(stream: BinaryIO, expected: dict, artifact: str, job: dict) -> str:
    """Check declared limits and measurements. Authenticity and adequacy still require review."""
    data = build.metadata_frame(stream)
    record = producer.decode(data)
    if not isinstance(record, dict):
        raise ValueError("Relatório de isolamento inválido")
    metrics = record.pop("metrics", None)
    requirements = expected["requirements"]
    keys = ("network", "secrets", "source", "workspace", "privileged", "limits")
    binding = {"schema": "f01-isolation-v1", "contract_sha256": build.fingerprint(expected),
               "artifact_sha256": artifact, "run_id": job["run_id"], "run_attempt": job["run_attempt"],
               "build_job": job["id"], "runner_id": job["runner_id"],
               "restrictions": {k: requirements[k] for k in keys}}
    if build.fingerprint(record) != build.fingerprint(binding):
        raise ValueError("Isolamento de outra execução ou limites divergentes")
    limits = requirements["limits"]
    bounds = {"elapsed_ms": limits["wall_seconds"] * 1000, "memory_peak_bytes": limits["ram_bytes"],
              "scratch_peak_bytes": limits["scratch_bytes"], "processes_peak": limits["processes"],
              "cpu_usage_usec": limits["wall_seconds"] * limits["cpu_count"] * 1_000_000}
    if (not isinstance(metrics, dict) or set(metrics) != set(bounds) | {"gpu_count"}
            or type(metrics["gpu_count"]) is not int or metrics["gpu_count"] != limits["gpu_count"]
            or any(producer.identifier(metrics[k]) > maximum for k, maximum in bounds.items())):
        raise ValueError("Medições ausentes ou acima do limite")
    producer.check_cpu_window(metrics["elapsed_ms"], metrics["cpu_usage_usec"], limits["cpu_count"], job)
    return hashlib.sha256(data).hexdigest()


def _read_delivery(stream: BinaryIO, expected: dict, *, job: dict | None = None,
                   subject: BinaryIO | None = None) -> dict:
    if expected["private_required"]:
        producer.Origin(**expected["producer"]["origin"]).require_separate_owner(producer.LOCAL)
    record = producer.decode(build.metadata_frame(stream))
    documents = inspect_graph(record, expected)
    if subject is not None:
        stream = sigstore.FirstFrame(stream, subject)
    hashes, primary_bytes = rdkit_frames(stream, expected, record) if expected["candidate"] == "rdkit" else ({}, 0)
    for name in expected["frames"][len(hashes):]:
        if job is not None and name == "isolation-report":
            digest = isolation_digest(stream, expected, record["root"], job)
        else:
            digest, size = frame_digest(stream, name, expected, record, documents)
            if not hashes:
                primary_bytes = size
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
    manifest = {"contract_sha256": record["contract_sha256"], "graph_sha256": build.fingerprint(record),
                "frames": hashes, "document_sha256": sorted(documents)}
    return {"manifest": manifest, "manifest_sha256": build.fingerprint(manifest), "primary_bytes": primary_bytes,
            "documents": len(documents), "components": len(record["components"]),
            "rights_confirmed": False, "composition_verified": False, "producer_qualified": False,
            "attestation_verified": False, "execution_authorized": False, "redistribution_authorized": False}


def inspect(stream: BinaryIO, expected: dict) -> dict:
    report = _read_delivery(stream, expected)
    if stream.read(1):
        raise ValueError("Dados adicionais")
    return report


def measure_delivery(stream: BinaryIO, expected: dict, job: dict) -> dict:
    """Recompute the signer's v2 measurement from a single complete framed delivery."""
    if not isinstance(job, dict):
        raise ValueError("Missing build job")
    for field in ("run_id", "run_attempt", "id", "runner_id"):
        producer.identifier(job.get(field))
    report = _read_delivery(stream, expected, job=job)
    if stream.read(1):
        raise ValueError("Unexpected trailing delivery data")
    return {"plan_sha256": expected["producer"]["plan_sha256"],
            "sha256": next(iter(report["manifest"]["frames"].values())),
            "bytes": report["primary_bytes"], "manifest_sha256": report["manifest_sha256"]}


def handoff(stream: BinaryIO, expected: dict, *, witness: tuple[str, str] | None = None,
            sigstore_root: str | None = None) -> dict:
    """Bind the two original deliveries, job evidence and receipts in a single pass."""
    config = expected["producer"]
    origin = producer.Origin(**config["origin"])
    if expected["private_required"]:
        origin.require_separate_owner(producer.LOCAL)
    evidence = producer.ReviewStream(stream)
    with ExitStack() as stack:
        directory = (stack.enter_context(sigstore.workspace(evidence, sigstore_root, private=expected["private_required"]))
                     if sigstore_root is not None else None)
        records = producer.decode(build.metadata_frame(evidence))
        captured = False

        def read(reader: BinaryIO, job: dict) -> dict:
            nonlocal captured
            if directory is None or captured:
                return _read_delivery(reader, expected, job=job)
            with (directory / "artifact").open("xb") as file:
                captured = True
                return _read_delivery(reader, expected, job=job, subject=file)

        pair = producer.Handoff(expected["candidate"], config["plan_sha256"], expected["materials"], records, read)
        result = producer._read_pair(evidence, expected["system"], config["workflow"], config["revision"],
                                     ("build", "sign"), transfers=True, receipts=True, joint=True,
                                     origin=origin, handoff=pair)
        if directory is not None:
            reference = origin.reference(config["workflow"], config["revision"])
            result["sigstore"] = sigstore.verify_pair(directory, reference, records,
                                                      result["measurement"], sigstore_root)
    binding = {"schema": "f01-handoff-v1", "contract_sha256": build.fingerprint(expected),
               "evidence_sha256": evidence.digest.hexdigest()}
    if sigstore_root is not None:
        binding.update(schema="f01-handoff-sigstore-v1", sigstore_sha256=build.fingerprint(result["sigstore"]))
    digest = build.fingerprint(binding)
    countersigner = None
    if witness is not None:
        from scripts.f01_receipts import verify_witness
        if witness[0] in {str(uid) for uid in result["initiator_ids"]}:
            raise ValueError("Signatário participou na execução")
        countersigner = verify_witness(producer.decode(build.metadata_frame(stream)), witness, digest,
                                       production_owner=origin.owner_id)
    if stream.read(1):
        raise ValueError("Dados adicionais")
    return {**result, "binding": binding, "binding_sha256": digest,
            "countersigner": countersigner, "pinned_countersignature_verified": countersigner is not None,
            "independent_signer_verified": False,
            "rights_confirmed": False, "composition_verified": False, "independent_review_verified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate", choices=EVIDENCE)
    parser.add_argument("system", choices=build.SYSTEMS)
    parser.add_argument("revision")
    parser.add_argument("--origin", nargs=3, metavar=("REPO", "REPO_ID", "OWNER_ID"))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--inspect", action="store_true")
    modes.add_argument("--handoff", action="store_true")
    modes.add_argument("--own-inventory", action="store_true")
    parser.add_argument("--witness", nargs=2, metavar=("OWNER_ID", "SPKI_SHA256"))
    parser.add_argument("--sigstore-root", metavar="SHA256")
    args = parser.parse_args()
    if (args.witness or args.sigstore_root is not None) and not args.handoff:
        parser.error("--witness e --sigstore-root exigem --handoff")
    try:
        origin = producer.Origin(*args.origin) if args.origin else producer.LOCAL
        if args.origin:
            origin.require_separate_owner(producer.LOCAL)
        expected = contract(args.candidate, args.system, args.revision, origin)
        if args.handoff:
            result = handoff(sys.stdin.buffer, expected, witness=tuple(args.witness) if args.witness else None,
                             sigstore_root=args.sigstore_root)
        elif args.own_inventory:
            data = sys.stdin.buffer.read(build.MAX_INPUT + 1)
            if len(data) > build.MAX_INPUT:
                raise ValueError
            result = own_inventory(expected, producer.decode(data))
        else:
            result = inspect(sys.stdin.buffer, expected) if args.inspect else expected
        print(json.dumps(result, sort_keys=True))
    except (ValueError, RecursionError, OSError, TypeError, KeyError):
        parser.error("Evidência ou perfil F01 inválido")
