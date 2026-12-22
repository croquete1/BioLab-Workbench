"""Inspeção offline de artefactos fixados. Não instancia o módulo WebAssembly."""

import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

from scripts.f01_wheel_rights import FONT_PINS, ROBOTO

NPM = "9ab999d80d39a0087a76cea0c4db2685a2eda47ba39333369d309a9f699e1ac6"
MODULE = "64836395649f16aa1247341f0ec6b2fabb023fd86f2e6a70744559c472e38dfb"
LOADER = "e6ba26be4e7c14935fade921d7576cb9a4f81741ad7575cc3e69435bf9330ed8"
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


def inspect_npm(data: bytes) -> dict[str, object]:
    _check(data, NPM)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as bundle:
        wasm = _member(bundle, "package/dist/RDKit_minimal.wasm")
        loader = _member(bundle, "package/dist/RDKit_minimal.js")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["npm", "ubuntu"])
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.archive.is_symlink() or not args.archive.is_file():
        raise ValueError
    with args.archive.open("rb") as stream:
        data = stream.read(2_468_329)
    result = inspect_npm(data) if args.profile == "npm" else inspect_ubuntu(data)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, tarfile.TarError, KeyError):
        sys.exit("Arquivo inválido ou ilegível")
