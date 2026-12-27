"""Inspeção offline de artefactos fixados. Não instancia o módulo WebAssembly."""

import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
import zipfile
from pathlib import Path

from scripts.f01_wheel_rights import FONT_PINS, ROBOTO

NPM = "9ab999d80d39a0087a76cea0c4db2685a2eda47ba39333369d309a9f699e1ac6"
MODULE = "64836395649f16aa1247341f0ec6b2fabb023fd86f2e6a70744559c472e38dfb"
LOADER = "e6ba26be4e7c14935fade921d7576cb9a4f81741ad7575cc3e69435bf9330ed8"
TYPES = "47ae3b158c36cbee6c69ac240a086d4a9b3bc96fd32a631454ae18108b224c1b"
LINK_INDEX = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-wasm-link-inputs.json"
BUILD_LOG = "5a2e6a7671a0a10d71adbb0f2faa9c7601b4e2d60f613ef274094b1373d6c022"
INCHI_ARCHIVE = "b42d828b5d645bd60bc43df7e0516215808d92e5a46c28e12b1f4f75dfaae333"
INCHI_SOURCES = "2681a8d3ea90fd91f268e1d1355d5e6f63c24868ab594eba927e39fa44055d56"
UBUNTU = "3a789a314e81aa132314b9c04271146ce5de6040ff44962713024ac09aae8ee2"
NOTICE = "bb096c596b17cba1889dcf21ee34b648036a07ed4e0d42cc4be3bbefcb9ab9a0"
# Limite para o prefixo de dados observado, independente da memória do runtime.
MAX_PREFIX = 2 * 1024 * 1024
FONTS = {
    "Telex": (850288, 38940, FONT_PINS["Telex-Regular.ttf"]),
    "Roboto": (889232, 168260, ROBOTO),
}


def _check(data: bytes, digest: str) -> None:
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Identidade divergente")


def _number(stream: io.BytesIO, *, signed: bool = False) -> int:
    # Apenas u32 e constantes i32 não negativas do perfil observado.
    result = 0
    for shift in range(0, 35, 7):
        raw = stream.read(1)
        if not raw:
            break
        byte = raw[0]
        result |= (byte & 127) << shift
        if byte < 128:
            if result >= (1 << (31 if signed else 32)) or (signed and byte & 64):
                break
            return result
    raise ValueError("Inteiro inválido")


def _prefix(section: bytes, expected_count: int) -> bytearray:
    stream = io.BytesIO(section)
    if _number(stream) != expected_count:
        raise ValueError("Contagem divergente")
    memory = bytearray()
    for _ in range(expected_count):
        if stream.read(2) != b"\x00\x41":
            raise ValueError("Segmento fora do perfil")
        start = _number(stream, signed=True)
        if stream.read(1) != b"\x0b":
            raise ValueError("Expressão inválida")
        size = _number(stream)
        if start + size > MAX_PREFIX:
            raise ValueError("Segmento fora do limite")
        data = stream.read(size)
        if len(data) != size:
            raise ValueError("Segmento truncado")
        if start > len(memory):
            memory.extend(bytes(start - len(memory)))
        memory[start:start + size] = data
    if stream.read(1):
        raise ValueError("Dados excedentes")
    return memory


def _member(bundle: tarfile.TarFile, name: str) -> bytes:
    item = bundle.getmember(name)
    if not item.isfile():
        raise ValueError("Membro irregular")
    stream = bundle.extractfile(item)
    if stream is None:
        raise ValueError("Membro ausente")
    with stream:
        return stream.read()


def _function_imports(section: bytes) -> dict[str, int]:
    stream = io.BytesIO(section)
    count = _number(stream)
    if not 0 < count <= 1024:
        raise ValueError("Número de imports inesperado")
    imports = {}
    for _ in range(count):
        if stream.read(3) != b"\x01a\x01":
            raise ValueError("Espaço de nomes ou comprimento fora do perfil")
        name = stream.read(1).decode("ascii")
        if not name.isalpha() or name in imports:
            raise ValueError("Nome inválido ou duplicado")
        if stream.read(1) != b"\x00":
            raise ValueError("Import fora do perfil")
        imports[name] = _number(stream)
    if stream.read(1):
        raise ValueError("Imports excedentes")
    return imports


def _loader_groups(source: bytes, imports: dict[str, int]) -> dict[str, str]:
    # Formato exclusivo do carregador fixado por SHA-256, sem avaliar JavaScript.
    if source.count(b"wasmImports={") != 1 or source.count(b"var imports={a:wasmImports}") != 1:
        raise ValueError("Ligação do carregador divergente")
    table, end, _ = source.split(b"wasmImports=", 1)[1].partition(b"};function applySignatureConversions")
    keys = re.findall(rb"[{,]([a-zA-Z]):", table)
    if not end or len(keys) != len(imports) or {k.decode() for k in keys} != imports.keys():
        raise ValueError("Funções do carregador divergentes")
    groups = {
        "filesystem": "qQRPBrzMA",
        "bindings": "EVloaTDfkxgyUsW",
        "emval": "ebutjindvhpcmw",
        "file_mapping": "IJ",
        "clock": "KLSC",
        "heap": "G",
        "environment": "NO",
        "random": "F",
        "abort": "H",
    }
    labels = "".join(groups.values())
    if len(labels) != len(imports) or set(labels) != imports.keys():
        raise ValueError("Classificação incompleta")
    return groups


def _memory(section: bytes) -> tuple[int, int]:
    stream = io.BytesIO(section)
    if stream.read(2) != b"\x01\x01":
        raise ValueError("Esperada uma memória com máximo explícito")
    initial, maximum = _number(stream), _number(stream)
    if not initial <= maximum <= 65536 or stream.read(1):
        raise ValueError("Limites inválidos")
    return initial * 65536, maximum * 65536


def _link_groups(direct: list[str], targets: dict[str, list[str]]) -> dict[str, list[str]]:
    pending = set(direct)
    if not pending or len(pending) != len(direct):
        raise ValueError("Raízes inválidas")
    seen: set[str] = set()
    while pending:
        name = pending.pop()
        if name not in targets:
            raise ValueError("Dependência sem alvo")
        seen.add(name)
        pending.update(set(targets[name]) - seen)
    if seen != targets.keys():
        raise ValueError("Alvo sem caminho a partir de MinimalLib")
    return {"direct": sorted(direct), "transitive": sorted(seen.difference(direct))}


def _project_util(source: bytes) -> str:
    # Substituição literal de 03_build.Dockerfile, sem invocar sed ou compilar.
    _check(source, "0a785f94a5df5775fcecabf0844068ae744d1630b0276c14e86a39b17ef37027")
    pattern = b"&& defined(__APPLE__)"
    if source.count(pattern) != 1:
        raise ValueError("Substituição InChI divergente")
    projected = source.replace(pattern, b"", 1)
    digest = "5d9105f14ab1d088340175a0527186c721a8ff960b1edd5678b02d063f12347f"
    _check(projected, digest)
    return digest


def _inchi_notices(log: bytes, archive: bytes) -> dict[str, object]:
    _check(archive, INCHI_ARCHIVE)
    paths = re.findall(
        rb"Building C object External/INCHI-API/CMakeFiles/Inchi\.dir/src/(\S+)\.o\r?$",
        log, re.MULTILINE,
    )
    if len(paths) != 57 or len(set(paths)) != 57:
        raise ValueError("Lista de fontes InChI divergente")
    rows = []
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        util = _project_util(bundle.read("INCHI-1-SRC/INCHI_BASE/src/util.c"))
        for path in sorted(paths):
            name = "INCHI-1-SRC/" + path.decode("ascii")
            digest = hashlib.sha256(bundle.read(name)).hexdigest()
            rows.append(f"{digest}  {name}\n")
    _check("".join(rows).encode("ascii"), INCHI_SOURCES)
    return {"source_count": len(rows), "index_sha256": INCHI_SOURCES,
            "projected_util_sha256": util,
            "combination_notice": "INCHI-1-SRC/INCHI_BASE/src/sha2.c"}


def inspect_link_log(data: bytes, inchi: bytes | None = None) -> dict[str, object]:
    _check(data, BUILD_LOG)
    # O Git pode converter LF em CRLF no Windows.
    raw = LINK_INDEX.read_bytes().replace(b"\r\n", b"\n")
    _check(raw, "5d80dba24aa1661a79285cf2102fdbdbbf9475f8833dbc3c380e783d4fea95fa")
    index = json.loads(raw)
    targets = index["targets"]
    groups = _link_groups(index["direct"], targets)
    built = re.findall(
        rb"Linking C(?:XX)? static library [^\r\n]*?libRDKit([A-Za-z0-9_]+)\.a\r?$",
        data, re.MULTILINE,
    )
    if sorted(name.decode("ascii") for name in built) != sorted(targets):
        raise ValueError("Bibliotecas construídas divergentes")
    return {**groups, "reference_job": index["job"], "original_link_map": False,
            "inchi": _inchi_notices(data, inchi) if inchi is not None else None,
            "log_authenticated": False, "composition_verified": False}


def inspect_npm(data: bytes) -> dict[str, object]:
    _check(data, NPM)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as bundle:
        wasm = _member(bundle, "package/dist/RDKit_minimal.wasm")
        loader = _member(bundle, "package/dist/RDKit_minimal.js")
        types = _member(bundle, "package/dist/RDKit_minimal.d.ts")
    _check(types, TYPES)
    _check(loader, LOADER)
    _check(wasm, MODULE)
    stream = io.BytesIO(wasm)
    if stream.read(8) != b"\x00asm\x01\x00\x00\x00":
        raise ValueError("Módulo inválido")
    imports, limits = None, None
    while kind := stream.read(1):
        size = _number(stream)
        section = stream.read(size)
        if len(section) != size:
            raise ValueError("Secção truncada")
        if kind == b"\x02":
            imports = _function_imports(section)
        if kind == b"\x05":
            limits = _memory(section)
        if kind == b"\x0b":
            if stream.read(1) or imports is None or limits is None:
                raise ValueError("Secção final inesperada")
            memory = _prefix(section, 1403)
            for start, length, digest in FONTS.values():
                _check(bytes(memory[start:start + length]), digest)
            return {"module": MODULE, "segments": 1403, "prefix_bytes": len(memory),
                    "function_imports": len(imports), "memory_limits_bytes": limits,
                    "loader_sha256": LOADER, "import_types": imports,
                    "declarations_sha256": TYPES,
                    "declared_methods": sorted(set(re.findall(
                        r"^\s*(get_\w+)\(", types.decode("utf-8"), re.MULTILINE))),
                    "python_scope_compatible": False,
                    "loader_groups": _loader_groups(loader, imports),
                    "fonts": FONTS, "executed": False}
    raise ValueError("Sem secção de dados")


def inspect_ubuntu(data: bytes) -> dict[str, str]:
    _check(data, UBUNTU)
    # Posição de data.tar.gz exclusiva do .deb fixado acima.
    with tarfile.open(fileobj=io.BytesIO(data[1488:]), mode="r:gz") as bundle:
        _check(_member(bundle, "./usr/share/fonts/truetype/freefont/FreeSans.ttf"),
               FONT_PINS["FreeSans.ttf"])
        _check(_member(bundle, "./usr/share/doc/ttf-freefont/copyright"), NOTICE)
    return {"deb": UBUNTU, "font": FONT_PINS["FreeSans.ttf"], "notice": NOTICE}


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Campo repetido")
    return result


def compare_fixture(data: bytes) -> dict[str, object]:
    """Confronto offline exclusivo do caso CCO. Não produz um resultado do runner."""
    if len(data) > 512:
        raise ValueError("Ficha demasiado grande")
    record = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(record, dict) or set(record) != {
        "input", "inchi", "wasm_atoms", "python_atoms", "python_formula",
    }:
        raise ValueError("Campos divergentes")
    if record["input"] != "CCO" or record["inchi"] != "InChI=1S/C2H6O/c1-2-3/h3H,2H2,1H3":
        raise ValueError("Referência NIST divergente")
    for key in ("wasm_atoms", "python_atoms"):
        if type(record[key]) is not int or record[key] != 3:
            raise ValueError("Contagem divergente")
    formula = record["inchi"].split("/", 2)[1]
    if record["python_formula"] != formula:
        raise ValueError("Fórmula divergente")
    return {"fixture_match": True, "executed": False, "provenance_verified": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    profiles = {"npm": inspect_npm, "ubuntu": inspect_ubuntu, "link-log": inspect_link_log,
                "fixture": compare_fixture}
    parser.add_argument("profile", choices=profiles)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--inchi", type=Path)
    args = parser.parse_args()
    if args.archive.is_symlink() or not args.archive.is_file():
        raise ValueError
    with args.archive.open("rb") as stream:
        limit = {"fixture": 512, "link-log": 16 * 1024 * 1024}.get(args.profile, 2_468_328)
        data = stream.read(limit + 1)
    if args.inchi is not None:
        if args.profile != "link-log" or args.inchi.is_symlink() or not args.inchi.is_file():
            raise ValueError
        with args.inchi.open("rb") as stream:
            result = inspect_link_log(data, stream.read(6_513_780))
    else:
        result = profiles[args.profile](data)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, tarfile.TarError, zipfile.BadZipFile, KeyError):
        sys.exit("Arquivo inválido ou ilegível")
