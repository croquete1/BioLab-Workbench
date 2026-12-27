"""Inventário estático do MinimalLib fixado, sem carregar o módulo."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

from scripts import f01_wasm_rights as rights

INDEX = Path(__file__).resolve().parents[1] / "docs/f01/data/f01-wasm-paths.json"
INDEX_SHA = "a7baf783a45de3a6d363f0437f3b344c109014e3760fc3ce6241b17ac17f6d7a"
OBJECT = re.compile(rb"Building C(?:XX)? object ([\w/-]+)/CMakeFiles/(\w+)\.dir/(\S+)\.o")


def _span(data: bytes, start: int) -> dict:
    return dict(offset=start, size=len(data), sha256=hashlib.sha256(data).hexdigest())


def _block(stream: io.BytesIO) -> bytes:
    size = rights._number(stream)
    data = stream.read(size)
    if len(data) != size or not size:
        raise ValueError("Bloco vazio ou truncado")
    return data


def bodies(types: bytes, code: bytes, offset: int, imports: int) -> list[dict]:
    signatures, stream = io.BytesIO(types), io.BytesIO(code)
    count = rights._number(signatures)
    if rights._number(stream) != count:
        raise ValueError("Contagem de funções divergente")
    rows = []
    for index in range(imports, imports + count):
        body = _block(stream)
        rows.append(dict(index=index, type_index=rights._number(signatures),
                         **_span(body, offset + stream.tell() - len(body))))
    if signatures.read(1) or stream.read(1):
        raise ValueError("Bytes excedentes")
    return rows


def references(memory: bytes, log: bytes) -> dict:
    raw = INDEX.read_bytes().replace(b"\r\n", b"\n")
    rights._check(raw, INDEX_SHA)
    rows = json.loads(raw)["references"]
    paths = {x.decode("ascii") for x in memory.split(b"\0")
             if x.startswith((b"/src/", b"/opt/", b"/emsdk/")) and x.isascii()}
    objects = {(a + b"/" + c).decode(): b.decode() for a, b, c in OBJECT.findall(log)}
    if paths != rows.keys():
        raise ValueError("Referências divergentes")
    for literal, (_, _, _, target) in rows.items():
        name = literal.removeprefix("/src/rdkit/")
        if objects.get(name) != target:
            raise ValueError("Alvo divergente")
    return rows


def inventory(package: bytes, log: bytes) -> dict:
    rights._check(package, rights.NPM)
    rights._check(log, rights.BUILD_LOG)
    with tarfile.open(fileobj=io.BytesIO(package)) as archive:
        module = rights._member(archive, "package/dist/RDKit_minimal.wasm")
    rights._check(module, rights.MODULE)
    stream = io.BytesIO(module)
    sections = [_span(stream.read(8), 0)]
    payloads = {}
    while key := stream.read(1):
        start = stream.tell() - 1
        payload = _block(stream)
        payloads[key[0]] = payload
        sections.append(dict(id=key[0], **_span(module[start:stream.tell()], start)))
        if key == b"\x0a":
            code_start = stream.tell() - len(payload)
    # Os 49 imports da identidade fixada são todos funções.
    functions = bodies(payloads[3], payloads[10], code_start, 49)
    rows = references(rights._prefix(payloads[11], 1403), log)
    return dict(module=rights.MODULE, sections=sections, functions=functions,
                references=rows, index_sha256=INDEX_SHA, attribution_complete=False,
                executed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(inventory(args.package.read_bytes(), args.log.read_bytes()), sort_keys=True))
