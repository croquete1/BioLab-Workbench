"""Comparação documental em memória. Não extrai, instala nem importa candidatos."""

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from scripts.f01_artifact_smoke import RDKIT_WHEELS
from scripts.f01_wheel_closure import _members

NIGHTLY = {
    "linux": "74b1c722694a2893172ad2b13cb9d9d7d376a184d402ceb101d108f2f56e38dd",
    "windows": "3f1442863ec96258e882e849ed30d320a616ac924825624beedcc52c825d0240",
}
ABI3 = {
    "linux": "aef995a639a82e8844c8cb1392bcc6b41a7e8202b1c5cafec34f2d8d638a7a79",
    "windows": "d6c862abdd306dc7d0e4210f4e16c77b28ccf7eab275797f33cf2590aa85d500",
}
ROBOTO_HEADER = "f7ba6ff5a4def357c0e6fa770cbd3a8a76b34cc50ef7cb6c68b5cc15ac3caec4"
ROBOTO = "4e147ab64b9fdf6d89d01f6b8c3ca0b3cddc59d608a8e2218f9a2504b5c98e14"
FONT_PINS = {
    "FreeSans.ttf": "0ad4b073950e0e1b1303fb1c7eac88644cd43628e7d1b8866fd097ed1287c1c9",
    "Amadeus.ttf": "675400dc5b1dabb48ece9ca50b281a48fbf6caf683de0b99a2232a130065f641",
    "ComicNeue-Regular.ttf": "a0ee5a37c8b27c4db0700137d928598b1e23b0089e1546a8961909176b779360",
    "Telex-Regular.ttf": "eeaa2d17d105b6b46e5368ecd990f5b19c50131ff922dbf79bfb9bb45c249871",
}


def _verify(data: bytes, digest: str) -> None:
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Identidade divergente")


def _hits(data: bytes, fonts: dict[str, bytes]) -> dict[str, int]:
    return {name: offset for name, font in fonts.items()
            if font and (offset := data.find(font)) >= 0}


def _fonts(bundle: zipfile.ZipFile, header: bytes) -> dict[str, bytes]:
    _verify(header, ROBOTO_HEADER)
    roboto = bytes.fromhex(b"".join(re.findall(rb"0x([0-9a-fA-F]{2})", header)).decode())
    _verify(roboto, ROBOTO)
    fonts = {}
    for path in bundle.namelist():
        if path.lower().endswith(".ttf"):
            name = path.rsplit("/", 1)[-1]
            if name in fonts or name not in FONT_PINS:
                raise ValueError("Fonte inesperada")
            fonts[name] = bundle.read(path)
            _verify(fonts[name], FONT_PINS[name])
    if fonts.keys() != FONT_PINS.keys():
        raise ValueError("Fonte em falta")
    return {**fonts, "Roboto": roboto}


def compare(system: str, rdkit: bytes, header: bytes, pillow: bytes, abi3: bytes) -> dict[str, object]:
    if system not in NIGHTLY:
        raise ValueError("Sistema desconhecido")
    _verify(rdkit, RDKIT_WHEELS[system].sha256)
    _verify(pillow, NIGHTLY[system])
    _verify(abi3, ABI3[system])
    embedded = {}
    notices = {}
    with zipfile.ZipFile(io.BytesIO(rdkit)) as bundle:
        fonts = _fonts(bundle, header)
        for path, data, digest in _members(bundle, "rdkit-2026.9.3.dist-info/"):
            if path.endswith(("license.txt", "OFL.txt", "LICENSE.md")):
                notices[path] = digest
            if data.startswith((b"MZ", b"\x7fELF")) and (hits := _hits(data, fonts)):
                embedded[path] = {"sha256": digest, "first_offsets": hits}
    alternatives = {}
    for raw, version in ((pillow, "pillow-13.1.0.dev0"), (abi3, "rdkit-2026.9.3a1")):
        with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
            prefix = version + ".dist-info/"
            files = {path: digest for path, _, digest in _members(bundle, prefix)}
            alternatives[version] = {
                "metadata": files[prefix + "METADATA"],
                "files": len(files),
                "notices": {p: h for p, h in files.items() if p.startswith(prefix + "licenses/")},
            }
    return {"system": system, "embedded": embedded, "notices": notices,
            "alternatives": alternatives, "execution_authorized": False,
            "distribution_authorized": False}


def _read(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", choices=NIGHTLY)
    for name in ("rdkit", "header", "pillow", "abi3"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    report = compare(args.system, _read(args.rdkit, 31_000_000), _read(args.header, 1_100_000),
                     _read(args.pillow, 8_000_000), _read(args.abi3, 80_000_000))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile):
        sys.exit("Lote inválido ou ilegível")
