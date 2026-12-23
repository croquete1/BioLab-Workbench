"""Leitura linear das instruções do único módulo fixado, sem execução."""
import argparse
import io
import json
from pathlib import Path
import tarfile

from scripts import f01_wasm_coverage as coverage
from scripts import f01_wasm_rights as rights


def _signed(stream: io.BytesIO, bits: int) -> int:
    result = 0
    for shift in range(0, bits, 7):
        raw = stream.read(1)
        if not raw:
            break
        byte = raw[0]
        result |= (byte & 127) << shift
        if byte < 128:
            if byte & 64:
                result -= 1 << (shift + 7)
            if -(1 << (bits - 1)) <= result < (1 << (bits - 1)):
                return result
            break
    raise ValueError("Inteiro com sinal inválido")


def scan(body: bytes, paths: dict[int, str]) -> dict:
    stream = io.BytesIO(body)
    number = rights._number
    for _ in range(number(stream)):
        number(stream)
        if stream.read(1) not in (b"\x7f", b"\x7e", b"\x7d", b"\x7c"):
            raise ValueError("Tipo local desconhecido")
    calls, refs, indirect = set(), set(), set()
    depth = 1
    while depth:
        raw = stream.read(1)
        if not raw:
            raise ValueError("Corpo incompleto")
        op = raw[0]
        if 2 <= op <= 4 or op == 6:
            _signed(stream, 33)
            depth += 1
        elif op == 24:  # delegate termina o bloco try
            number(stream)
            depth -= 1
        elif op == 11:
            depth -= 1
        elif op == 16:
            calls.add(number(stream))
        elif op == 17:
            indirect.add(number(stream))
            if number(stream):
                raise ValueError("Tabela inesperada")
        elif op == 65:
            value = _signed(stream, 32)
            if value in paths:
                refs.add(paths[value])
        elif op == 66:
            _signed(stream, 64)
        elif op in (67, 68):
            stream.read(4 if op == 67 else 8)
        elif op == 14:
            for _ in range(number(stream) + 1):
                number(stream)
        elif 40 <= op <= 62:
            number(stream)
            number(stream)
        elif op in (7, 8, 9, 12, 13, 63, 64) or 32 <= op <= 36:
            number(stream)
        elif op == 252:
            sub = number(stream)
            if sub in (10, 11):
                for _ in range(2 if sub == 10 else 1):
                    if number(stream):
                        raise ValueError("Mémoire inattendue")
            elif sub > 7:
                raise ValueError(f"Extension inconnue {sub}")
        elif op not in (0, 1, 5, 15, 25, 26, 27) and not 69 <= op <= 196:
            raise ValueError(f"Opcode desconhecido {op}")
    if stream.read(1):
        raise ValueError("Fin prématurée")
    return dict(calls=sorted(calls), path_constants=sorted(refs), indirect_types=sorted(indirect))


def signatures(payload: bytes) -> list[str]:
    stream = io.BytesIO(payload)
    scalar = {127: "i", 126: "j", 125: "f", 124: "d"}

    def vector() -> str:
        count = rights._number(stream)
        raw = stream.read(count)
        if len(raw) != count or any(x not in scalar for x in raw):
            raise ValueError("Tipo inválido")
        return "".join(scalar[x] for x in raw)

    result = []
    for _ in range(rights._number(stream)):
        if stream.read(1) != b"\x60":
            raise ValueError("Assinatura inválida")
        args, returns = vector(), vector()
        if len(returns) > 1:
            raise ValueError("Retorno múltiplo")
        result.append((returns or "v") + args)
    if stream.read(1):
        raise ValueError("Tipos excedentes")
    return result


def analyse(package: bytes, log: bytes) -> dict:
    report = coverage.inventory(package, log)
    with tarfile.open(fileobj=io.BytesIO(package)) as archive:
        module = rights._member(archive, "package/dist/RDKit_minimal.wasm")
    sections = {}
    for item in report["sections"][1:]:
        stream = io.BytesIO(module)
        stream.seek(item["offset"] + 1)
        sections[item["id"]] = coverage._block(stream)
    memory = rights._prefix(sections[11], 1403)
    paths = {}
    offset = 0
    for literal in memory.split(b"\0"):
        if literal.isascii() and literal.decode() in report["references"]:
            paths[offset] = literal.decode()
        offset += len(literal) + 1
    imports = io.BytesIO(sections[2])
    boundary = []
    shapes = signatures(sections[1])
    for index in range(rights._number(imports)):
        namespace = coverage._block(imports).decode()
        name = coverage._block(imports).decode()
        if namespace != "a" or imports.read(1) != b"\0":
            raise ValueError("Import inesperado")
        type_index = rights._number(imports)
        boundary.append(dict(index=index, name=name, type_index=type_index,
                             shape=shapes[type_index], callers=[]))
    for row in report["functions"]:
        start = row["offset"]
        row.update(scan(module[start:start + row["size"]], paths))
        for target in row["calls"]:
            if target < len(boundary):
                boundary[target]["callers"].append(row["index"])
    report["imports"] = boundary
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyse(args.package.read_bytes(), args.log.read_bytes()), sort_keys=True))
