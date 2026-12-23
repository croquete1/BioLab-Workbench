"""Inventário offline das seis wheels fixadas. Não instala nem autoriza execução."""

import argparse
import base64
import hashlib
import io
import json
import re
import sys
import zipfile
from collections.abc import Iterator
from email.parser import BytesHeaderParser
from pathlib import Path

from scripts.f01_artifact_smoke import RDKIT_WHEELS, _read_record, scope_document
from scripts.f01_openmm_composition import elf_metadata, pe_metadata

VERSIONS = {"rdkit": "2026.9.3", "numpy": "2.5.5", "pillow": "13.0.0"}
DEPENDENCIES = {
    "linux": {
        "numpy": "9c3e1ac3cd5d3329f4d38709ff4c21f0621bbe8779c094d6de8ec8347246fcdc",
        "pillow": "8f36aa77f74b14a2103622b196402c71330e4e7cf4122ee45c854e9a01e0eecf",
    },
    "windows": {
        "numpy": "ae9cfe4e985139c5f2db69d4310de7348bd0abc02cfdc06991c4419065f6fdca",
        "pillow": "d4737f50d23ddd11d6685faacbb9252887dde0bc7997127757247983d74399d6",
    },
}


def _members(bundle: zipfile.ZipFile, prefix: str) -> Iterator[tuple[str, bytes, str]]:
    record = prefix + "RECORD"
    index = _read_record(bundle, record)
    files = [f for f in bundle.infolist() if not f.is_dir()]
    if len(files) != len(index) or {f.filename for f in files} != set(index):
        raise ValueError("Inventário RECORD divergente")
    for entry in files:
        data = bundle.read(entry)
        digest = hashlib.sha256(data).digest()
        encoded = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        expected = ("", "", "") if entry.filename == record else ("sha256", encoded, str(len(data)))
        if index[entry.filename] != expected:
            raise ValueError("Conteúdo RECORD divergente")
        yield entry.filename, data, digest.hex()


def _requirements(metadata: bytes, name: str) -> list[str]:
    headers = BytesHeaderParser().parsebytes(metadata)
    if headers.get("Name", "").lower() != name or headers["Version"] != VERSIONS[name]:
        raise ValueError("Identidade divergente")
    # Só as formas literais observadas, sem avaliar marcadores arbitrários.
    optional = re.compile(
        r'[^;]+; (?:\(sys_platform == "linux" or sys_platform == "darwin"\) and )?'
        r'extra == "[a-z0-9-]+"'
    )
    requirements = sorted(
        r.lower() for r in headers.get_all("Requires-Dist", [])
        if not (name == "pillow" and optional.fullmatch(r))
    )
    if requirements != (["numpy", "pillow"] if name == "rdkit" else []):
        raise ValueError("Dependências divergentes")
    return requirements


def inventory(system: str, archives: dict[str, bytes]) -> dict[str, object]:
    if system not in DEPENDENCIES or set(archives) != set(VERSIONS):
        raise ValueError("Lote incompleto ou desconhecido")
    pins = {"rdkit": RDKIT_WHEELS[system].sha256, **DEPENDENCIES[system]}
    if any(hashlib.sha256(archives[n]).hexdigest() != h for n, h in pins.items()):
        raise ValueError("SHA-256 divergente")
    windows = system == "windows"
    normalize = str.lower if windows else str
    native = {}
    notices = {}
    requirements = {}
    components = {}
    for name, version in VERSIONS.items():
        prefix = f"{name}-{version}.dist-info/"
        with zipfile.ZipFile(io.BytesIO(archives[name])) as bundle:
            for path, data, digest in _members(bundle, prefix):
                key = name + "/" + path
                if path == prefix + "METADATA":
                    requirements[name] = _requirements(data, name)
                if path.startswith(prefix + "licenses/"):
                    notices[key] = digest
                if path.startswith(prefix + "sboms/") and path.endswith(".cdx.json"):
                    components[key] = json.loads(data)["components"]
                if data.startswith((b"MZ", b"\x7fELF")):
                    imports, _ = (pe_metadata if windows else elf_metadata)(data)
                    native[key] = {"sha256": digest, "imports": sorted(map(normalize, imports))}
    if set(requirements) != set(VERSIONS):
        raise ValueError("METADATA em falta")
    names = {normalize(p.rsplit("/", 1)[-1]) for p in native}
    external = {dep for item in native.values() for dep in item["imports"]} - names
    scope = scope_document(system)["platforms"]
    return {
        "system": system, "sha256": pins, "requirements": requirements,
        "licenses": notices, "native": native, "external_names": sorted(external),
        "declared_components": components, "scope": scope,
        "missing_from_scope": sorted(name for name, digest in pins.items()
                                     if digest != scope[system]["sha256"]),
        "pillow_advisory": "GHSA-rr9w-vmjp-9cg9",
        "execution_authorized": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", choices=DEPENDENCIES)
    for name in VERSIONS:
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    archives = {}
    for name in VERSIONS:
        path = getattr(args, name)
        if path.is_symlink() or not path.is_file():
            parser.error("Esperado ficheiro regular")
        with path.open("rb") as stream:
            archives[name] = stream.read(31_000_000)
    sys.stdout.buffer.write((json.dumps(inventory(args.system, archives), sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile):
        sys.exit("Lote inválido ou ilegível")
