"""Conferir os bytes já revistos de PDBe Molstar, sem instalar ou executar o viewer."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
import zipfile

from scripts.f01_build_plan import unique_fields

PACKAGE = "e8119b01b308f64d34c19ee3cfafb45e92c9e04f0214556fe533ca5d55a2ae0a"
ATTESTATIONS = "99adaf4606fd822d7620589019a2c61d8a666c02299b41445f1448f8afb273bc"
LOCK = "a874763532396b56d879967e365475e386b5381f7fc8b4216755f3d33987fb67"
WORKFLOW = "233d894f64f17c8b8270924e5b89863201a333957e58f2e915e420428cc1c4e7"
MANIFEST = "5d76f89cb2bf2adfaf7f02de7f22ed8958acda5a0f2c2eb06da61422f6960af7"
LICENSE = "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"
COMMIT = "d5751f0873b9eba3992836e666c04821f36afb7f"
ARCHIVES = {
    "build": "62f5789fd5fba789da880e0dc695543960bcacf2957a34bf8d6788a25bbfd389",
    "lib": "43381584f1f82f00f002f3f27973688ae2c5131e63671e610df5ae4e8d4b8e1d",
}
MOLSTAR = "sha512-iExD98bJN2P4JK6+pVMwdJlPePldBH8oNT0pZhs8ucxOp086NU2b/gThKwYMC3SWkdmv++a1g4fGwKfu4Glx1w=="
LIMIT = 5_000_000
ENCODER = "32b6c253da5768b97ef3e4a6b22310c73698179e9033b97fe245a0d6e4210e37"


def check(data: bytes, digest: str) -> None:
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Identidade divergente")


def embedded_encoder(data: bytes) -> str:
    parts = re.findall(rb"data:application/octet-stream;base64,([A-Za-z0-9+/=]+)", data)
    if len(parts) != 1:
        raise ValueError("Rever composição do bundle")
    binary = base64.b64decode(parts[0], validate=True)
    check(binary, ENCODER)
    return ENCODER


def statements(raw: bytes, package: bytes) -> list[int]:
    document = json.loads(raw, object_pairs_hook=unique_fields)
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    check(canonical, ATTESTATIONS)
    expected = [{"name": "pkg:npm/pdbe-molstar@3.14.0",
                 "digest": {"sha512": hashlib.sha512(package).hexdigest()}}]
    indices = []
    for item in document["attestations"]:
        bundle = item["bundle"]
        payload = base64.b64decode(bundle["dsseEnvelope"]["payload"], validate=True)
        statement = json.loads(payload, object_pairs_hook=unique_fields)
        if statement["subject"] != expected or statement["predicateType"] != item["predicateType"]:
            raise ValueError("Sujeito ou predicado divergente")
        indices.append(int(bundle["verificationMaterial"]["tlogEntries"][0]["logIndex"]))
    return indices


def compare(files: dict[str, bytes], prefix: str, archive: bytes) -> int:
    check(archive, ARCHIVES[prefix])
    expected = {key: data for key, data in files.items() if key.startswith(prefix + "/")}
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        for member in bundle.infolist():
            if not member.is_dir():
                name = prefix + "/" + member.filename
                if name not in expected or expected.pop(name) != bundle.read(member):
                    raise ValueError("Entrada inesperada, repetida ou alterada")
    if expected:
        raise ValueError("CI incompleto")
    return sum(key.startswith(prefix + "/") for key in files)


def review(package: bytes, attestations: bytes, lock: bytes, workflow: bytes,
           build: bytes, lib: bytes) -> dict:
    check(package, PACKAGE)
    check(lock, LOCK)
    check(workflow, WORKFLOW)
    indices = statements(attestations, package)
    sources = json.loads(lock, object_pairs_hook=unique_fields)["packages"]
    dependency = sources["node_modules/molstar"]
    if dependency["version"] != "5.13.1" or dependency["integrity"] != MOLSTAR:
        raise ValueError("Mol* divergente")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as bundle:
        for entry in bundle:
            if entry.isdir():
                continue
            key = entry.name.removeprefix("package/")
            if key == entry.name or key in files or not entry.isfile():
                raise ValueError("Entrada npm inválida")
            with bundle.extractfile(entry) as stream:
                files[key] = stream.read()
    check(files["package.json"], MANIFEST)
    check(files["LICENSE"], LICENSE)
    counts = {key: compare(files, key, data) for key, data in (("build", build), ("lib", lib))}
    return {
        "package": "pdbe-molstar@3.14.0", "commit": COMMIT, "sha256": PACKAGE,
        "molstar": dependency["version"], "matched": counts, "log_indices": indices,
        "signature_check": "previously_verified_bundle_digest_only",
        "build_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()
                         if k.startswith("build/")},
        "excluded_encoder": {
            entry: embedded_encoder(files[f"build/pdbe-molstar-{entry}.js"])
            for entry in ("component", "plugin")
        },
        "execution": "NOT_RUN", "selected": False,
    }


def read(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Entrada excessiva")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "attestations", "lock", "workflow", "build", "lib"):
        parser.add_argument(name, type=Path)
    print(json.dumps(review(**{k: read(v) for k, v in vars(parser.parse_args()).items()}),
                     sort_keys=True))
