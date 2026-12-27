"""Validar e preparar o smoke test RDKit fixado sem executar instaladores."""

from __future__ import annotations

import argparse
import base64
import csv
from dataclasses import dataclass
from email.message import Message
import hashlib
from http.client import HTTPResponse
import io
import tarfile
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import NoReturn
import urllib.request
from urllib.response import addinfourl
import uuid
import zipfile


MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_EXPANDED_BYTES = 512 * 1024 * 1024
MAX_MEMBER_BYTES = 128 * 1024 * 1024
MAX_MEMBERS = 20_000
MAX_COMPRESSION_RATIO = 1_000
MAX_METADATA_BYTES = 256 * 1024
MAX_RECORD_BYTES = 4 * 1024 * 1024
MAX_RESULT_BYTES = 4096


@dataclass(frozen=True)
class WheelSpec:
    platform: str
    filename: str
    sha256: str
    url: str
    python_tag: str
    package: str = "rdkit"
    version: str = "2026.9.3"


RDKIT_WHEELS = {
    "linux": WheelSpec(
        platform="linux",
        filename="rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl",
        sha256="fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5",
        python_tag="cp315-cp315-manylinux_2_28_x86_64",
        url=("https://files.pythonhosted.org/packages/99/70/6c17259f295d24c4dd446a22033aecc97daf2c0c5d128e11f0f38f892894/"
             "rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl"),
    ),
    "windows": WheelSpec(
        platform="windows",
        filename="rdkit-2026.9.3-cp315-cp315-win_amd64.whl",
        sha256="7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871",
        python_tag="cp315-cp315-win_amd64",
        url=("https://files.pythonhosted.org/packages/4e/67/a5716cb91b299bedce724ec93970f08147d89aa887b2a7975b88248bdcac/"
             "rdkit-2026.9.3-cp315-cp315-win_amd64.whl"),
    ),
}

# Dependência obrigatória do RDKit: o rdBase liga-se ao Boost.NumPy e importa o
# NumPy no arranque. Só NumPy; o Pillow serve apenas o desenho e fica de fora.
NUMPY_WHEELS = {
    "linux": WheelSpec(
        platform="linux",
        filename="numpy-2.5.5-cp315-cp315-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        sha256="9c3e1ac3cd5d3329f4d38709ff4c21f0621bbe8779c094d6de8ec8347246fcdc",
        python_tag="cp315-cp315-manylinux_2_28_x86_64",
        url=("https://files.pythonhosted.org/packages/d0/ce/ef0ca1a7dbf657a68ec52ce150cc477a7cdd8d09c7ef77662cdecbca39e4/"
             "numpy-2.5.5-cp315-cp315-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        package="numpy",
        version="2.5.5",
    ),
    "windows": WheelSpec(
        platform="windows",
        filename="numpy-2.5.5-cp315-cp315-win_amd64.whl",
        sha256="ae9cfe4e985139c5f2db69d4310de7348bd0abc02cfdc06991c4419065f6fdca",
        python_tag="cp315-cp315-win_amd64",
        url=("https://files.pythonhosted.org/packages/5a/7e/a4c5b4b30dbab285b380130dbf780bccece06de020221491058ea2c66310/"
             "numpy-2.5.5-cp315-cp315-win_amd64.whl"),
        package="numpy",
        version="2.5.5",
    ),
}
NUMPY_PROVENANCE = (
    "atestação PyPI publicada com publicador numpy/numpy-release (wheels.yml); "
    "assinatura não verificada pelo runner; hash SHA-256 fixado"
)

LINUX_IMAGE_DIGEST = "sha256:a317f896c1c13b75b473c9a430c97714fb068f85722f25ba54726719eeb380e9"
LINUX_IMAGE = "python@" + LINUX_IMAGE_DIGEST
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
PROCESS_LIMIT = 32
TMPFS_LIMIT_BYTES = 32 * 1024 * 1024
CANDIDATE_LABEL = "org.biolab.f01.smoke"
WALL_TIMEOUT_SECONDS = 45
WINDOWS_VOLUME_LIMIT_BYTES = 1024 * 1024 * 1024
RESULT_MARKER = "F01_RDKIT_RESULT="
# rdBase.rdkitVersion usa o mês com dois dígitos; a versão PyPI não.
RDKIT_RUNTIME_VERSION = "2026.09.3"
# O docker cp não lê tmpfs, por isso o resultado Linux sai pelo stdout, num log limitado.
LINUX_LOG_OPTIONS = {"max-size": "65536", "max-file": "1"}
# As wheels PyPI fixadas não têm atestação do publicador. O proprietário aceitou
# esta limitação, ficheiro a ficheiro, em regime de smoke tests F01.2 assistidos
# (AGENTS.md, 2026-12-26). Não é verificação de proveniência: o resultado de cada
# smoke regista a limitação. "verified" fica reservado a uma atestação real.
RDKIT_PROVENANCE_GATE = "owner-accepted-unattested"
PROVENANCE_GATES_ALLOWING_SMOKE = frozenset({"verified", "owner-accepted-unattested"})
UNATTESTED_LIMITATION = (
    "wheel PyPI sem atestação do publicador; hash SHA-256 fixado e origem oficial; "
    "aceite pelo proprietário em regime de smoke tests F01.2 assistidos (não independente)"
)
NPM_UNATTESTED_LIMITATION = (
    "tarballs npm sem atestação de proveniência; SHA-256 e integridade sha512 do registo "
    "fixados; aceite pelo proprietário em regime de smoke tests F01.2 assistidos "
    "(não independente)"
)


# OpenMM 8.6.1 só publica wheels PyPI até cp314; o runtime OpenMM é CPython 3.14.11.
# As wheels foram publicadas manualmente com Twine e não têm atestação do publicador.
# O proprietário aceitou essa limitação para as duas wheels fixadas (cartão de
# 2026-12-26 19:07 UTC, regime de smoke tests F01.2 assistidos). Não é verificação.
OPENMM_PROVENANCE_GATE = "owner-accepted-unattested"
OPENMM_WHEELS = {
    "linux": WheelSpec(
        platform="linux",
        filename="openmm-8.6.1-cp314-cp314-manylinux_2_34_x86_64.whl",
        sha256="85fa5b75a16f57b3a6d98341653071f0fce1ae7b0864d99e4b0b6daf36aa1ae2",
        python_tag="cp314-cp314-manylinux_2_34_x86_64",
        url=("https://files.pythonhosted.org/packages/b8/4f/19380624c65ccc5a9f0b8baf2ef006833b8852a71fbb46a5bde5408ff3f5/"
             "openmm-8.6.1-cp314-cp314-manylinux_2_34_x86_64.whl"),
        package="OpenMM",
        version="8.6.1",
    ),
    "windows": WheelSpec(
        platform="windows",
        filename="openmm-8.6.1-cp314-cp314-win_amd64.whl",
        sha256="291e40e9977e4c02c116d91d6dae586a8668135f3dece50a682c47b129b2cc8c",
        python_tag="cp314-cp314-win_amd64",
        url=("https://files.pythonhosted.org/packages/c6/87/96dc1d1af72e8de758ca7fc26d8f0d0482b580c99399a02160da5626b344/"
             "openmm-8.6.1-cp314-cp314-win_amd64.whl"),
        package="OpenMM",
        version="8.6.1",
    ),
}
NUMPY_CP314_WHEELS = {
    "linux": WheelSpec(
        platform="linux",
        filename="numpy-2.5.5-cp314-cp314-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        sha256="c48960d420e90cf305cb1fde0d4e6082cc90512cda87a9acf0b6e04e91cf4abe",
        python_tag="cp314-cp314-manylinux_2_28_x86_64",
        url=("https://files.pythonhosted.org/packages/a4/1f/fcdce1061fba2bfb2e9bfda01fbd8132d5f7522a4f7c8e2b2f629d54ee38/"
             "numpy-2.5.5-cp314-cp314-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        package="numpy",
        version="2.5.5",
    ),
    "windows": WheelSpec(
        platform="windows",
        filename="numpy-2.5.5-cp314-cp314-win_amd64.whl",
        sha256="20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710",
        python_tag="cp314-cp314-win_amd64",
        url=("https://files.pythonhosted.org/packages/74/e2/494516771374b43060c1b778b371cba53d576abd3aee1275eecd73896e3b/"
             "numpy-2.5.5-cp314-cp314-win_amd64.whl"),
        package="numpy",
        version="2.5.5",
    ),
}
OPENMM_LINUX_IMAGE_DIGEST = "sha256:1a2244eb9c1f40330594e20bc12c862ec8c3aba4ad6f8d027305f24e5330f561"


@dataclass(frozen=True)
class TarballSpec:
    """Tarball npm fixado por SHA-256 e pela integridade sha512 do registo."""

    platform: str
    filename: str
    sha256: str
    integrity: str
    url: str
    package: str
    version: str


def _npm_spec(platform: str, package: str, version: str, sha256: str, integrity: str) -> TarballSpec:
    filename = f"{package}-{version}.tgz"
    return TarballSpec(
        platform=platform, filename=filename, sha256=sha256, integrity=integrity,
        url=f"https://registry.npmjs.org/{package}/-/{filename}", package=package, version=version,
    )


# Mol* 5.13.1 e tslib 2.8.1 do registo npm, sem atestação de proveniência. O
# proprietário aceitou essa limitação para os dois tarballs (cartão de 2026-12-26
# 21:06 UTC, regime de smoke tests F01.2 assistidos). Não é verificação.
MOLSTAR_PROVENANCE_GATE = "owner-accepted-unattested"
_MOLSTAR = ("molstar", "5.13.1",
            "08e9292fb427bbebe9e1ecaef9e1b1066e2323dc4327e83692c4a5c3f14fff4e",
            "sha512-iExD98bJN2P4JK6+pVMwdJlPePldBH8oNT0pZhs8ucxOp086NU2b/gThKwYMC3SWkdmv++a1g4fGwKfu4Glx1w==")
_TSLIB = ("tslib", "2.8.1",
          "66f635d5eeabae44807534976913a102cf615b9a045368359c9f79ae6ee2119e",
          "sha512-oJFu94HQb+KVduSUQL7wnpmqnfmLsOA/nAh6b6EH0wCEoK0/mPeXU6c3wKDV83MkOuHPRHtSXKKU99IBazS/2w==")
MOLSTAR_TARBALLS = {platform: _npm_spec(platform, *_MOLSTAR) for platform in ("linux", "windows")}
TSLIB_TARBALLS = {platform: _npm_spec(platform, *_TSLIB) for platform in ("linux", "windows")}
# Node 22.24.0: imagem Docker oficial no Linux; no Windows, o node.exe do runner com o
# SHA-256 publicado em nodejs.org (WINDOWS_NODE_SHA256 em f01_sandbox).
MOLSTAR_LINUX_IMAGE_DIGEST = "sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e"
NODE_RUNTIME_VERSION = "v22.24.0"
# --preserve-symlinks: o require() não resolve o caminho real componente a componente.
# No Windows, esse lstat chega à raiz do VHDX, que o AppContainer não pode ler (EPERM
# no run 52035156514). A árvore do candidato não tem ligações (tree_digest recusa-as).
NODE_FLAGS = ("--disable-wasm-trap-handler", "--preserve-symlinks")
# Só se instala o fecho estático de require() dos quatro módulos usados, mais o
# package.json e a LICENSE. O fecho é lido como texto, sem executar código.
MOLSTAR_ENTRY_MODULES = (
    "lib/commonjs/mol-io/reader/cif.js",
    "lib/commonjs/mol-model-formats/structure/mmcif.js",
    "lib/commonjs/mol-model/structure.js",
    "lib/commonjs/mol-task/index.js",
)
MOLSTAR_SUBSET_FILES = 299
MOLSTAR_SUBSET_SHA256 = "c8fc3d8b834bda0f3a1c30efb2eb280479693e55216ee3669452de385c8a82ab"
MOLSTAR_SUBSET_RULE = (
    "package.json, LICENSE e o fecho de require() literais relativos dos módulos de entrada; "
    "único require externo permitido: tslib"
)
_REQUIRE_PATTERN = re.compile(r"""require\(\s*["']([^"']+)["']\s*\)""")


@dataclass(frozen=True)
class CandidateProfile:
    key: str
    label: str
    requirement: str
    wheels: dict
    dependencies: dict
    dist_info: str
    runtime_version: str
    linux_image_digest: str
    entrypoint: str
    windows_dll_dirs: tuple
    operation: str
    kind: str = "wheel"
    image_repository: str = "python"

    @property
    def provenance_gate(self) -> str:
        return {
            "rdkit": RDKIT_PROVENANCE_GATE,
            "openmm": OPENMM_PROVENANCE_GATE,
            "molstar": MOLSTAR_PROVENANCE_GATE,
        }[self.key]

    @property
    def linux_image(self) -> str:
        return self.image_repository + "@" + self.linux_image_digest

    @property
    def guard_relative(self) -> str:
        if self.kind == "npm":
            return "node_modules/molstar/package.json"
        return self.dist_info + "/METADATA"


PROFILES = {
    "rdkit": CandidateProfile(
        key="rdkit", label="rdkit-2026.9.3", requirement="rdkit==2026.9.3",
        wheels=RDKIT_WHEELS, dependencies=NUMPY_WHEELS,
        dist_info="rdkit-2026.9.3.dist-info", runtime_version="3.15.3",
        linux_image_digest=LINUX_IMAGE_DIGEST, entrypoint="/usr/local/bin/python3.15",
        windows_dll_dirs=("rdkit.libs",),
        operation="parse synthetic ethanol SMILES CCO; formula C2H6O; 3 atoms",
    ),
    "openmm": CandidateProfile(
        key="openmm", label="openmm-8.6.1", requirement="openmm==8.6.1",
        wheels=OPENMM_WHEELS, dependencies=NUMPY_CP314_WHEELS,
        dist_info="openmm-8.6.1.dist-info", runtime_version="3.14.11",
        linux_image_digest=OPENMM_LINUX_IMAGE_DIGEST, entrypoint="/usr/local/bin/python3.14",
        windows_dll_dirs=(),
        operation=(
            "Reference platform; two abstract unit-mass particles with one harmonic bond "
            "(r0=0.1 nm, k=1000 kJ/mol/nm^2) started at 0.12 nm; potential 0.2 kJ/mol; "
            "10 Verlet steps of 1 fs"
        ),
    ),
    "molstar": CandidateProfile(
        key="molstar", label="molstar-5.13.1", requirement="molstar@5.13.1",
        wheels=MOLSTAR_TARBALLS, dependencies=TSLIB_TARBALLS,
        dist_info="node_modules/molstar", runtime_version="3.15.3",
        linux_image_digest=MOLSTAR_LINUX_IMAGE_DIGEST, entrypoint="/usr/local/bin/node",
        windows_dll_dirs=(),
        operation=(
            "Node v22.24.0; Mol* lib/commonjs mmCIF reader, trajectory and Structure.ofModel "
            "on a synthetic 3-atom block (C, C, O; component UNL); no viewer, WebGL or DOM"
        ),
        kind="npm", image_repository="node",
    ),
}


def _profile(candidate: str) -> CandidateProfile:
    if candidate not in PROFILES:
        raise ArtifactError("candidato fora da allowlist F01.2")
    return PROFILES[candidate]


def _profile_for_spec(spec: WheelSpec | TarballSpec) -> CandidateProfile:
    for profile in PROFILES.values():
        if profile.wheels.get(spec.platform) == spec:
            return profile
    # Especificações sintéticas dos testes seguem o perfil RDKit.
    if spec.package == "rdkit":
        return PROFILES["rdkit"]
    raise ArtifactError("especificação fora dos candidatos fixados")


class ArtifactError(ValueError):
    """The input wheel is not the fixed, structurally valid artifact."""


class _RejectHttpRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: HTTPResponse,
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> NoReturn:
        raise ArtifactError("redirecionamento HTTP não permitido")


def _open_without_redirects(
    request: urllib.request.Request,
    timeout: int,
) -> addinfourl:
    opener = urllib.request.build_opener(_RejectHttpRedirects())
    return opener.open(request, timeout=timeout)


def _safe_member_path(raw_name: str) -> tuple[PurePosixPath, bool]:
    if not raw_name or "\x00" in raw_name or "\\" in raw_name or ":" in raw_name:
        raise ArtifactError("wheel contém um caminho não portátil")
    if raw_name.startswith("/"):
        raise ArtifactError("wheel contém um caminho absoluto")
    is_directory = raw_name.endswith("/")
    body = raw_name[:-1] if is_directory else raw_name
    pieces = body.split("/")
    if len(raw_name) > 2048 or len(pieces) > 32 or any(len(piece) > 255 for piece in pieces):
        raise ArtifactError("wheel contém um caminho excessivamente longo")
    reserved_windows_names = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    if any(
        piece in {"", ".", ".."}
        or piece.endswith((".", " "))
        or any(ord(character) < 32 or ord(character) == 127 for character in piece)
        or piece.split(".", 1)[0].upper() in reserved_windows_names
        or re.fullmatch(r"(?:COM|LPT)(?:[1-9]|[¹²³])", piece.split(".", 1)[0], re.IGNORECASE)
        for piece in pieces
    ):
        raise ArtifactError("wheel contém segmentos de caminho inválidos")
    path = PurePosixPath(*pieces)
    if path.is_absolute() or path.drive:
        raise ArtifactError("wheel contém um caminho absoluto")
    return path, is_directory


def _metadata_fields(content: bytes) -> dict[str, list[str]]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ArtifactError("metadata do wheel não é UTF-8") from error
    fields: dict[str, list[str]] = {}
    for line in text.splitlines():
        if not line or line[:1].isspace() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields.setdefault(key.casefold(), []).append(value.strip())
    return fields


def _read_record(
    archive: zipfile.ZipFile, record_name: str,
) -> dict[str, tuple[str, str, str]]:
    info = archive.getinfo(record_name)
    if info.file_size > MAX_RECORD_BYTES:
        raise ArtifactError("RECORD excede o limite")
    try:
        raw_record = archive.read(record_name)
    except (KeyError, OSError, zipfile.BadZipFile) as error:
        raise ArtifactError("wheel sem RECORD legível") from error
    try:
        rows = csv.reader(io.StringIO(raw_record.decode("utf-8"), newline=""), strict=True)
        parsed: dict[str, tuple[str, str, str]] = {}
        for row in rows:
            if len(row) != 3 or row[0] in parsed:
                raise ArtifactError("wheel contém RECORD inválido")
            _safe_member_path(row[0])
            if row[1]:
                algorithm, separator, encoded_digest = row[1].partition("=")
                if not separator:
                    raise ArtifactError("wheel contém hash RECORD malformado")
            else:
                algorithm, encoded_digest = "", ""
            parsed[row[0]] = (algorithm, encoded_digest, row[2])
    except (UnicodeDecodeError, csv.Error) as error:
        raise ArtifactError("wheel contém RECORD inválido") from error
    return parsed


def inspect_wheel(archive_path: Path, spec: WheelSpec) -> tuple[int, int]:
    if not archive_path.is_file() or archive_path.is_symlink():
        raise ArtifactError("artefacto não é um ficheiro regular")
    archive_size = archive_path.stat().st_size
    if not 0 < archive_size <= MAX_ARCHIVE_BYTES:
        raise ArtifactError("tamanho comprimido do wheel fora do limite")
    digest = hashlib.sha256()
    try:
        with archive_path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as error:
        raise ArtifactError("não foi possível ler o wheel") from error
    if digest.hexdigest() != spec.sha256:
        raise ArtifactError("SHA-256 do wheel diverge do artefacto aprovado")
    if archive_path.name != spec.filename:
        raise ArtifactError("nome do wheel diverge do artefacto aprovado")

    try:
        with zipfile.ZipFile(archive_path) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_MEMBERS:
                raise ArtifactError("wheel vazio ou com demasiados membros")
            regular_names: set[str] = set()
            folded_names: set[str] = set()
            total_expanded = 0
            for info in infos:
                path, is_directory = _safe_member_path(info.filename)
                folded = path.as_posix().casefold()
                if folded in folded_names:
                    raise ArtifactError("wheel contém caminhos duplicados")
                folded_names.add(folded)
                mode = (info.external_attr >> 16) & 0xFFFF
                file_type = stat.S_IFMT(mode)
                if file_type == stat.S_IFLNK or (file_type not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ArtifactError("wheel contém um membro especial")
                if (is_directory and file_type == stat.S_IFREG
                        or not is_directory and file_type == stat.S_IFDIR):
                    raise ArtifactError("tipo de membro ZIP diverge do caminho")
                if info.flag_bits & 0x1:
                    raise ArtifactError("wheel contém membros cifrados")
                if info.file_size < 0 or info.file_size > MAX_MEMBER_BYTES:
                    raise ArtifactError("membro do wheel excede o limite")
                if not is_directory:
                    if info.file_size and not info.compress_size:
                        raise ArtifactError("wheel contém compressão inválida")
                    if (info.file_size and
                            info.file_size > info.compress_size * MAX_COMPRESSION_RATIO):
                        raise ArtifactError("wheel excede a razão de compressão permitida")
                    regular_names.add(info.filename)
                    total_expanded += info.file_size
            if total_expanded > MAX_EXPANDED_BYTES:
                raise ArtifactError("conteúdo expandido do wheel excede o limite")

            metadata_names = [
                name for name in regular_names if name.endswith(".dist-info/METADATA")
            ]
            wheel_names = [
                name for name in regular_names if name.endswith(".dist-info/WHEEL")
            ]
            record_names = [
                name for name in regular_names if name.endswith(".dist-info/RECORD")
            ]
            if any(len(names) != 1 for names in (metadata_names, wheel_names, record_names)):
                raise ArtifactError("wheel tem metadata ou RECORD ambíguo")
            metadata_name, wheel_name, record_name = (
                metadata_names[0], wheel_names[0], record_names[0]
            )
            if not (metadata_name.rsplit("/", 1)[0] == wheel_name.rsplit("/", 1)[0]
                    == record_name.rsplit("/", 1)[0]):
                raise ArtifactError("ficheiros dist-info não pertencem ao mesmo diretório")
            if (archive.getinfo(metadata_name).file_size > MAX_METADATA_BYTES
                    or archive.getinfo(wheel_name).file_size > MAX_METADATA_BYTES):
                raise ArtifactError("metadata do wheel excede o limite")
            metadata = _metadata_fields(archive.read(metadata_name))
            wheel = _metadata_fields(archive.read(wheel_name))
            if metadata.get("name") != [spec.package] or metadata.get("version") != [spec.version]:
                raise ArtifactError("identidade do pacote no wheel diverge do artefacto aprovado")
            if wheel.get("root-is-purelib") != ["false"]:
                raise ArtifactError("wheel nativo não declara Root-Is-Purelib: false")
            if spec.python_tag not in wheel.get("tag", []):
                raise ArtifactError("tag Python no wheel diverge do artefacto aprovado")

            record = _read_record(archive, record_name)
            if set(record) != regular_names:
                raise ArtifactError("RECORD não enumera exatamente os ficheiros do wheel")
            for info in infos:
                if info.is_dir():
                    continue
                algorithm, encoded_digest, size_text = record[info.filename]
                if info.filename == record_name:
                    if algorithm or encoded_digest:
                        raise ArtifactError("RECORD tem digest próprio inesperado")
                    if size_text:
                        raise ArtifactError("RECORD tem tamanho próprio inesperado")
                    continue
                if algorithm != "sha256" or not re.fullmatch(r"[A-Za-z0-9_-]+", encoded_digest):
                    raise ArtifactError("RECORD contém algoritmo ou digest não permitido")
                try:
                    digest = hashlib.sha256()
                    size = 0
                    with archive.open(info.filename) as member:
                        for block in iter(lambda: member.read(1024 * 1024), b""):
                            digest.update(block)
                            size += len(block)
                except (OSError, zipfile.BadZipFile) as error:
                    raise ArtifactError("membro do wheel não pôde ser descodificado") from error
                expected_encoded = base64.urlsafe_b64encode(digest.digest()).decode("ascii").rstrip("=")
                if encoded_digest != expected_encoded:
                    raise ArtifactError("digest RECORD de um membro não confere")
                if not size_text.isdecimal() or int(size_text) != info.file_size or size != info.file_size:
                    raise ArtifactError("tamanho RECORD de um membro não confere")
            return archive_size, total_expanded
    except (OSError, zipfile.BadZipFile, RuntimeError) as error:
        if isinstance(error, ArtifactError):
            raise
        raise ArtifactError("wheel ZIP inválido") from error


def extract_wheel(archive_path: Path, destination: Path, spec: WheelSpec) -> tuple[int, int]:
    archive_size, expanded_size = inspect_wheel(archive_path, spec)
    parent = destination.parent
    if (destination.exists() or destination.is_symlink() or not parent.is_dir()
            or parent.is_symlink()):
        raise ArtifactError("destino de extração já existe")
    destination.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for info in archive.infolist():
                relative, is_directory = _safe_member_path(info.filename)
                target = destination.joinpath(*relative.parts)
                if is_directory:
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                mode = (info.external_attr >> 16) & 0o777
                with archive.open(info, "r") as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                if mode:
                    target.chmod(mode & 0o555)
        return archive_size, expanded_size
    except Exception as error:
        shutil.rmtree(destination, ignore_errors=True)
        if isinstance(error, ArtifactError):
            raise
        raise ArtifactError("extração segura do wheel falhou") from error


def _tarball_members(archive_path: Path, spec: TarballSpec) -> list[tuple[tarfile.TarInfo, PurePosixPath]]:
    archive_size = archive_path.stat().st_size
    if not 0 < archive_size <= MAX_ARCHIVE_BYTES or archive_path.name != spec.filename:
        raise ArtifactError("tarball fora do tamanho ou nome fixados")
    content = archive_path.read_bytes()
    if hashlib.sha256(content).hexdigest() != spec.sha256:
        raise ArtifactError("tarball não corresponde ao SHA-256 fixado")
    algorithm, _, encoded = spec.integrity.partition("-")
    if algorithm != "sha512" or base64.b64decode(encoded, validate=True) != hashlib.sha512(content).digest():
        raise ArtifactError("tarball não corresponde à integridade sha512 do registo")
    members: list[tuple[tarfile.TarInfo, PurePosixPath]] = []
    seen: set[str] = set()
    expanded = 0
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            for info in archive:
                if len(members) >= MAX_MEMBERS:
                    raise ArtifactError("tarball contém demasiadas entradas")
                if not (info.isfile() or info.isdir()):
                    raise ArtifactError("tarball contém entrada que não é ficheiro nem diretório")
                relative, _ = _safe_member_path(info.name + ("/" if info.isdir() and not info.name.endswith("/") else ""))
                if relative.parts[0] != "package" or len(relative.parts) < 2 and info.isfile():
                    raise ArtifactError("tarball npm fora do prefixo package/")
                key = relative.as_posix().casefold()
                if key in seen:
                    raise ArtifactError("tarball contém caminhos duplicados")
                seen.add(key)
                if info.isfile():
                    if info.size > MAX_MEMBER_BYTES:
                        raise ArtifactError("membro do tarball excede o limite")
                    expanded += info.size
                    if expanded > MAX_EXPANDED_BYTES:
                        raise ArtifactError("tarball excede o limite expandido")
                members.append((info, relative))
    except tarfile.TarError as error:
        raise ArtifactError("tarball npm inválido") from error
    if expanded > archive_size * MAX_COMPRESSION_RATIO:
        raise ArtifactError("taxa de compressão do tarball excede o limite")
    return members


def inspect_tarball(archive_path: Path, spec: TarballSpec) -> tuple[int, int]:
    members = _tarball_members(archive_path, spec)
    manifests = [info for info, relative in members if relative.as_posix() == "package/package.json"]
    if len(manifests) != 1 or manifests[0].size > MAX_METADATA_BYTES:
        raise ArtifactError("tarball npm sem package.json único")
    with tarfile.open(archive_path, mode="r:gz") as archive:
        stream = archive.extractfile(manifests[0].name)
        if stream is None:
            raise ArtifactError("package.json ilegível")
        try:
            manifest = json.loads(stream.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ArtifactError("package.json não é JSON UTF-8") from error
    if (not isinstance(manifest, dict) or manifest.get("name") != spec.package
            or manifest.get("version") != spec.version):
        raise ArtifactError("package.json diverge do pacote e versão fixados")
    return archive_path.stat().st_size, sum(info.size for info, _ in members if info.isfile())


def extract_tarball(archive_path: Path, destination: Path, spec: TarballSpec) -> tuple[int, int]:
    """Extrai package/ para destination, só com ficheiros e diretórios regulares."""
    archive_size, expanded_size = inspect_tarball(archive_path, spec)
    members = _tarball_members(archive_path, spec)
    parent = destination.parent
    if (destination.exists() or destination.is_symlink() or not parent.is_dir()
            or parent.is_symlink()):
        raise ArtifactError("destino de extração já existe")
    destination.mkdir()
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            for info, relative in members:
                target = destination.joinpath(*relative.parts[1:])
                if info.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(info)
                if source is None:
                    raise ArtifactError("membro do tarball ilegível")
                with source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                target.chmod(0o444)
        return archive_size, expanded_size
    except Exception as error:
        shutil.rmtree(destination, ignore_errors=True)
        if isinstance(error, ArtifactError):
            raise
        raise ArtifactError("extração segura do tarball falhou") from error


def tree_digest(root: Path) -> tuple[str, int]:
    if root.is_symlink() or not root.is_dir():
        raise ArtifactError("árvore para hashing não é um diretório regular")
    digest = hashlib.sha256()
    total = 0
    entries = 0
    files = 0
    paths = sorted(root.rglob("*"), key=lambda path: path.relative_to(root).as_posix())
    if len(paths) > MAX_MEMBERS * 2:
        raise ArtifactError("árvore para hashing contém demasiadas entradas")
    for path in paths:
        entries += 1
        if entries > MAX_MEMBERS * 2:
            raise ArtifactError("árvore para hashing contém demasiadas entradas")
        metadata = path.lstat()
        relative = path.relative_to(root).as_posix()
        attributes = getattr(metadata, "st_file_attributes", 0)
        if path.is_symlink() or attributes & 0x400:
            raise ArtifactError("árvore para hashing contém symlink")
        if path.is_dir():
            if not stat.S_ISDIR(metadata.st_mode):
                raise ArtifactError("árvore para hashing contém diretório não regular")
            digest.update(b"D\0" + relative.encode("utf-8") + b"\0")
            continue
        if not path.is_file() or not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise ArtifactError("árvore para hashing contém ficheiro não regular")
        files += 1
        if files > MAX_MEMBERS:
            raise ArtifactError("árvore para hashing contém demasiados ficheiros")
        digest.update(b"F\0" + relative.encode("utf-8") + b"\0")
        digest.update(metadata.st_size.to_bytes(8, "big"))
        total += metadata.st_size
        if total > MAX_EXPANDED_BYTES:
            raise ArtifactError("árvore para hashing excede o limite expandido")
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    return digest.hexdigest(), total


OPENMM_PROBE_BODY = '''import openmm
from openmm import unit
if (openmm.version.short_version != "8.6.1"
        or openmm.version.git_revision != "b399af4725573963b46d6c1083fdcf7a37615857"):
    raise SystemExit("OpenMM version mismatch")
system = openmm.System()
system.addParticle(1.0)
system.addParticle(1.0)
bond = openmm.HarmonicBondForce()
bond.addBond(0, 1, 0.1, 1000.0)
system.addForce(bond)
integrator = openmm.VerletIntegrator(0.001)
platform = openmm.Platform.getPlatformByName("Reference")
context = openmm.Context(system, integrator, platform)
context.setPositions([openmm.Vec3(0.0, 0.0, 0.0), openmm.Vec3(0.12, 0.0, 0.0)])
kj = unit.kilojoule_per_mole
initial = context.getState(getEnergy=True)
potential = initial.getPotentialEnergy().value_in_unit(kj)
if abs(potential - 0.2) > 1e-9:
    raise SystemExit("synthetic potential mismatch")
integrator.step(10)
final = context.getState(getEnergy=True)
total_before = potential + initial.getKineticEnergy().value_in_unit(kj)
total_after = (final.getPotentialEnergy().value_in_unit(kj)
    + final.getKineticEnergy().value_in_unit(kj))
if not abs(total_after - total_before) < 1e-3:
    raise SystemExit("synthetic energy drift")
result = {"candidate": "openmm", "version": openmm.version.short_version,
    "python_version": sys.version.split()[0],
    "platform": context.getPlatform().getName(), "synthetic_particles": system.getNumParticles(),
    "synthetic_potential_kj_mol": round(potential, 9), "synthetic_steps": 10,
    "network_blocked": network_blocked,'''
OPENMM_REVISION = "b399af4725573963b46d6c1083fdcf7a37615857"


def rdkit_probe_code(candidate_path: str) -> str:
    return smoke_probe_code(candidate_path, "rdkit")


SYNTHETIC_MMCIF = """data_F01_SYNTHETIC
loop_
_atom_site.group_PDB
_atom_site.id
_atom_site.type_symbol
_atom_site.label_atom_id
_atom_site.label_comp_id
_atom_site.label_asym_id
_atom_site.label_entity_id
_atom_site.label_seq_id
_atom_site.Cartn_x
_atom_site.Cartn_y
_atom_site.Cartn_z
_atom_site.auth_asym_id
_atom_site.pdbx_PDB_model_num
HETATM 1 C C1 UNL A 1 . 0.000 0.000 0.000 A 1
HETATM 2 C C2 UNL A 1 . 1.500 0.000 0.000 A 1
HETATM 3 O O1 UNL A 1 . 2.000 1.400 0.000 A 1
"""


def molstar_node_probe(candidate_path: str) -> str:
    """Sonda Node do Mol*: leitor mmCIF e modelo, sem visualizador, WebGL nem DOM."""
    if not candidate_path or "\n" in candidate_path or "\r" in candidate_path:
        raise ArtifactError("caminho do candidato inválido")
    return f"""'use strict';
const started = process.hrtime.bigint();
const fs = require('fs');
const path = require('path');
const net = require('net');
const crypto = require('crypto');
const candidate = {json.dumps(candidate_path)};
const fail = (message) => {{ process.stderr.write(String(message).slice(0, 300) + '\\n'); process.exit(3); }};
const guard = path.join(candidate, 'node_modules', 'molstar', 'package.json');
const digest = () => crypto.createHash('sha256').update(fs.readFileSync(guard)).digest('hex');
const before = digest();
let wrote = false;
try {{ fs.appendFileSync(guard, 'tamper'); wrote = true; }} catch (error) {{}}
if (wrote) fail('guard write succeeded');
if (digest() !== before) fail('read-only artifact changed');
const blocked = (error) => process.platform === 'win32'
  ? error.code === 'EACCES'
  : error.code === 'ENETUNREACH' || error.code === 'EHOSTUNREACH';
let networkDetail = 'timeout';
const probeNetwork = () => new Promise((resolve) => {{
  const socket = net.connect({{ host: '1.1.1.1', port: 443 }});
  const timer = setTimeout(() => {{ socket.destroy(); resolve(false); }}, 1000);
  socket.once('connect', () => {{ clearTimeout(timer); networkDetail = 'connected'; socket.destroy(); resolve(false); }});
  socket.once('error', (error) => {{ clearTimeout(timer); networkDetail = String(error.code); resolve(blocked(error)); }});
}});
const treeBytes = (root) => {{
  let total = 0;
  for (const entry of fs.readdirSync(root, {{ withFileTypes: true }})) {{
    const target = path.join(root, entry.name);
    if (entry.isDirectory()) total += treeBytes(target);
    else if (entry.isFile()) total += fs.statSync(target).size;
    else fail('unexpected tree entry');
  }}
  return total;
}};
(async () => {{
  if (!(await probeNetwork())) fail('network was reachable (' + networkDetail + ')');
  const manifest = JSON.parse(fs.readFileSync(guard, 'utf8'));
  if (manifest.name !== 'molstar' || manifest.version !== '5.13.1') fail('Mol* version mismatch');
  const lib = path.join(candidate, 'node_modules', 'molstar', 'lib', 'commonjs');
  const {{ CIF }} = require(path.join(lib, 'mol-io', 'reader', 'cif.js'));
  const {{ trajectoryFromMmCIF }} = require(path.join(lib, 'mol-model-formats', 'structure', 'mmcif.js'));
  const {{ Structure }} = require(path.join(lib, 'mol-model', 'structure.js'));
  const {{ Task }} = require(path.join(lib, 'mol-task', 'index.js'));
  const parsed = await CIF.parseText({json.dumps(SYNTHETIC_MMCIF)}).run();
  if (parsed.isError) fail('synthetic mmCIF parse failed');
  const trajectory = await trajectoryFromMmCIF(parsed.result.blocks[0], parsed.result).run();
  const frame = trajectory.getFrameAtIndex(0);
  const model = Task.is(frame) ? await frame.run() : frame;
  const structure = Structure.ofModel(model);
  const atoms = model.atomicHierarchy.atoms;
  const symbols = [];
  for (let index = 0; index < atoms._rowCount; index++) symbols.push(String(atoms.type_symbol.value(index)));
  if (trajectory.frameCount !== 1 || atoms._rowCount !== 3 || structure.elementCount !== 3
      || symbols.join(',') !== 'C,C,O') fail('synthetic structure mismatch');
  const cpu = process.cpuUsage();
  const result = {{
    candidate: 'molstar', version: manifest.version, node_version: process.version,
    synthetic_atoms: atoms._rowCount, synthetic_elements: symbols.join(','),
    structure_elements: structure.elementCount, network_blocked: true,
    candidate_tree_bytes: treeBytes(candidate),
    elapsed_ms: Math.max(1, Math.round(Number(process.hrtime.bigint() - started) / 1e6)),
    cpu_seconds: (cpu.user + cpu.system) / 1e6,
    peak_working_set_bytes: process.resourceUsage().maxRSS * 1024,
  }};
  const encoded = JSON.stringify(result);
  if (encoded.length > {MAX_RESULT_BYTES}) fail('result exceeded the fixed limit');
  process.stdout.write({json.dumps(RESULT_MARKER)} + encoded + '\\n');
}})().catch((error) => fail(String((error && error.stack) || error).split('\\n')[0]));
"""


def _molstar_windows_wrapper(candidate_path: str) -> str:
    # No AppContainer, CreatePipe é negado: o Node herda os handles do log do probe.
    script = molstar_node_probe(candidate_path)
    return f'''import subprocess, sys
from pathlib import Path
candidate = Path({candidate_path!r})
node = candidate.parent / "runtime" / "node.exe"
sys.stdout.flush()
sys.stderr.flush()
completed = subprocess.run(
    [str(node), *{NODE_FLAGS!r}, "-e", {script!r}],
    stdout=sys.stdout, stderr=sys.stderr, timeout=40, close_fds=True, cwd=str(candidate),
)
raise SystemExit(completed.returncode)
'''


def smoke_probe_code(candidate_path: str, candidate: str = "rdkit") -> str:
    profile = _profile(candidate)
    if profile.kind == "npm":
        return _molstar_windows_wrapper(candidate_path)
    if not candidate_path or "\n" in candidate_path or "\r" in candidate_path:
        raise ArtifactError("caminho do candidato inválido")
    candidate_literal = repr(candidate_path)
    code = f'''import ctypes, errno, hashlib, json, os, socket, sys, time
from pathlib import Path
started = time.monotonic()
sys.path.insert(0, {candidate_literal})
candidate = Path({candidate_literal})
result_path = os.environ.get("F01_RESULT_PATH")
result_fd = None
if result_path:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    result_fd = os.open(result_path, flags, 0o600)
guard = candidate / "{profile.dist_info}" / "METADATA"
guard_before = hashlib.sha256(guard.read_bytes()).hexdigest()
try:
    with guard.open("ab") as stream:
        stream.write(b"tamper")
    raise SystemExit("guard write succeeded")
except OSError:
    pass
if hashlib.sha256(guard.read_bytes()).hexdigest() != guard_before:
    raise SystemExit("read-only artifact changed")
network_blocked = False
try:
    socket.create_connection(("1.1.1.1", 443), timeout=1).close()
except OSError as error:
    if os.name == "nt":
        network_blocked = getattr(error, "winerror", None) == 10013
    else:
        network_blocked = error.errno in {{errno.ENETUNREACH, errno.EHOSTUNREACH}}
if not network_blocked:
    raise SystemExit("network was reachable")
import numpy
if numpy.__version__ != "2.5.5":
    raise SystemExit("NumPy version mismatch")
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors
mol = Chem.MolFromSmiles("CCO")
if mol is None or mol.GetNumAtoms() != 3:
    raise SystemExit("synthetic molecule parse failed")
formula = rdMolDescriptors.CalcMolFormula(mol)
if formula != "C2H6O":
    raise SystemExit("synthetic formula mismatch")
if rdBase.rdkitVersion != {RDKIT_RUNTIME_VERSION!r}:
    raise SystemExit("RDKit version mismatch")
result = {{"candidate": "rdkit", "version": rdBase.rdkitVersion,
    "python_version": sys.version.split()[0],
    "synthetic_atoms": mol.GetNumAtoms(), "synthetic_formula": formula,
    "network_blocked": network_blocked,
    "candidate_tree_bytes": sum(p.stat().st_size for p in candidate.rglob("*") if p.is_file()),
    "elapsed_ms": int((time.monotonic() - started) * 1000),
    "cpu_seconds": time.process_time()}}
if os.name == "nt":
    import ctypes.wintypes as wintypes
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_process_memory_info = psapi.GetProcessMemoryInfo
    get_process_memory_info.argtypes = [wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
    get_process_memory_info.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    if not get_process_memory_info(kernel.GetCurrentProcess(),
            ctypes.byref(counters), counters.cb):
        raise SystemExit("memory metrics unavailable")
    result["peak_working_set_bytes"] = counters.PeakWorkingSetSize
    result["peak_commit_bytes"] = counters.PeakPagefileUsage
else:
    import resource
    result["peak_working_set_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
encoded = json.dumps(result, sort_keys=True).encode("ascii")
if len(encoded) > {MAX_RESULT_BYTES}:
    raise SystemExit("result exceeded the fixed limit")
if result_fd is None:
    print({RESULT_MARKER!r} + encoded.decode("ascii"))
else:
    os.write(result_fd, encoded)
    os.close(result_fd)
'''
    if profile.key == "openmm":
        start = code.index("from rdkit import Chem, rdBase\n")
        marker = '    "network_blocked": network_blocked,\n'
        end = code.index(marker, start) + len(marker)
        code = code[:start] + OPENMM_PROBE_BODY + "\n" + code[end:]
    return code


def _require_github_smoke_gate(environment: dict[str, str] | None = None) -> None:
    env = os.environ if environment is None else environment
    required = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_ACTOR": "croquete1",
        "GITHUB_TRIGGERING_ACTOR": "croquete1",
        "GITHUB_REPOSITORY": "croquete1/BioLab-Workbench",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_WORKFLOW_REF": (
            "croquete1/BioLab-Workbench/.github/workflows/docs.yml@refs/heads/main"
        ),
        "GITHUB_JOB": "upstream-smoke",
        "F01_RUNNER_ENVIRONMENT": "github-hosted",
    }
    sha = env.get("GITHUB_SHA", "")
    if any(env.get(key) != value for key, value in required.items()) or not re.fullmatch(
        r"[0-9a-f]{40}", sha,
    ):
        raise ArtifactError("smoke upstream exige aprovação e runner descartável autorizados")


def scope_document(platform: str | None = None, candidate: str = "rdkit") -> dict[str, object]:
    profile = _profile(candidate)
    if platform is not None and platform not in profile.wheels:
        raise ArtifactError("plataforma fora da allowlist F01.2")
    canonical_probe = smoke_probe_code("<CANDIDATE_ROOT>", candidate)
    platforms = profile.wheels if platform is None else {platform: profile.wheels[platform]}
    runners = {"linux", "windows"} if platform is None else {platform}
    dependencies = profile.dependencies
    gate = profile.provenance_gate
    document = {
        "candidate": profile.requirement,
        "eligibility": {
            "smoke_enabled": gate in PROVENANCE_GATES_ALLOWING_SMOKE,
            "provenance_gate": gate,
            "provenance_limitation": (
                (NPM_UNATTESTED_LIMITATION if profile.kind == "npm" else UNATTESTED_LIMITATION)
                if gate == "owner-accepted-unattested" else None
            ),
        },
        "platforms": {
            key: {"filename": value.filename, "sha256": value.sha256, "url": value.url}
            for key, value in sorted(platforms.items())
        },
        "dependencies": {
            key: {"filename": dependencies[key].filename, "sha256": dependencies[key].sha256,
                  "url": dependencies[key].url, "package": "numpy==2.5.5",
                  "provenance": NUMPY_PROVENANCE}
            for key in sorted(platforms)
        },
        "workflow": (
            "croquete1/BioLab-Workbench/.github/workflows/docs.yml"
            "@refs/heads/main#upstream-smoke"
        ),
        "runners": {
            "linux": {
                "environment": "github-hosted",
                "label": "ubuntu-24.04",
                "image_digest": profile.linux_image_digest,
            } if "linux" in runners else None,
            "windows": {
                "environment": "github-hosted",
                "label": "windows-2025",
                "image": "ImageOS/ImageVersion captured per run",
            } if "windows" in runners else None,
        },
        "operation": profile.operation,
        "probe_sha256": hashlib.sha256(canonical_probe.encode("utf-8")).hexdigest(),
        "python_runtime": f"CPython {profile.runtime_version} final",
        "limits": {
            "memory_bytes": MEMORY_LIMIT_BYTES,
            "processes": PROCESS_LIMIT,
            "wall_timeout_seconds": WALL_TIMEOUT_SECONDS,
            "linux": {
                "cpu_count": 1,
                "network": "none",
                "rootfs": "read-only",
                "tmpfs_bytes": TMPFS_LIMIT_BYTES,
                "shm_bytes": 4096,
                "logs": "json-file max-size=65536 max-file=1; resultado pelo stdout",
            } if "linux" in runners else None,
            "windows": {
                "cpu_hard_cap_permyriad": (
                    "min(10000,max(1,round(10000/logical_cpu_count)))"
                ),
                "per_process_cpu_seconds": 30,
                "vhd_bytes": WINDOWS_VOLUME_LIMIT_BYTES,
                "network": "AppContainer sem capacidades de rede",
                "filesystem": "VHDX e candidato com ACL explícita",
            } if "windows" in runners else None,
        },
    }
    if profile.kind == "npm":
        document["platforms"] = {
            key: {"filename": value.filename, "sha256": value.sha256, "url": value.url,
                  "integrity": value.integrity}
            for key, value in sorted(platforms.items())
        }
        document["dependencies"] = {
            key: {"filename": dependencies[key].filename, "sha256": dependencies[key].sha256,
                  "url": dependencies[key].url, "integrity": dependencies[key].integrity,
                  "package": "tslib@2.8.1", "provenance": MOLSTAR_PROVENANCE_GATE}
            for key in sorted(platforms)
        }
        document["installed_subset"] = {
            "molstar": {"files": MOLSTAR_SUBSET_FILES, "paths_sha256": MOLSTAR_SUBSET_SHA256,
                        "rule": MOLSTAR_SUBSET_RULE},
            "tslib": "tarball completo",
        }
        document["python_runtime"] = (
            f"CPython {profile.runtime_version} final, só para orquestração e wrapper Windows"
        )
        document["node_runtime"] = {
            "version": NODE_RUNTIME_VERSION,
            "linux": "imagem node@" + profile.linux_image_digest,
            "windows": "node.exe do runner, SHA-256 fixado em f01_sandbox.WINDOWS_NODE_SHA256",
            "flags": " ".join(NODE_FLAGS) + " -e <sonda>; sem npm, sem scripts de instalação",
        }
    return document


def scope_sha256(platform: str | None = None, candidate: str = "rdkit") -> str:
    canonical = json.dumps(
        scope_document(platform, candidate), sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def owner_approval_body(commit_sha: str, platform: str, candidate: str = "rdkit") -> str:
    profile = _profile(candidate)
    if not re.fullmatch(r"[0-9a-f]{40}", commit_sha) or platform not in profile.wheels:
        raise ArtifactError("SHA ou plataforma de aprovação inválidos")
    return (
        f"F01.2 APPROVE SHA={commit_sha} CANDIDATE={profile.label} "
        f"PLATFORM={platform} SCOPE_SHA256={scope_sha256(platform, candidate)}"
    )


def _verify_owner_approval(
    comment_id: str,
    platform: str,
    environment: dict[str, str] | None = None,
    candidate: str = "rdkit",
) -> str:
    env = os.environ if environment is None else environment
    _require_github_smoke_gate(env)
    if platform not in _profile(candidate).wheels:
        raise ArtifactError("plataforma fora da allowlist F01.2")
    if not isinstance(comment_id, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", comment_id):
        raise ArtifactError("ID do comentário de aprovação inválido")
    token = env.get("GITHUB_TOKEN", "")
    if not token:
        raise ArtifactError("token de leitura para verificar aprovação em falta")
    api_url = (
        "https://api.github.com/repos/croquete1/BioLab-Workbench/issues/comments/"
        + comment_id
    )
    request = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "BioLab-F01-smoke-gate",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with _open_without_redirects(request, timeout=15) as response:
            from urllib.parse import urlparse

            response_url = urlparse(response.geturl())
            if (response_url.scheme != "https" or response_url.hostname != "api.github.com"
                    or response.geturl() != api_url):
                raise ArtifactError("verificação de aprovação saiu do host GitHub fixado")
            raw = response.read(64 * 1024 + 1)
    except (OSError, TimeoutError) as error:
        raise ArtifactError("não foi possível verificar o comentário de aprovação") from error
    if len(raw) > 64 * 1024:
        raise ArtifactError("comentário de aprovação excede o limite")
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ArtifactError("resposta GitHub inválida ao verificar aprovação") from error
    if not isinstance(document, dict):
        raise ArtifactError("resposta GitHub inválida ao verificar aprovação")
    author = document.get("user")
    if (
        type(document.get("id")) is not int
        or document.get("id") != int(comment_id)
        or not isinstance(author, dict)
        or author.get("type") != "User"
        or author.get("login") != "croquete1"
        or document.get("author_association") != "OWNER"
        or document.get("issue_url")
        != "https://api.github.com/repos/croquete1/BioLab-Workbench/issues/7"
        or document.get("body") != owner_approval_body(env["GITHUB_SHA"], platform, candidate)
    ):
        raise ArtifactError("comentário não contém a aprovação exata do proprietário")
    return env["GITHUB_SHA"]


def _download_wheel(spec: WheelSpec | TarballSpec, destination: Path) -> int:
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ArtifactError("destino do artefacto não está vazio")
    request = urllib.request.Request(
        spec.url,
        headers={"Accept": "application/octet-stream", "User-Agent": "BioLab-F01-smoke"},
    )
    digest = hashlib.sha256()
    total = 0
    try:
        with _open_without_redirects(request, timeout=30) as response:
            from urllib.parse import urlparse

            final_url = urlparse(response.geturl())
            allowed_host = (
                "registry.npmjs.org" if isinstance(spec, TarballSpec) else "files.pythonhosted.org"
            )
            if (final_url.scheme != "https" or final_url.hostname != allowed_host
                    or urlparse(spec.url).hostname != allowed_host):
                raise ArtifactError("redirecionamento do artefacto saiu do host fixado")
            content_length = response.headers.get("Content-Length")
            if content_length is not None and (
                not content_length.isdecimal() or int(content_length) > MAX_ARCHIVE_BYTES
            ):
                raise ArtifactError("tamanho declarado do artefacto excede o limite")
            with destination.open("xb") as output:
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    total += len(block)
                    if total > MAX_ARCHIVE_BYTES:
                        raise ArtifactError("download excede o limite comprimido")
                    digest.update(block)
                    output.write(block)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    if total == 0 or digest.hexdigest() != spec.sha256:
        destination.unlink(missing_ok=True)
        raise ArtifactError("download não corresponde ao SHA-256 fixado")
    return total


def _parse_result(raw: bytes, spec: WheelSpec | TarballSpec, expanded_size: int) -> dict[str, object]:
    if not raw or len(raw) > MAX_RESULT_BYTES:
        raise ArtifactError("resultado do smoke test vazio ou excessivo")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ArtifactError("resultado do smoke test não é JSON") from error
    profile = _profile_for_spec(spec)
    common = {
        "candidate", "version", "python_version", "network_blocked", "candidate_tree_bytes",
        "elapsed_ms", "cpu_seconds", "peak_working_set_bytes",
    }
    if profile.kind == "npm":
        common = (common - {"python_version"}) | {"node_version"}
    if profile.key == "molstar":
        expected = {"candidate": "molstar", "version": "5.13.1",
                    "node_version": NODE_RUNTIME_VERSION, "synthetic_atoms": 3,
                    "synthetic_elements": "C,C,O", "structure_elements": 3}
    elif profile.key == "rdkit":
        expected = {"candidate": "rdkit", "version": RDKIT_RUNTIME_VERSION,
                    "synthetic_atoms": 3, "synthetic_formula": "C2H6O"}
    else:
        expected = {"candidate": "openmm", "version": "8.6.1", "platform": "Reference",
                    "synthetic_particles": 2, "synthetic_potential_kj_mol": 0.2,
                    "synthetic_steps": 10}
    required = common | set(expected)
    if spec.platform == "windows" and profile.kind == "wheel":
        required |= {"peak_commit_bytes"}
    if not isinstance(value, dict) or set(value) != required:
        raise ArtifactError("esquema do resultado do smoke test inválido")
    if (any(value.get(key) != wanted or type(value.get(key)) is not type(wanted)
            for key, wanted in expected.items())
            or (profile.kind == "wheel" and value.get("python_version") != profile.runtime_version)
            or value.get("network_blocked") is not True
            or value.get("candidate_tree_bytes") != expanded_size):
        raise ArtifactError("resultado do smoke test diverge do caso fixo")
    for key in ("candidate_tree_bytes", "elapsed_ms", "peak_working_set_bytes"):
        if type(value.get(key)) is not int or value[key] < 0:
            raise ArtifactError(f"métrica inválida: {key}")
    elapsed = value["elapsed_ms"]
    memory = value["peak_working_set_bytes"]
    cpu = value["cpu_seconds"]
    if (elapsed == 0 or elapsed > WALL_TIMEOUT_SECONDS * 1000
            or memory == 0 or memory > MEMORY_LIMIT_BYTES
            or type(cpu) not in (int, float) or not 0 <= cpu <= WALL_TIMEOUT_SECONDS):
        raise ArtifactError("métricas fora dos limites aprovados")
    if spec.platform == "windows" and profile.kind == "wheel":
        commit = value["peak_commit_bytes"]
        if type(commit) is not int or commit <= 0 or commit > MEMORY_LIMIT_BYTES:
            raise ArtifactError("métrica de commit Windows fora do limite")
    return value


def parse_marked_result(
    output: bytes, spec: WheelSpec | TarballSpec, expanded_size: int,
) -> dict[str, object]:
    if len(output) > MAX_RESULT_BYTES + 1024:
        raise ArtifactError("saída do processo excede o limite")
    try:
        lines = output.decode("utf-8").splitlines()
    except UnicodeDecodeError as error:
        raise ArtifactError("saída do processo não é UTF-8") from error
    results = [line.partition(RESULT_MARKER)[2] for line in lines if RESULT_MARKER in line]
    if len(results) != 1 or not results[0]:
        raise ArtifactError("processo não produziu exatamente um resultado")
    return _parse_result(results[0].encode("utf-8"), spec, expanded_size)


def _docker_run(command: list[str], *, timeout: float = 15) -> subprocess.CompletedProcess[str]:
    allowed_environment = {
        name: os.environ[name]
        for name in (
            "PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH", "DOCKER_CONFIG", "XDG_RUNTIME_DIR",
        )
        if name in os.environ
    }
    try:
        result = subprocess.run(
            command, check=False, capture_output=True, encoding="utf-8", errors="replace",
            timeout=timeout, env=allowed_environment,
        )
    except subprocess.TimeoutExpired as error:
        raise ArtifactError("comando Docker excedeu o limite de tempo") from error
    if len(result.stdout) + len(result.stderr) > 64 * 1024:
        raise ArtifactError("saída Docker excede o limite")
    return result


def _failure_tail(stderr: str) -> str:
    """Última linha legível do erro do candidato, curta e só com ASCII imprimível."""
    lines = [line for line in stderr.splitlines() if line.strip()]
    if not lines:
        return ""
    text = "".join(c if " " <= c <= "~" else "?" for c in lines[-1])[:300]
    return f" (último erro: {text})"


def _validate_linux_candidate_inspect(
    document: dict[str, object], candidate_root: Path, image_config_id: str,
    candidate: str = "rdkit",
) -> None:
    profile = _profile(candidate)
    host = document.get("HostConfig")
    config = document.get("Config")
    state = document.get("State")
    mounts = document.get("Mounts")
    if not all(isinstance(item, dict) for item in (host, config, state)) or not isinstance(mounts, list):
        raise ArtifactError("docker inspect de candidato está incompleto")
    tmpfs = host.get("Tmpfs")
    tmpfs_value = tmpfs.get("/tmp") if isinstance(tmpfs, dict) else None
    required_tmpfs_options = {
        "rw", "noexec", "nosuid", "nodev", "size=33554432", "uid=65534", "gid=65534",
    }
    actual_tmpfs_options = tmpfs_value.split(",") if isinstance(tmpfs_value, str) else []
    tmpfs_is_limited = (
        set(actual_tmpfs_options) == required_tmpfs_options
        and len(actual_tmpfs_options) == len(required_tmpfs_options)
        and tmpfs == {"/tmp": tmpfs_value}
    )
    checks = {
        "imagem": document.get("Image") == image_config_id,
        "rede": host.get("NetworkMode") == "none",
        "CPU": host.get("NanoCpus") == 1_000_000_000,
        "memória": host.get("Memory") == MEMORY_LIMIT_BYTES,
        "swap": host.get("MemorySwap") == MEMORY_LIMIT_BYTES,
        "processos": host.get("PidsLimit") == PROCESS_LIMIT,
        "shm": host.get("ShmSize") == 4096,
        "root read-only": host.get("ReadonlyRootfs") is True,
        "capabilities removidas": host.get("CapDrop") == ["ALL"],
        "sem capabilities adicionais": host.get("CapAdd") in (None, []),
        "no-new-privileges": host.get("SecurityOpt") == ["no-new-privileges:true"],
        "sem privilégio": host.get("Privileged") is False,
        "sem binds alternativos": host.get("Binds") in (None, []),
        "log limitado": host.get("LogConfig") == {
            "Type": "json-file", "Config": LINUX_LOG_OPTIONS,
        },
        "sem dispositivos": host.get("Devices") in (None, []),
        "sem dispositivos GPU": host.get("DeviceRequests") in (None, []),
        "tmpfs limitado": tmpfs_is_limited,
        "UID": config.get("User") == "65534:65534",
        "entrypoint": config.get("Entrypoint") == [profile.entrypoint],
        "ambiente": config.get("Env") is not None,
        "estado": state.get("Status") in {"created", "running", "exited"},
        "mount único": len(mounts) == 1,
    }
    failed_checks = [name for name, passed in checks.items() if not passed]
    if failed_checks:
        raise ArtifactError(
            "perfil Docker do candidato diverge dos limites fixos: "
            + ", ".join(failed_checks)
        )
    environment = config["Env"]
    if not isinstance(environment, list) or any(
        "TOKEN" in entry.upper() or "SECRET" in entry.upper() or "GITHUB_" in entry.upper()
        for entry in environment if isinstance(entry, str)
    ):
        raise ArtifactError("ambiente Docker contém potencial segredo")
    mount = mounts[0]
    if not isinstance(mount, dict) or any((
        mount.get("Type") != "bind",
        mount.get("Source") != str(candidate_root.resolve()),
        mount.get("Destination") != "/opt/candidate",
        mount.get("RW") is not False,
    )):
        raise ArtifactError("mount do candidato não é exclusivamente só de leitura")


def _docker_inspect(container: str) -> dict[str, object]:
    result = _docker_run(["docker", "inspect", container])
    if result.returncode != 0:
        raise ArtifactError("docker inspect falhou")
    try:
        documents = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ArtifactError("docker inspect devolveu JSON inválido") from error
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        raise ArtifactError("docker inspect devolveu documento inesperado")
    return documents[0]


def _remove_candidate(container_id: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise ArtifactError("ID de remoção inválido")
    removed = _docker_run(["docker", "rm", "--force", container_id])
    if removed.returncode or removed.stdout.strip() != container_id:
        raise ArtifactError("remoção do candidato sem confirmação do ID")
    remaining = _docker_run(["docker", "container", "ls", "--all", "--quiet", "--no-trunc",
                             "--filter", f"id={container_id}"])
    if remaining.returncode or remaining.stdout.strip():
        raise ArtifactError("ausência do contentor não confirmada")


def _read_created_container_id(cidfile: Path) -> str:
    if cidfile.is_symlink() or not cidfile.is_file():
        raise ArtifactError("docker create não deixou um cidfile regular")
    try:
        container_id = cidfile.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise ArtifactError("cidfile do docker create não pôde ser lido") from error
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise ArtifactError("cidfile do docker create contém um ID inválido")
    return container_id


def _identify_candidate(container_id: str, name: str) -> dict[str, object]:
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise ArtifactError(f"docker create inválido, limpeza não confirmada para {name}")
    try:
        document = _docker_inspect(container_id)
    except (ArtifactError, OSError):
        try:
            document = _docker_inspect(container_id)
        except (ArtifactError, OSError) as retry:
            raise ArtifactError(f"limpeza não confirmada para {name}") from retry
    if document.get("Id") != container_id or document.get("Name") != "/" + name:
        raise ArtifactError(f"identidade divergente, limpeza não confirmada para {name}")
    return document


def _find_candidate_by_label(name: str, marker: str) -> str | None:
    result = _docker_run([
        "docker", "container", "ls", "--all", "--quiet", "--no-trunc",
        "--filter", f"label={CANDIDATE_LABEL}={marker}",
    ])
    if result.returncode != 0:
        raise ArtifactError("não foi possível procurar o contentor criado")
    identifiers = result.stdout.splitlines()
    if not identifiers:
        return None
    if len(identifiers) != 1 or not re.fullmatch(r"[0-9a-f]{64}", identifiers[0]):
        raise ArtifactError("a procura do contentor devolveu IDs ambíguos ou inválidos")
    container_id = identifiers[0]
    document = _identify_candidate(container_id, name)
    config = document.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    if not isinstance(labels, dict) or labels.get(CANDIDATE_LABEL) != marker:
        raise ArtifactError("etiqueta do contentor não confirma a tentativa")
    return container_id


def _fixed_linux_image_config_id(candidate: str = "rdkit") -> str | None:
    profile = _profile(candidate)
    result = _docker_run(["docker", "image", "inspect", profile.linux_image])
    if result.returncode != 0:
        return None
    try:
        documents = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ArtifactError("docker image inspect devolveu JSON inválido") from error
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        raise ArtifactError("docker image inspect devolveu documento inesperado")
    image = documents[0]
    expected_digest = profile.linux_image
    digests = image.get("RepoDigests")
    image_id = image.get("Id")
    if (
        not isinstance(digests, list)
        or not any(
            isinstance(value, str)
            and value.rsplit("/", 1)[-1] == expected_digest
            and value.split("@", 1)[0] in {
                prefix + profile.image_repository
                for prefix in ("", "docker.io/library/", "index.docker.io/library/")
            }
            for value in digests
        )
        or not isinstance(image_id, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id)
        or image.get("Os") != "linux"
        or image.get("Architecture") != "amd64"
    ):
        raise ArtifactError("imagem local diverge do digest ou arquitetura aprovada")
    return image_id


def _linux_probe_arguments(profile: CandidateProfile) -> list[str]:
    if profile.kind == "npm":
        return [*NODE_FLAGS, "-e", molstar_node_probe("/opt/candidate")]
    return ["-I", "-S", "-B", "-c", smoke_probe_code("/opt/candidate", profile.key)]


def _run_linux_candidate(
    candidate_root: Path,
    spec: WheelSpec | TarballSpec,
    archive_size: int,
    expanded_size: int,
) -> dict[str, object]:
    if shutil.which("docker") is None:
        raise ArtifactError("Docker CLI indisponível")
    info = _docker_run(["docker", "info", "--format", "{{.OSType}}"])
    if info.returncode != 0 or info.stdout.strip() != "linux":
        raise ArtifactError("o smoke test exige Docker Engine Linux")
    profile = _profile_for_spec(spec)
    image_id = _fixed_linux_image_config_id(profile.key)
    if image_id is None:
        pulled = _docker_run(["docker", "pull", profile.linux_image], timeout=600)
        if pulled.returncode != 0:
            raise ArtifactError("não foi possível obter a imagem Linux fixada")
        image_id = _fixed_linux_image_config_id(profile.key)
    if image_id is None:
        raise ArtifactError("imagem Linux fixada não está disponível por digest")
    source = str(candidate_root.resolve())
    if "," in source or not candidate_root.is_dir() or candidate_root.is_symlink():
        raise ArtifactError("caminho de staging Linux inválido")
    marker = uuid.uuid4().hex
    name = "biolab-f01-smoke-" + marker
    cidfile = candidate_root.parent / f"{name}.cid"
    if cidfile.exists() or cidfile.is_symlink():
        raise ArtifactError("cidfile temporário já existe")
    result_path: Path | None = None
    started = time.monotonic()
    created_id: str | None = None
    candidate_digest, candidate_bytes = tree_digest(candidate_root)
    if candidate_bytes != expanded_size:
        raise ArtifactError("árvore extraída diverge do tamanho validado")
    try:
        command = [
            "docker", "create", "--cidfile", str(cidfile), "--name", name,
            "--label", f"{CANDIDATE_LABEL}={marker}", "--log-driver", "json-file",
            "--log-opt", f"max-size={LINUX_LOG_OPTIONS['max-size']}",
            "--log-opt", f"max-file={LINUX_LOG_OPTIONS['max-file']}",
            "--network", "none", "--cpus", "1", "--memory", str(MEMORY_LIMIT_BYTES),
            "--memory-swap", str(MEMORY_LIMIT_BYTES), "--pids-limit", str(PROCESS_LIMIT),
            "--shm-size", "4096", "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=33554432,uid=65534,gid=65534",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "--user", "65534:65534", "--workdir", "/tmp",
            "--mount", f"type=bind,src={source},dst=/opt/candidate,readonly",
            "--env", "F01_CANDIDATE_DIR=/opt/candidate",
            "--entrypoint", profile.entrypoint, profile.linux_image,
            *_linux_probe_arguments(profile),
        ]
        created = _docker_run(command)
        if cidfile.exists() or cidfile.is_symlink():
            created_id = _read_created_container_id(cidfile)
        if created.returncode != 0:
            raise ArtifactError(f"docker create falhou, limpeza não confirmada para {name}")
        if created_id is None or created.stdout.strip() != created_id:
            raise ArtifactError(f"docker create devolveu identidade inválida para {name}")
        document = _identify_candidate(created_id, name)
        _validate_linux_candidate_inspect(document, candidate_root, image_id, profile.key)
        started_result = _docker_run(["docker", "start", created_id])
        if started_result.returncode != 0:
            raise ArtifactError("docker start do smoke test falhou")
        try:
            waited = _docker_run(["docker", "wait", created_id], timeout=WALL_TIMEOUT_SECONDS + 10)
        except ArtifactError:
            _docker_run(["docker", "kill", created_id])
            raise
        logs = _docker_run(["docker", "logs", created_id])
        if waited.returncode != 0 or waited.stdout.strip() != "0":
            raise ArtifactError(
                "processo do smoke test terminou com falha" + _failure_tail(logs.stderr)
            )
        state = _docker_inspect(created_id).get("State")
        if not isinstance(state, dict) or state.get("OOMKilled") is not False or state.get("ExitCode") != 0:
            raise ArtifactError("container terminou por OOM ou com código inesperado")
        if logs.returncode != 0:
            raise ArtifactError("não foi possível recolher o resultado limitado")
        metrics = parse_marked_result(logs.stdout.encode("utf-8"), spec, expanded_size)
        if tree_digest(candidate_root) != (candidate_digest, candidate_bytes):
            raise ArtifactError("árvore do candidato mudou durante o smoke test")
        return {
            "os": "linux",
            "runner_ephemeral": True,
            "artifact_sha256": spec.sha256,
            "artifact_bytes": archive_size,
            "expanded_artifact_bytes": expanded_size,
            "python_image_digest": profile.linux_image_digest,
            "memory_limit_bytes": MEMORY_LIMIT_BYTES,
            "process_limit": PROCESS_LIMIT,
            "tmpfs_limit_bytes": TMPFS_LIMIT_BYTES,
            "network_isolation": "docker-network-none",
            "filesystem_isolation": "read-only-root-and-read-only-artifact",
            "vram_status": "not_available_no_gpu_passthrough",
            "metrics": metrics,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "container_removed": True,
        }
    finally:
        try:
            if created_id is None and (cidfile.exists() or cidfile.is_symlink()):
                try:
                    created_id = _read_created_container_id(cidfile)
                except ArtifactError as cidfile_error:
                    created_id = _find_candidate_by_label(name, marker)
                    if created_id is None:
                        raise cidfile_error
            elif created_id is None:
                created_id = _find_candidate_by_label(name, marker)
            if created_id is not None:
                _remove_candidate(created_id)
        finally:
            cidfile.unlink(missing_ok=True)
            if result_path is not None:
                result_path.unlink(missing_ok=True)


def _add_dependency(root: Path, candidate: Path, spec: WheelSpec) -> int:
    """Junta à árvore do candidato uma dependência fixada, sem sobrepor caminhos."""
    archive = root / spec.filename
    _download_wheel(spec, archive)
    staging = root / "dependency"
    _, expanded = extract_wheel(archive, staging, spec)
    existing = {entry.name.casefold() for entry in candidate.iterdir()}
    entries = sorted(staging.iterdir())
    if any(entry.name.casefold() in existing for entry in entries):
        raise ArtifactError("dependência colide com caminhos do candidato")
    for entry in entries:
        entry.rename(candidate / entry.name)
    staging.rmdir()
    return expanded


def molstar_subset(package_root: Path) -> list[str]:
    """Fecho estático de require() a partir dos módulos de entrada, lido como texto."""
    pending = list(MOLSTAR_ENTRY_MODULES)
    seen: set[str] = set()
    while pending:
        relative = pending.pop()
        if relative in seen:
            continue
        path = package_root.joinpath(*PurePosixPath(relative).parts)
        if path.is_symlink() or not path.is_file():
            raise ArtifactError("fecho Mol* aponta para ficheiro inexistente")
        seen.add(relative)
        if len(seen) > MOLSTAR_SUBSET_FILES:
            raise ArtifactError("fecho Mol* excede o subconjunto fixado")
        source = path.read_text(encoding="utf-8")
        for request in _REQUIRE_PATTERN.findall(source):
            if not request.startswith("."):
                if request != "tslib":
                    raise ArtifactError("fecho Mol* exige dependência externa não fixada")
                continue
            base = PurePosixPath(relative).parent / request
            parts: list[str] = []
            for piece in base.parts:
                if piece == "..":
                    if not parts:
                        raise ArtifactError("require Mol* sai do pacote")
                    parts.pop()
                elif piece != ".":
                    parts.append(piece)
            stem = "/".join(parts)
            for option in (stem, stem + ".js", stem + ".json", stem + "/index.js"):
                target = package_root.joinpath(*PurePosixPath(option).parts)
                if target.is_file() and not target.is_symlink():
                    pending.append(option)
                    break
            else:
                raise ArtifactError("require Mol* sem ficheiro correspondente")
    selected = sorted(seen | {"package.json", "LICENSE"})
    digest = hashlib.sha256("\n".join(selected).encode("utf-8")).hexdigest()
    if len(selected) != MOLSTAR_SUBSET_FILES or digest != MOLSTAR_SUBSET_SHA256:
        raise ArtifactError("subconjunto Mol* diverge do fixado")
    return selected


def _clear_read_only_and_retry(function, path, error) -> None:
    """No Windows, o modo 0o444 liga o atributo só de leitura e o unlink é negado."""
    if not isinstance(error, PermissionError) or os.path.islink(path):
        raise error
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    function(path)


def _remove_read_only_tree(root: Path) -> None:
    """Apaga uma árvore de staging própria cujos ficheiros ficaram só de leitura."""
    shutil.rmtree(root, onexc=_clear_read_only_and_retry)


def _stage_npm_candidate(
    root: Path, candidate: Path, specs: tuple[TarballSpec, ...],
) -> tuple[int, int]:
    """Instala os tarballs fixados em candidate/node_modules/<pacote>, sem npm nem scripts."""
    modules = candidate / "node_modules"
    modules.mkdir(parents=True)
    archive_size = 0
    expanded_size = 0
    for spec in specs:
        archive = root / spec.filename
        _download_wheel(spec, archive)
        if spec.package != "molstar":
            _, expanded = extract_tarball(archive, modules / spec.package, spec)
            expanded_size += expanded
            continue
        staging = root / "molstar-full"
        archive_size, _ = extract_tarball(archive, staging, spec)
        target_root = modules / spec.package
        for relative in molstar_subset(staging):
            source = staging.joinpath(*PurePosixPath(relative).parts)
            target = target_root.joinpath(*PurePosixPath(relative).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open("rb") as stream, target.open("xb") as output:
                shutil.copyfileobj(stream, output, length=1024 * 1024)
            target.chmod(0o444)
            expanded_size += target.stat().st_size
        _remove_read_only_tree(staging)
    return archive_size, expanded_size


def _run_smoke(
    platform: str, approval_comment_id: str, candidate: str = "rdkit",
) -> dict[str, object]:
    _require_github_smoke_gate()
    profile = _profile(candidate)
    expected_platform = "windows" if os.name == "nt" else "linux"
    if platform != expected_platform:
        raise ArtifactError("plataforma pedida diverge do runner atual")
    if profile.provenance_gate not in PROVENANCE_GATES_ALLOWING_SMOKE:
        raise ArtifactError(
            f"smoke {profile.key} bloqueado: a proveniência PyPI da distribuição fixada "
            "não está verificada nem aceite"
        )
    _verify_owner_approval(approval_comment_id, platform, candidate=candidate)
    runtime = "{}.{}.{}".format(*sys.version_info[:3])
    if runtime != profile.runtime_version or sys.version_info.releaselevel != "final":
        raise ArtifactError("runtime Python do runner diverge do âmbito do candidato")
    spec = profile.wheels[platform]
    with tempfile.TemporaryDirectory(prefix=f"biolab-f01-{profile.key}-") as temporary:
        root = Path(temporary)
        candidate = root / "candidate"
        if profile.kind == "npm":
            archive_size, expanded_size = _stage_npm_candidate(
                root, candidate, (spec, profile.dependencies[platform]),
            )
        else:
            archive = root / spec.filename
            _download_wheel(spec, archive)
            archive_size, expanded_size = extract_wheel(archive, candidate, spec)
            expanded_size += _add_dependency(root, candidate, profile.dependencies[platform])
        if platform == "linux":
            result = _run_linux_candidate(candidate, spec, archive_size, expanded_size)
        else:
            from . import f01_sandbox

            result = f01_sandbox.run_windows_candidate(
                candidate, spec, archive_size, expanded_size,
            )
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--verify-only", nargs=2, metavar=("PLATFORM", "ARTIFACT"))
    mode.add_argument(
        "--run", nargs="?", choices=tuple(RDKIT_WHEELS), const="auto", metavar="PLATFORM",
    )
    parser.add_argument("--approval-comment-id")
    parser.add_argument(
        "--candidate", choices=tuple(PROFILES),
        help="candidato F01.2; por omissão F01_CANDIDATE ou rdkit",
    )
    args = parser.parse_args(argv)
    try:
        candidate = args.candidate or os.environ.get("F01_CANDIDATE") or "rdkit"
        profile = _profile(candidate)
        if args.plan:
            document = scope_document(candidate=candidate)
            print(json.dumps({
                "scope": document,
                "scope_sha256": scope_sha256(candidate=candidate),
                "platform_scopes": {
                    platform: {
                        "scope": scope_document(platform, candidate),
                        "scope_sha256": scope_sha256(platform, candidate),
                        "approval_template": owner_approval_body("0" * 40, platform, candidate),
                    }
                    for platform in sorted(profile.wheels)
                },
                "eligibility": document["eligibility"],
                "blockers": [
                    blocker for blocker in (
                        None if profile.provenance_gate in PROVENANCE_GATES_ALLOWING_SMOKE
                        else f"proveniência do artefacto {profile.key} não verificada nem aceite",
                        "aprovação exata do proprietário por SO e SHA no issue #7 em falta",
                        "direitos e findings dos restantes componentes F01.1 continuam abertos",
                    ) if blocker is not None
                ],
                "execution": "not_run",
            }, sort_keys=True))
            return 0
        if args.verify_only is not None:
            platform, artifact = args.verify_only
            if platform not in profile.wheels:
                raise ArtifactError("plataforma fora da allowlist F01.2")
            spec = profile.wheels[platform]
            compressed, expanded = inspect_wheel(Path(artifact), spec)
            print(json.dumps({
                "candidate": profile.key, "platform": spec.platform,
                "filename": spec.filename, "sha256": spec.sha256,
                "compressed_bytes": compressed, "expanded_bytes": expanded,
                "execution": "not_run",
            }, sort_keys=True))
            return 0
        approval_comment_id = args.approval_comment_id or os.environ.get(
            "F01_APPROVAL_COMMENT_ID", "",
        )
        if not approval_comment_id:
            raise ArtifactError("--run exige o ID do comentário de aprovação do issue #7")
        platform = args.run
        if platform in (None, "auto"):
            platform = "windows" if os.name == "nt" else "linux"
        result = _run_smoke(platform, approval_comment_id, candidate)
        # A limitação de proveniência acompanha sempre o resultado.
        result = {**result, "provenance_gate": profile.provenance_gate,
                  "provenance_limitation": scope_document(platform, candidate)["eligibility"][
                      "provenance_limitation"],
                  "review": "smoke F01.2 em regime assistido — não independente"}
        print(f"F01_{profile.key.upper()}_SMOKE=PASS " + json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ArtifactError, zipfile.BadZipFile) as error:
        print(f"F01_SMOKE=FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # Com `python -m`, este ficheiro corre como __main__ e o f01_sandbox importa-o de
    # novo como scripts.f01_artifact_smoke. Delegar no módulo importado evita duas
    # cópias de WheelSpec, que tornavam sempre diferente a especificação comparada.
    from scripts import f01_artifact_smoke as _module

    raise SystemExit(_module.main())
