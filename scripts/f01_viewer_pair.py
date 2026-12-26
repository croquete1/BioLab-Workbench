"""Preparação e comparação offline do perfil Mol* mínimo. Não executa o build."""
import argparse
import hashlib
import json
import sys
from typing import BinaryIO

from scripts import f01_build_plan as builds
from scripts import f01_viewer as viewer
from scripts.f01_materials import DIRECT_DIGESTS

ARCHIVES = "664a7d2934bbe3840c7238ff0fd6412132c6ea1758e0d246c7ce94f755708da3"
BLOCKED = (b"h264-mp4-encoder", b"mp4-export", b"webpack://hme/", b"\x00asm",
           b"agfzbqeaaaa", b"data:application/octet-stream;base64,", b"webassembly")
CHUNK = 65536


def profile(system: str) -> dict:
    document = builds.plan("molstar", system)
    document["schema"] = "f01-viewer-direct-v1"
    document["recipe"]["patched_script_sha256"] = viewer.DIRECT_SCRIPT_SHA256
    document["recipe"]["subject_frames"] = ["molstar.js.meta.json", "molstar.js", "molstar.css"]
    document["input_sha256"].update({
        **{"viewer-inputs/" + name: digest for name, digest in DIRECT_DIGESTS.items()},
        "viewer-inputs/archive-inventory": ARCHIVES,
        "viewer-inputs/patched-build.mjs": viewer.DIRECT_SCRIPT_SHA256,
    })
    return document


def prepare(files: dict[str, bytes]) -> dict:
    manifests = viewer.direct_inputs(files["package-lock.json"])
    packages = manifests["package-lock.json"]["packages"]
    records = viewer.index()
    inventory = {key: {"bytes": records[key]["bytes"], "integrity": row["integrity"]}
                 for key, row in packages.items() if key}
    if (builds.fingerprint(inventory) != ARCHIVES
            or any("h264-mp4-encoder" in key.lower() for key in inventory)):
        raise ValueError("Inventário divergente")
    patches = {name: viewer.profile_patch(name, files[name]).decode() for name in viewer.REMOVE}
    patches[viewer.VIEWER_SCRIPT] = viewer.direct_patch(files[viewer.VIEWER_SCRIPT]).decode()
    return dict(manifests=manifests, patches=patches, inventory=inventory,
                profiles={system: profile(system) for system in builds.SYSTEMS})


def _inspect(stream: BinaryIO, key: str) -> tuple[dict, dict]:
    digest = hashlib.sha256()
    meta = builds.metadata_frame(stream)
    report = viewer.contributions(meta)
    outputs = report["coverage"]
    digest.update(len(meta).to_bytes(8, "big"))
    digest.update(meta)
    total = 8 + len(meta)
    for name in (viewer.JS, viewer.CSS):
        length = builds.frame_length(stream, builds.MAX_ARTIFACT)
        total += 8 + length
        if length != outputs[name]["bytes"] or total > builds.MAX_ARTIFACT:
            raise ValueError("Tamanho divergente")
        digest.update(length.to_bytes(8, "big"))
        tail = b""
        while length:
            chunk = stream.read(min(CHUNK, length))
            if not chunk:
                raise ValueError("Saída truncada")
            window = tail + chunk.lower()
            if any(marker in window for marker in BLOCKED):
                raise ValueError("Rever codec ou conteúdo incorporado")
            tail = window[-max(map(len, BLOCKED)):]
            digest.update(chunk)
            length -= len(chunk)
    return dict(plan_sha256=key, sha256=digest.hexdigest(), bytes=total), report


def measure(stream: BinaryIO, key: str) -> dict:
    return _inspect(stream, key)[0]


def materials(system: str) -> list[dict]:
    inputs = profile(system)["input_sha256"]
    required = builds.required_materials("molstar", system)
    if not set(inputs).issubset({row["uri"].removeprefix("file:") for row in required}):
        raise ValueError("Material do viewer ausente do inventário")
    for item in required:
        name = item["uri"].removeprefix("file:")
        if name in inputs:
            item["digest"] = {"sha256": inputs[name]}
    return required


def compare(stream: BinaryIO, system: str) -> dict:
    document = profile(system)
    key = builds.fingerprint(document)
    statements = json.loads(builds.metadata_frame(stream), object_pairs_hook=builds.unique_fields)
    first, report = _inspect(stream, key)
    measured = [first, measure(stream, key)]
    if stream.read(1):
        raise ValueError("Dados excedentes")
    result = builds.check_pair(statements, measured, key, materials(system))
    return {**result, "artifacts_observed": 2, "codec_absence_proven": False,
            "composition": report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", *builds.SYSTEMS))
    mode = parser.parse_args().mode
    if mode == "prepare":
        inputs = {path: builds.metadata_frame(sys.stdin.buffer)
                  for path in ("package-lock.json", viewer.VIEWER_SCRIPT, *viewer.REMOVE)}
        if sys.stdin.buffer.read(1):
            raise ValueError("Dados excedentes")
        report = prepare(inputs)
    else:
        report = compare(sys.stdin.buffer, mode)
    print(json.dumps(report, sort_keys=True))
