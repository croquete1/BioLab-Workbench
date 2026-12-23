"""Leitura estática dos registos Embind na identidade fixada do MinimalLib."""
import argparse
from collections import deque
import io
import json
from pathlib import Path
import re
import tarfile

from scripts import f01_wasm_rights as rights
from scripts.f01_wasm_attribution import _signed
from scripts.f01_wasm_coverage import _block
from scripts.f01_wasm_neighbours import investigate


def expect(stream: io.BytesIO, data: bytes) -> None:
    if stream.read(len(data)) != data:
        raise ValueError("Sequência de registo inesperada")


def registrations(body: bytes) -> list[tuple[int, int, list[int]]]:
    stream = io.BytesIO(body)
    expect(stream, b"\x01\x01\x7f")
    rows = []
    depth = 1

    def constant() -> int:
        expect(stream, b"\x41")
        return _signed(stream, 32)

    while depth:
        start = stream.tell()
        args = []
        while body[stream.tell():stream.tell() + 1] == b"\x41":
            args.append(constant())
        op = stream.read(1)
        if op == b"\x0b" and not args:
            depth -= 1
            continue
        if op == b"\x2d" and len(args) == 1:
            expect(stream, b"\0\0\x45\x04\x40")
            if constant() != args[0] or constant() != 1:
                raise ValueError("Guarda divergente")
            expect(stream, b"\x3a\0\0")
            depth += 1
            continue
        if op != b"\x10":
            raise ValueError("Instrução inesperada")
        target = rights._number(stream)
        if target == 51 and args in ([4], [8]):
            # Ponteiro simples ou par com ajuste zero do objeto.
            expect(stream, b"\x22\0")
            if args == [8]:
                expect(stream, b"\x41\0\x36\x02\x04\x20\0")
            slot = constant()
            expect(stream, b"\x36\x02\0")
            args = [constant() for _ in range(6)]
            expect(stream, b"\x20\0\x41\0\x41\0\x41\0\x10\0")
            args.append(slot)
            target = 0
        elif len(args) != {5: 8, 11: 13, 14: 6, 23: 4, 24: 2}.get(target):
            raise ValueError("Chamada fora do perfil")
        rows.append((start, target, args))
    if stream.read():
        raise ValueError("Dados excedentes")
    return rows


def boundary(index: int, functions: dict, imports: dict) -> dict:
    queue = deque([index])
    parent = {index: None}
    paths = {}
    indirect = []
    while queue:
        current = queue.popleft()
        if current in imports:
            path = []
            cursor = current
            while cursor is not None:
                path.append(cursor)
                cursor = parent[cursor]
            paths[imports[current]] = path[::-1]
            continue
        if functions[current]["indirect_types"]:
            indirect.append(current)
        for target in functions[current]["calls"]:
            if target not in parent:
                parent[target] = current
                queue.append(target)
    return dict(import_paths=paths, indirect_callers=sorted(indirect))


def bindings(package: bytes, log: bytes) -> dict:
    report = investigate(package, log)
    with tarfile.open(fileobj=io.BytesIO(package)) as archive:
        module = rights._member(archive, "package/dist/RDKit_minimal.wasm")
        loader = rights._member(archive, "package/dist/RDKit_minimal.js")
    rights._check(loader, rights.LOADER)
    sections = {}
    stream = io.BytesIO(module)
    for section in report["sections"][1:]:
        stream.seek(section["offset"] + 1)
        sections[section["id"]] = _block(stream)
    memory = rights._prefix(sections[11], 1403)
    stream = io.BytesIO(sections[9])
    expect(stream, b"\x01\0\x41\x01\x0b")
    slots = [0] + [rights._number(stream) for _ in range(rights._number(stream))]
    functions = {x["index"]: x for x in report["functions"]}
    init = functions[3807]
    classes = {}
    records = []

    def name(address: int) -> str:
        end = memory.index(0, address, address + 512)
        return memory[address:end].decode("ascii")

    def record(label: str, slot: int, role: str, offset: int) -> None:
        if not 0 < slot < len(slots) or slots[slot] not in functions:
            raise ValueError("Posição inválida")
        records.append(dict(name=label, role=role, index=slots[slot], slot=slot,
                            registration_offset=init["offset"] + offset))

    start = init["offset"]
    for offset, target, args in registrations(module[start:start + init["size"]]):
        if target == 11:
            label = classes[args[0]] = name(args[10])
            record(label, args[5], "type", offset)
            record(label, args[12], "destructor", offset)
        elif target in (0, 5, 14):
            if target == 0:
                label = classes[args[0]] + "." + name(args[1])
                invoker, function = args[5:7]
            elif target == 5:
                label = name(args[0])
                invoker, function = args[4:6]
            else:
                label = classes[args[0]]
                invoker, function = args[4:6]
            record(label, invoker, "invoker", offset)
            record(label, function, {0: "method", 5: "function", 14: "constructor"}[target], offset)
    names = {key: label for label, key in re.findall(
        rb'(\w+)=wasmExports\["([\w$]+)"\]', loader.split(b"function assignWasmExports(")[1].split(b"}")[0]
    )}
    if loader.count(b'wasmExports["Y"]();') != 1:
        raise ValueError("Inicialização inesperada")
    names[b"Y"] = b"initialization"
    stream = io.BytesIO(sections[7])
    for _ in range(rights._number(stream)):
        key, kind, index = _block(stream), stream.read(1), rights._number(stream)
        if kind == b"\0":
            records.append(dict(name=names[key].decode(), role="export", index=index))
    if sum(x["role"] == "export" for x in records) != 10:
        raise ValueError("Exportações divergentes")
    report["bindings"] = records
    imports = {row["index"]: row["name"] for row in report["imports"]}
    selected = {"initialization", "get_mol(input)", "Mol.get_num_atoms", "Mol.get_inchi"}
    report["boundary"] = {
        row["index"]: boundary(row["index"], functions, imports)
        for row in records if row["name"] in selected
    }
    if len(report["boundary"]) != 7:
        raise ValueError("Fronteira inesperada")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(bindings(args.package.read_bytes(), args.log.read_bytes()), sort_keys=True))
