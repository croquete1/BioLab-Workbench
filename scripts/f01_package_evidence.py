"""Conferir em memória os arquivos fixados da F01.1, sem instalação ou extração."""

import hashlib
import io
import json
import tarfile
import zipfile
from collections.abc import Callable
from typing import NamedTuple


class Wheel(NamedTuple):
    name: str
    archive_sha256: str
    wheel_sha256: str


WINDOWS = Wheel(
    "rdkit-2026.9.3-cp315-cp315-win_amd64.whl",
    "43234286290b681449e075b068c6452afdf17913f4cceaa47e44aad6552f5c89",
    "7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871",
)
LINUX = Wheel(
    "rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl",
    "095b9ef1b4d8ed3d1adbc21eab8022023a757bd55c1e10bcda278a77cdef87e6",
    "fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5",
)
MOLSTAR = "cdbd61a535f6b6e75abc7f20f15ecb9c2f051568cb4f9aab22a4327f74f8914c"
INDEXES = {
    "js": "8e3af4be45f8f5000f8ac169d65af7a21ec48df7bca4b861bac9f9217360bde3",
    "css": "ab829cf610fe298375f5210c87a200c65f7ff636b9e03da2b526c643f6046daa",
}


def _check(data: bytes, digest: str) -> None:
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("SHA-256 divergente")


def verify_rdkit_recipe(setup: bytes, cmake: bytes, header: bytes) -> None:
    """Conferir as duas substituições literais comuns aos dois sistemas."""
    _check(setup, "25081e8c53b8788f5438e53f6b514c333ac9652bc6c96af869425819d9a388ac")
    cmake = cmake.replace(b"\r\n", b"\n")
    header = header.replace(b"\r\n", b"\n")
    _check(cmake, "e2694f818adf87319dc319361904867c5c89b8f09f35e4ddaeb6fb857962eb35")
    _check(header, "6f29429557c65d304ccf7ea3622f22ff794e2ee4bec89551bf74c553afc90c57")
    _check_replacements(setup, cmake, header)


def _check_replacements(setup: bytes, cmake: bytes, header: bytes) -> None:
    python = b"find_package(Python COMPONENTS Interpreter Development.Module Development.Embed NumPy)"
    locker = b"struct RecursiveLocker {"
    for data, pattern in ((cmake, python), (header, locker)):
        if setup.count(pattern) != 1 or pattern in data:
            raise ValueError("Rever substituição do empacotador")
    if header.count(b"struct RDKIT_SUBSTRUCTMATCH_EXPORT RecursiveLocker {") != 1:
        raise ValueError("Exportação original divergente")


def verify_rdkit(archive: bytes, published: bytes, *, windows: bool) -> None:
    pin = WINDOWS if windows else LINUX
    _check(archive, pin.archive_sha256)
    _check(published, pin.wheel_sha256)
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        if bundle.namelist() != [pin.name] or bundle.read(pin.name) != published:
            raise ValueError("Conteúdo CI e PyPI divergente")


def _source_index(mapping: bytes, read: Callable[[str], bytes]) -> bytes:
    doc = json.loads(mapping)
    rows: dict[str, str] = {}
    for source, content in zip(doc["sources"], doc["sourcesContent"], strict=True):
        if not source.startswith("../../src/"):
            continue
        path = source.removeprefix("../../")
        if path in rows:
            raise ValueError("Fonte repetida")
        if path.endswith(".jpg"):
            if content != "images/" + path.rsplit("/", 1)[1]:
                raise ValueError("Referência de imagem divergente")
            data = read(content)
        else:
            data = content.encode()
        # Identificador de objeto Git. A integridade do arquivo usa SHA-256.
        header = f"blob {len(data)}\0".encode()
        rows[path] = hashlib.sha1(header + data, usedforsecurity=False).hexdigest()
    return "".join(f"{rows[p]}  {p}\n" for p in sorted(rows)).encode()


def verify_molstar(archive: bytes) -> None:
    _check(archive, MOLSTAR)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
        def read(name: str) -> bytes:
            entry = bundle.getmember("package/build/viewer/" + name)
            if not entry.isfile():
                raise ValueError("Entrada irregular")
            stream = bundle.extractfile(entry)
            if stream is None:
                raise ValueError("Entrada sem conteúdo")
            with stream:
                return stream.read()

        for kind, digest in INDEXES.items():
            _check(_source_index(read(f"molstar.{kind}.map"), read), digest)
